import asyncio
import logging
import secrets
import smtplib
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any
from uuid import uuid4

from bson import ObjectId
from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from backend.config import settings
from backend.core.constants import PRIVILEGED_ROLES, VENDOR_ROLES
from backend.core.helpers import append_audit_event
from backend.modules.auth.schemas import AccountType, RegisterRequest
from backend.modules.companies.service import create_registration_company
from backend.utils.security import create_access_token, create_refresh_token, hash_password, hash_refresh_token, verify_password

logger = logging.getLogger("attha.api.auth")


def safe_user(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "user_id": user["user_id"],
        "full_name": user["full_name"],
        "email": user["email"],
        "mobile": user["mobile"],
        "account_type": user["account_type"],
        "roles": user.get("roles", [user["account_type"]]),
        "account_status": user["account_status"],
        "company_id": user.get("company_id"),
    }


async def register_user(db, payload: RegisterRequest) -> dict[str, Any]:
    if payload.account_type.value in PRIVILEGED_ROLES:
        raise HTTPException(
            status_code=403,
            detail=f"{payload.account_type.value} accounts must be provisioned by an existing administrator",
        )
    email = str(payload.email).strip().lower()
    mobile = payload.mobile
    existing = await db.users.find_one({"$or": [{"email": email}, {"mobile": mobile}]}, {"email": 1, "mobile": 1})
    if existing:
        if existing.get("email") == email:
            raise HTTPException(status_code=409, detail="An account with this email already exists")
        raise HTTPException(status_code=409, detail="An account with this mobile number already exists")

    user_id = f"AT-USER-{uuid4().hex[:12].upper()}"
    now = datetime.now(UTC)
    user_object_id = ObjectId()
    user = {
        "_id": user_object_id,
        "user_id": user_id,
        "full_name": payload.full_name,
        "email": email,
        "mobile": mobile,
        "password_hash": hash_password(payload.password),
        "account_type": payload.account_type.value,
        "roles": [payload.account_type.value],
        "account_status": "pending_verification",
        "accepted_terms_at": now,
        "company_id": None,
        "created_at": now,
        "updated_at": now,
    }
    try:
        await db.users.insert_one(user)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Email or mobile number is already registered") from None
    if payload.account_type.value in VENDOR_ROLES and payload.company_name:
        try:
            company_id = await create_registration_company(db, payload, user_object_id, now)
            await db.users.update_one({"_id": user_object_id}, {"$set": {"company_id": company_id}})
            user["company_id"] = company_id
        except Exception:
            await db.users.delete_one({"_id": user_object_id})
            raise
    await append_audit_event(db, action="auth.user.registered", actor=user, entity_type="user", entity_id=user_id, details={"account_type": payload.account_type.value})
    return safe_user(user)


async def authenticate_user(db, email: str, password: str) -> dict[str, Any]:
    login_value = email.strip()
    query = {"email": login_value.lower()} if "@" in login_value else {"mobile": login_value}
    user = await db.users.find_one(query)
    if user is None or not verify_password(password, user.get("password_hash", "")):
        raise HTTPException(status_code=401, detail="Invalid credentials. Please check your email/mobile and password.")
    if user.get("account_status") == "suspended":
        raise HTTPException(status_code=403, detail="This account has been suspended")
    return user


async def issue_session(db, user: dict[str, Any], remember_me: bool = False) -> tuple[str, str]:
    access_token = create_access_token(user)
    refresh_token, expires_at = create_refresh_token(days=settings.refresh_token_days if remember_me else 1)
    session_id = f"AT-SES-{uuid4().hex[:12].upper()}"
    await db.sessions.insert_one({
        "sessionId": session_id,
        "userId": user["_id"],
        "tokenHash": hash_refresh_token(refresh_token),
        "createdAt": datetime.now(UTC),
        "expiresAt": expires_at,
        "revokedAt": None,
        "rememberMe": remember_me,
    })
    return access_token, refresh_token


async def rotate_session(db, refresh_token: str) -> tuple[dict[str, Any], str, str, bool]:
    now = datetime.now(UTC)
    old_session = await db.sessions.find_one_and_update(
        {"tokenHash": hash_refresh_token(refresh_token), "revokedAt": None, "expiresAt": {"$gt": now}},
        {"$set": {"revokedAt": now}},
        return_document=ReturnDocument.BEFORE,
    )
    if old_session is None:
        raise HTTPException(status_code=401, detail="Refresh token is invalid or expired")
    user = await db.users.find_one({"_id": old_session["userId"]})
    if user is None or user.get("account_status") == "suspended":
        raise HTTPException(status_code=401, detail="Account is unavailable")
    remember_me = bool(old_session.get("rememberMe", False))
    access_token, new_refresh = await issue_session(db, user, remember_me)
    return user, access_token, new_refresh, remember_me


async def revoke_session(db, refresh_token: str | None) -> None:
    if refresh_token:
        await db.sessions.update_one(
            {"tokenHash": hash_refresh_token(refresh_token), "revokedAt": None},
            {"$set": {"revokedAt": datetime.now(UTC)}},
        )


