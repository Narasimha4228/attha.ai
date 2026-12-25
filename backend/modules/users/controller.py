from datetime import UTC, datetime

from fastapi import HTTPException, Request

from backend.core.constants import CONSULTANT_ROLES
from backend.modules.users.service import get_user
from backend.utils.responses import success


async def current_profile(request: Request, user):
    from backend.modules.auth.service import safe_user

    return success(request, {"user": safe_user(user)})


async def user_profile(user_id: str, request: Request, db, requester):
    return success(request, {"user": await get_user(db, user_id, requester)})


async def registration_profile(request: Request, db, user):
    return success(request, {"registration_profile": user.get("registration_profile", {})})


async def update_registration_profile(payload, request: Request, db, user):
    if user.get("account_type") not in CONSULTANT_ROLES:
        raise HTTPException(status_code=403, detail="This registration profile is for consultant accounts")
    await db.users.update_one(
        {"_id": user["_id"]},
        {"$set": {"registration_profile": payload.registration_profile, "updated_at": datetime.now(UTC)}},
    )
    return success(request, {"registration_profile": payload.registration_profile})
