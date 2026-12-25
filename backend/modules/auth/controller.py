from fastapi import HTTPException, Request, Response

from backend.config import settings
from backend.modules.auth import service
from backend.modules.auth.schemas import LoginRequest, RegisterRequest
from backend.utils.responses import success
from backend.utils.security import get_jwt_secret


def set_auth_cookies(response: Response, access_token: str, refresh_token: str, remember_me: bool = False) -> None:
    response.set_cookie("attha_access", access_token, httponly=True, secure=settings.cookie_secure, samesite="lax", max_age=settings.access_token_minutes * 60, path="/")
    refresh_days = settings.refresh_token_days if remember_me else 1
    response.set_cookie("attha_refresh", refresh_token, httponly=True, secure=settings.cookie_secure, samesite="lax", max_age=refresh_days * 86400, path="/api/v1/auth")


async def register(payload: RegisterRequest, request: Request, db):
    get_jwt_secret()
    user = await service.register_user(db, payload)
    return success(request, {"user": user, "next_action": "login"})


async def login(payload: LoginRequest, request: Request, response: Response, db):
    get_jwt_secret()
    user = await service.authenticate_user(db, payload.identifier or str(payload.email), payload.password)
    access_token, refresh_token = await service.issue_session(db, user, payload.remember_me)
    set_auth_cookies(response, access_token, refresh_token, payload.remember_me)
    return success(request, {"user": service.safe_user(user)})


async def refresh(request: Request, response: Response, db):
    refresh_token = request.cookies.get("attha_refresh")
    if not refresh_token:
        raise HTTPException(status_code=401, detail="Refresh token is missing")
    user, access_token, new_refresh, remember_me = await service.rotate_session(db, refresh_token)
    set_auth_cookies(response, access_token, new_refresh, remember_me)
    return success(request, {"user": service.safe_user(user)})


async def logout(request: Request, response: Response, db):
    await service.revoke_session(db, request.cookies.get("attha_refresh"))
    response.delete_cookie("attha_access", path="/", httponly=True, secure=settings.cookie_secure, samesite="lax")
    response.delete_cookie("attha_refresh", path="/api/v1/auth", httponly=True, secure=settings.cookie_secure, samesite="lax")
    return success(request, {"logged_out": True})
