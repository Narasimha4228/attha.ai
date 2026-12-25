from typing import Any

from fastapi import HTTPException

from backend.modules.auth.service import safe_user


async def get_user(db, user_id: str, requester: dict[str, Any]) -> dict[str, Any]:
    if requester.get("user_id") != user_id and requester.get("account_type") != "administrator":
        raise HTTPException(status_code=403, detail="You cannot access another user's profile")
    user = await db.users.find_one({"user_id": user_id})
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return safe_user(user)
