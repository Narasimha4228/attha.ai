"""Module 25: Administration & System Configuration (/api/v1/admin)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from pymongo import ReturnDocument

from backend.core.constants import PLATFORM_DOMAINS
from backend.core.helpers import append_audit_event, new_id, paginate_collection, serialize_doc, utc_now
from backend.database import get_db
from backend.middleware.permissions import require_roles
from backend.modules.auth.service import safe_user
from backend.utils.responses import success

router = APIRouter()


class ConfigCreate(BaseModel):
    key: str = Field(min_length=2, max_length=120)
    value: Any
    description: str = Field(default="", max_length=500)


class ConfigUpdate(BaseModel):
    value: Any
    description: str | None = None


@router.get("/dashboard")
async def admin_dashboard(request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    return success(request, {
        "users_total": await db.users.count_documents({}),
        "vendors_pending": await db.vendors.count_documents({"verification_status": "pending_verification"}),
        "companies_pending": await db.companies.count_documents({"verification_status": "pending_verification"}),
        "projects_total": await db.projects.count_documents({}),
        "pending_approvals": await db.milestone_approvals.count_documents({"status": {"$in": ["pending", "partially_approved"]}}),
        "open_disputes": await db.disputes.count_documents({"status": {"$in": ["open", "investigating", "appealed"]}}),
        "payment_orders_total": await db.payment_orders.count_documents({}),
    })


@router.get("/users")
async def admin_users(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    total = await db.users.count_documents({})
    rows = await db.users.find({}).sort("created_at", -1).skip((page - 1) * limit).limit(limit).to_list(length=limit)
    return success(request, [safe_user(u) for u in rows], {"total": total, "page": page, "limit": limit})


@router.get("/vendors")
async def admin_vendors(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    rows, total = await paginate_collection(db.vendors, {}, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.get("/projects")
async def admin_projects(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    rows, total = await paginate_collection(db.projects, {}, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.get("/transactions")
async def admin_transactions(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), admin=Depends(require_roles("administrator", "finance_officer"))):
    rows, total = await paginate_collection(db.payment_orders, {}, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.get("/approvals/pending")
async def admin_pending_approvals(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    rows, total = await paginate_collection(db.milestone_approvals, {"status": {"$in": ["pending", "partially_approved"]}}, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.post("/users/{user_id}/suspend")
async def suspend_user(user_id: str, request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    if admin.get("user_id") == user_id:
        raise HTTPException(status_code=409, detail="Cannot suspend your own account")
    now = utc_now()
    updated = await db.users.find_one_and_update({"user_id": user_id}, {"$set": {"account_status": "suspended", "updated_at": now}}, return_document=ReturnDocument.AFTER)
    if updated is None:
        raise HTTPException(status_code=404, detail="User not found")
    await db.sessions.update_many({"userId": updated["_id"], "revokedAt": None}, {"$set": {"revokedAt": now}})
    await append_audit_event(db, action="admin.user.suspended", actor=admin, entity_type="user", entity_id=user_id)
    return success(request, {"user": safe_user(updated)})


@router.post("/vendors/{vendor_id}/verify")
async def admin_verify_vendor(vendor_id: str, request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    now = utc_now()
    updated = await db.vendors.find_one_and_update({"vendor_id": vendor_id}, {"$set": {"verification_status": "verified", "verified_by": admin["user_id"], "verified_at": now, "updated_at": now}}, return_document=ReturnDocument.AFTER)
    if updated is None:
        updated = await db.companies.find_one_and_update({"company_id": vendor_id}, {"$set": {"verification_status": "verified", "verified_by": admin["user_id"], "verified_at": now, "updated_at": now}}, return_document=ReturnDocument.AFTER)
    if updated is None:
        raise HTTPException(status_code=404, detail="Vendor or company not found")
    await append_audit_event(db, action="admin.vendor.verified", actor=admin, entity_type="vendor", entity_id=vendor_id)
    return success(request, {"vendor_id": vendor_id, "verification_status": "verified"})


@router.post("/configurations", status_code=status.HTTP_201_CREATED)
async def create_config(payload: ConfigCreate, request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    doc = {**payload.model_dump(), "config_id": new_id("CFG"), "updated_by": admin["user_id"], "created_at": utc_now(), "updated_at": utc_now()}
    await db.configurations.insert_one(doc)
    return success(request, {"configuration": serialize_doc(doc)})


@router.patch("/configurations/{config_id}")
async def update_config(config_id: str, payload: ConfigUpdate, request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    changes = {**payload.model_dump(exclude_none=True), "updated_by": admin["user_id"], "updated_at": utc_now()}
    updated = await db.configurations.find_one_and_update({"config_id": config_id}, {"$set": changes}, return_document=ReturnDocument.AFTER)
    if updated is None:
        raise HTTPException(status_code=404, detail="Configuration not found")
    return success(request, {"configuration": serialize_doc(updated)})


@router.get("/system/health")
async def system_health(request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator", "security_officer"))):
    return success(request, {"status": "ok", "database": "connected", "architecture": "modular_monolith_fastapi", "timestamp": utc_now().isoformat().replace("+00:00", "Z")})


@router.get("/system/services")
async def system_services(request: Request, admin=Depends(require_roles("administrator", "security_officer"))):
    return success(request, PLATFORM_DOMAINS)


@router.get("/system/integrations")
async def system_integrations(request: Request, admin=Depends(require_roles("administrator", "security_officer"))):
    return success(request, [
        {"provider": "MongoDB", "status": "connected" if getattr(request.app.state, "db", None) is not None else "unavailable"},
        {"provider": "Email / SMS / OTP", "status": "not_configured"},
        {"provider": "UPI Payment Aggregator", "status": "not_configured"},
        {"provider": "AWS S3 Private Vault", "status": "not_configured"},
        {"provider": "AWS KMS", "status": "not_configured"},
        {"provider": "eSign / RFC-3161 TSA", "status": "not_configured"},
        {"provider": "Amazon Bedrock", "status": "not_configured"},
        {"provider": "Hyperledger Fabric", "status": "not_configured"},
    ])
