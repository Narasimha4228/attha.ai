from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pymongo.errors import DuplicateKeyError

from backend.core.constants import ROLE_PERMISSIONS
from backend.core.helpers import append_audit_event, is_admin, new_id, paginate_collection, serialize_docs, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.middleware.permissions import require_roles
from backend.modules.auth.service import safe_user
from backend.modules.users import controller
from backend.modules.users.schemas import (
    DelegateRequest,
    RegistrationProfileUpdate,
    RoleAssignRequest,
    UserCreateByAdmin,
    UserUpdateRequest,
)
from backend.utils.responses import success
from backend.utils.security import hash_password

router = APIRouter()


@router.get("/me/registration-profile")
async def get_registration_profile(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return await controller.registration_profile(request, db, user)


@router.patch("/me/registration-profile")
async def patch_registration_profile(payload: RegistrationProfileUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return await controller.update_registration_profile(payload, request, db, user)


@router.get("/me")
async def current_profile(request: Request, user=Depends(get_current_user)):
    return await controller.current_profile(request, user)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_user(payload: UserCreateByAdmin, request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    now = utc_now()
    user_id = new_id("USER")
    roles = list({payload.account_type.value, *[r.value for r in payload.roles]})
    doc = {
        "user_id": user_id,
        "full_name": payload.full_name,
        "email": str(payload.email).lower(),
        "mobile": payload.mobile,
        "password_hash": hash_password(payload.password),
        "account_type": payload.account_type.value,
        "roles": roles,
        "account_status": "active",
        "company_id": None,
        "created_at": now,
        "updated_at": now,
    }
    try:
        await db.users.insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Email or mobile number is already registered") from None
    await append_audit_event(db, action="user.created", actor=admin, entity_type="user", entity_id=user_id, details={"account_type": payload.account_type.value})
    return success(request, {"user": safe_user(doc)})


@router.get("")
async def list_users(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    role: str | None = Query(default=None),
    account_status: str | None = Query(default=None, alias="status"),
    db=Depends(get_db),
    admin=Depends(require_roles("administrator", "security_officer", "auditor")),
):
    query: dict[str, Any] = {}
    if role:
        query["$or"] = [{"account_type": role}, {"roles": role}]
    if account_status:
        query["account_status"] = account_status
    total = await db.users.count_documents(query)
    rows = await db.users.find(query).sort("created_at", -1).skip((page - 1) * limit).limit(limit).to_list(length=limit)
    return success(request, [safe_user(row) for row in rows], {"total": total, "page": page, "limit": limit})


@router.get("/{user_id}")
async def user_profile(user_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return await controller.user_profile(user_id, request, db, user)


@router.patch("/{user_id}")
async def update_user(user_id: str, payload: UserUpdateRequest, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    if user.get("user_id") != user_id and not is_admin(user):
        raise HTTPException(status_code=403, detail="You cannot modify another user's profile")
    changes = payload.model_dump(exclude_none=True)
    if not changes:
        return success(request, {"user": safe_user(user)})
    changes["updated_at"] = utc_now()
    try:
        updated = await db.users.find_one_and_update({"user_id": user_id}, {"$set": changes}, return_document=True)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Mobile number is already in use") from None
    if updated is None:
        raise HTTPException(status_code=404, detail="User not found")
    await append_audit_event(db, action="user.updated", actor=user, entity_type="user", entity_id=user_id, details={"fields": list(changes.keys())})
    return success(request, {"user": safe_user(updated)})


@router.delete("/{user_id}")
async def deactivate_user(user_id: str, request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    if admin.get("user_id") == user_id:
        raise HTTPException(status_code=409, detail="You cannot deactivate your own administrator account")
    now = utc_now()
    updated = await db.users.find_one_and_update(
        {"user_id": user_id},
        {"$set": {"account_status": "suspended", "updated_at": now}},
        return_document=True,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="User not found")
    await db.sessions.update_many({"userId": updated["_id"], "revokedAt": None}, {"$set": {"revokedAt": now}})
    await append_audit_event(db, action="user.deactivated", actor=admin, entity_type="user", entity_id=user_id)
    return success(request, {"user_id": user_id, "account_status": "suspended"})


@router.patch("/{user_id}/role")
async def change_user_role(user_id: str, payload: RoleAssignRequest, request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    chosen = payload.account_type or payload.role
    if chosen is None:
        raise HTTPException(status_code=422, detail="account_type or role is required")
    result = await db.users.update_one(
        {"user_id": user_id},
        {"$set": {"account_type": chosen.value, "updated_at": utc_now()}, "$addToSet": {"roles": chosen.value}},
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="User not found")
    await append_audit_event(db, action="user.role.changed", actor=admin, entity_type="user", entity_id=user_id, details={"role": chosen.value})
    return success(request, {"user_id": user_id, "account_type": chosen.value})


@router.post("/{user_id}/roles")
async def assign_role(user_id: str, payload: RoleAssignRequest, request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    chosen = payload.role or payload.account_type
    if chosen is None:
        raise HTTPException(status_code=422, detail="role is required")
    updated = await db.users.find_one_and_update(
        {"user_id": user_id},
        {"$addToSet": {"roles": chosen.value}, "$set": {"updated_at": utc_now()}},
        return_document=True,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="User not found")
    await append_audit_event(db, action="user.role.assigned", actor=admin, entity_type="user", entity_id=user_id, details={"role": chosen.value})
    return success(request, {"user_id": user_id, "roles": updated.get("roles", [updated["account_type"]])})


@router.delete("/{user_id}/roles/{role_id}")
async def remove_role(user_id: str, role_id: str, request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    target = await db.users.find_one({"user_id": user_id})
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.get("account_type") == role_id:
        raise HTTPException(status_code=409, detail="Cannot remove the user's primary account_type role; change primary role first")
    updated = await db.users.find_one_and_update(
        {"user_id": user_id},
        {"$pull": {"roles": role_id}, "$set": {"updated_at": utc_now()}},
        return_document=True,
    )
    await append_audit_event(db, action="user.role.removed", actor=admin, entity_type="user", entity_id=user_id, details={"role": role_id})
    return success(request, {"user_id": user_id, "roles": updated.get("roles", [updated["account_type"]])})


@router.get("/{user_id}/permissions")
async def user_permissions(user_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    if user.get("user_id") != user_id and not is_admin(user):
        raise HTTPException(status_code=403, detail="You cannot view another user's permissions")
    target = await db.users.find_one({"user_id": user_id})
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    roles = list(set([target["account_type"], *(target.get("roles") or [])]))
    perms = sorted({perm for role in roles for perm in ROLE_PERMISSIONS.get(role, [])})
    return success(request, {"user_id": user_id, "roles": roles, "permissions": perms})


@router.post("/{user_id}/delegate")
async def assign_delegate(user_id: str, payload: DelegateRequest, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    if user.get("user_id") != user_id and not is_admin(user):
        raise HTTPException(status_code=403, detail="You cannot assign delegates for another user")
    delegate = await db.users.find_one({"user_id": payload.delegate_user_id}, {"user_id": 1, "account_type": 1})
    if delegate is None:
        raise HTTPException(status_code=404, detail="Delegate user not found")
    entry = {
        "delegation_id": new_id("DEL"),
        "principal_user_id": user_id,
        "delegate_user_id": payload.delegate_user_id,
        "scope": payload.scope,
        "note": payload.note,
        "cannot_sign_for_principal": True,
        "created_at": utc_now(),
    }
    await db.delegations.insert_one(entry)
    await append_audit_event(db, action="user.delegate.assigned", actor=user, entity_type="user", entity_id=user_id, details={"delegate_user_id": payload.delegate_user_id, "scope": payload.scope})
    return success(request, {"delegation": serialize_docs([entry])[0]})


@router.get("/{user_id}/activity")
async def user_activity(
    user_id: str,
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    if user.get("user_id") != user_id and not is_admin(user) and user.get("account_type") not in {"auditor", "security_officer"}:
        raise HTTPException(status_code=403, detail="You cannot view another user's activity history")
    query = {"$or": [{"actor_user_id": user_id}, {"entity_id": user_id}]}
    rows, total = await paginate_collection(db.audit_events, query, page=page, limit=limit, sort_field="sequence")
    return success(request, rows, {"total": total, "page": page, "limit": limit})
