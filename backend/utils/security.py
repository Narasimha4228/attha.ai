import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
from fastapi import HTTPException, Request
from jose import JWTError, jwt
from bson import ObjectId

from backend.config import settings
from backend.database import get_db
from fastapi import Depends


def get_jwt_secret() -> str:
    if not settings.jwt_secret or len(settings.jwt_secret) < 32 or settings.jwt_secret.startswith("replace-with-"):
        raise HTTPException(status_code=503, detail="Authentication is not configured with a valid JWT secret")
    return settings.jwt_secret


def password_digest(password: str) -> bytes:
    return hashlib.sha256(password.encode("utf-8")).digest()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password_digest(password), bcrypt.gensalt(rounds=settings.bcrypt_rounds)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password_digest(password), password_hash.encode("ascii"))
    except (ValueError, TypeError):
        return False


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_access_token(user: dict[str, Any]) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {"sub": str(user["_id"]), "role": user["account_type"], "iss": settings.jwt_issuer, "iat": int(now.timestamp()), "exp": int((now + timedelta(minutes=settings.access_token_minutes)).timestamp()), "type": "access"},
        get_jwt_secret(),
        algorithm="HS256",
    )


def create_refresh_token(days: int | None = None) -> tuple[str, datetime]:
    return secrets.token_urlsafe(48), datetime.now(UTC) + timedelta(days=days if days is not None else settings.refresh_token_days)


async def get_current_user(request: Request, db=Depends(get_db)) -> dict[str, Any]:
    token = request.cookies.get("attha_access")
    if not token:
        header = request.headers.get("Authorization", "")
        if header.startswith("Bearer "):
            token = header.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        claims = jwt.decode(token, get_jwt_secret(), algorithms=["HS256"], issuer=settings.jwt_issuer, options={"require_exp": True, "require_iss": True})
        if claims.get("type") != "access":
            raise JWTError("Unexpected token type")
        user_id = ObjectId(claims["sub"])
    except (JWTError, KeyError, TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid or expired access token") from None
    user = await db.users.find_one({"_id": user_id})
    if user is None or user.get("account_status") == "suspended":
        raise HTTPException(status_code=401, detail="Account is unavailable")
    return user
