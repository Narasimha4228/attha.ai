from collections.abc import Callable
from typing import Any

from fastapi import Depends, HTTPException

from backend.core.helpers import has_any_role
from backend.middleware.auth import get_current_user


def require_roles(*roles: str) -> Callable[..., Any]:
    async def permission_check(user=Depends(get_current_user)):
        if not has_any_role(user, roles):
            raise HTTPException(status_code=403, detail="Your account role cannot perform this action")
        return user

    return permission_check
