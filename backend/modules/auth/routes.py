from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from backend.config import settings
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.modules.auth import controller, service
from backend.modules.auth.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    MfaVerifyRequest,
    OtpSendRequest,
    OtpVerifyRequest,
    RegisterRequest,
    ResetPasswordRequest,
    VerifyTokenRequest,
)
from backend.rate_limit import limiter
from backend.utils.responses import success

router = APIRouter()


@router.post("/register", status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
async def register(payload: RegisterRequest, request: Request, db=Depends(get_db)):
    return await controller.register(payload, request, db)


@router.post("/login")
@limiter.limit(settings.login_rate_limit)
async def login(payload: LoginRequest, request: Request, response: Response, db=Depends(get_db)):
    return await controller.login(payload, request, response, db)


@router.post("/logout")
async def logout(request: Request, response: Response, db=Depends(get_db)):
    return await controller.logout(request, response, db)


@router.post("/refresh")
@limiter.limit("20/minute")
async def refresh(request: Request, response: Response, db=Depends(get_db)):
    return await controller.refresh(request, response, db)


@router.get("/me")
async def me(request: Request, user=Depends(get_current_user)):
    return success(request, {"user": service.safe_user(user)})


@router.get("/sessions")
async def list_sessions(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.list_user_sessions(db, user))


@router.delete("/sessions/{session_id}")
async def revoke_session_by_id(session_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    await service.revoke_session_by_id(db, user, session_id)
    return success(request, {"session_id": session_id, "revoked": True})


@router.post("/verify-email", responses={503: {"description": "Email verification provider is not configured"}})
async def verify_email(payload: VerifyTokenRequest):
    raise HTTPException(status_code=503, detail="Email verification provider is not configured")


@router.post("/verify-mobile", responses={503: {"description": "SMS verification provider is not configured"}})
async def verify_mobile(payload: VerifyTokenRequest):
    raise HTTPException(status_code=503, detail="SMS verification provider is not configured")


@router.post("/otp/send", responses={503: {"description": "OTP delivery provider is not configured"}})
async def otp_send(payload: OtpSendRequest):
    raise HTTPException(status_code=503, detail="OTP delivery provider is not configured")


@router.post("/otp/verify", responses={503: {"description": "OTP verification provider is not configured"}})
async def otp_verify(payload: OtpVerifyRequest):
    raise HTTPException(status_code=503, detail="OTP verification provider is not configured")


@router.post("/mfa/enable", responses={503: {"description": "MFA provider is not configured"}})
async def mfa_enable(user=Depends(get_current_user)):
    raise HTTPException(status_code=503, detail="MFA authenticator enrolment is not configured")


@router.post("/mfa/verify", responses={503: {"description": "MFA provider is not configured"}})
async def mfa_verify(payload: MfaVerifyRequest, user=Depends(get_current_user)):
    raise HTTPException(status_code=503, detail="MFA verification is not configured")


@router.post("/password/forgot", responses={503: {"description": "Email delivery provider is not configured"}})
@limiter.limit("5/minute")
async def forgot_password(payload: ForgotPasswordRequest, request: Request, db=Depends(get_db)):
    return success(request, await service.request_password_reset(db, str(payload.email)))


@router.post("/password/reset")
@limiter.limit("5/minute")
async def reset_password(payload: ResetPasswordRequest, request: Request, db=Depends(get_db)):
    return success(request, await service.reset_password(db, payload.token, payload.password))