async def list_user_sessions(db, user: dict[str, Any]) -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    cursor = db.sessions.find(
        {"userId": user["_id"], "revokedAt": None, "expiresAt": {"$gt": now}},
        {"_id": 1, "sessionId": 1, "createdAt": 1, "expiresAt": 1, "rememberMe": 1},
    ).sort("createdAt", -1).limit(50)
    rows = await cursor.to_list(length=50)
    return [
        {
            "id": row.get("sessionId") or str(row["_id"]),
            "created_at": row["createdAt"].isoformat().replace("+00:00", "Z") if row.get("createdAt") else None,
            "expires_at": row["expiresAt"].isoformat().replace("+00:00", "Z") if row.get("expiresAt") else None,
            "remember_me": bool(row.get("rememberMe", False)),
        }
        for row in rows
    ]


async def revoke_session_by_id(db, user: dict[str, Any], session_id: str) -> None:
    query: dict[str, Any] = {"userId": user["_id"], "revokedAt": None}
    if ObjectId.is_valid(session_id):
        query["$or"] = [{"sessionId": session_id}, {"_id": ObjectId(session_id)}]
    else:
        query["sessionId"] = session_id
    res = await db.sessions.update_one(query, {"$set": {"revokedAt": datetime.now(UTC)}})
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="Active session not found")


def _send_reset_email(to_email: str, reset_link: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = "Reset your Attha.ai password"
    msg["From"] = settings.smtp_from or settings.smtp_user or "no-reply@attha.ai"
    msg["To"] = to_email
    msg.set_content(
        f"Hello,\n\n"
        f"We received a request to reset your Attha.ai password.\n"
        f"Open the link below within 30 minutes to choose a new password:\n\n"
        f"{reset_link}\n\n"
        f"If you did not request this, you can safely ignore this email.\n"
    )
    with smtplib.SMTP(settings.smtp_host or "", settings.smtp_port, timeout=15) as server:
        if settings.smtp_use_tls:
            server.starttls()
        if settings.smtp_user and settings.smtp_password:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)


async def request_password_reset(db, email: str) -> dict[str, Any]:
    if not settings.smtp_host or not (settings.smtp_from or settings.smtp_user):
        raise HTTPException(
            status_code=503,
            detail="Password reset email service is not configured yet. Please contact support@attha.ai for assistance.",
        )

    normalized = email.strip().lower()
    user = await db.users.find_one({"email": normalized}, {"_id": 1, "user_id": 1, "email": 1, "account_status": 1})
    if user and user.get("account_status") != "suspended":
        raw_token = secrets.token_urlsafe(32)
        now = datetime.now(UTC)
        await db.password_resets.update_many(
            {"userId": user["_id"], "usedAt": None},
            {"$set": {"usedAt": now}},
        )
        await db.password_resets.insert_one({
            "userId": user["_id"],
            "tokenHash": hash_refresh_token(raw_token),
            "createdAt": now,
            "expiresAt": now + timedelta(minutes=30),
            "usedAt": None,
        })
        reset_link = f"{settings.web_origin.rstrip('/')}/?reset_token={raw_token}"
        try:
            await asyncio.to_thread(_send_reset_email, user["email"], reset_link)
        except Exception as exc:
            logger.error("Failed to send password reset email: %s", type(exc).__name__)
            await db.password_resets.delete_one({"tokenHash": hash_refresh_token(raw_token)})
            raise HTTPException(status_code=503, detail="Unable to send password reset email right now. Please try again later.") from None
        await append_audit_event(db, action="auth.password.reset_requested", actor=user, entity_type="user", entity_id=user["user_id"])

    return {"message": "If an account exists for this email, a password reset link has been sent."}


async def reset_password(db, token: str, password: str) -> dict[str, Any]:
    now = datetime.now(UTC)
    token_hash = hash_refresh_token(token.strip())
    reset_doc = await db.password_resets.find_one_and_update(
        {"tokenHash": token_hash, "usedAt": None, "expiresAt": {"$gt": now}},
        {"$set": {"usedAt": now}},
        return_document=ReturnDocument.BEFORE,
    )
    if reset_doc is None:
        raise HTTPException(status_code=400, detail="Invalid or expired password reset token.")

    user = await db.users.find_one({"_id": reset_doc["userId"]})
    if user is None or user.get("account_status") == "suspended":
        raise HTTPException(status_code=400, detail="Account is unavailable for password reset.")

    await db.users.update_one(
        {"_id": user["_id"]},
        {"$set": {"password_hash": hash_password(password), "updated_at": now}},
    )
    # Revoke all active sessions so any compromised session is immediately logged out.
    await db.sessions.update_many(
        {"userId": user["_id"], "revokedAt": None},
        {"$set": {"revokedAt": now}},
    )
    await append_audit_event(db, action="auth.password.reset_completed", actor=user, entity_type="user", entity_id=user["user_id"])
    return {"message": "Password reset successful. You can now sign in with your new password."}
