from datetime import UTC, datetime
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
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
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


async def request_password_reset(db, email: str) -> None:
    raise HTTPException(status_code=503, detail="Password reset email delivery is not configured")


async def reset_password(db, token: str, password: str) -> None:
    raise HTTPException(status_code=503, detail="Password reset email delivery is not configured")
