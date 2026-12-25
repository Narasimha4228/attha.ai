"""Module 10: Contracts (/api/v1/contracts) & Purchase Orders (/api/v1/orders)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from pymongo import ReturnDocument

from backend.core.constants import ADMIN_ROLES, VENDOR_ROLES
from backend.core.helpers import append_audit_event, check_owner_or_role, is_admin, new_id, paginate_collection, serialize_doc, serialize_value, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.middleware.permissions import require_roles
from backend.utils.responses import success

contracts_router = APIRouter()
orders_router = APIRouter()


class ContractCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=4, max_length=160)
    requirement_id: str | None = Field(default=None, max_length=100)
    vendor_id: str = Field(min_length=2, max_length=100)
    value_paise: int = Field(ge=0)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    terms: str = Field(default="", max_length=8000)
    start_date: datetime | None = None
    end_date: datetime | None = None


class ContractUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str | None = Field(default=None, max_length=160)
    value_paise: int | None = Field(default=None, ge=0)
    terms: str | None = Field(default=None, max_length=8000)
    end_date: datetime | None = None


class TerminatePayload(BaseModel):
    reason: str = Field(min_length=5, max_length=2000)


class OrderCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=4, max_length=160)
    contract_id: str | None = Field(default=None, max_length=100)
    vendor_id: str = Field(min_length=2, max_length=100)
    amount_paise: int = Field(gt=0)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    delivery_due_date: datetime | None = None
    notes: str = Field(default="", max_length=2000)


class OrderUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str | None = Field(default=None, max_length=160)
    amount_paise: int | None = Field(default=None, gt=0)
    notes: str | None = Field(default=None, max_length=2000)


class AssignSupplierPayload(BaseModel):
    vendor_id: str = Field(min_length=2, max_length=100)


async def _get_contract(db, contract_id: str) -> dict[str, Any]:
    doc = await db.contracts.find_one({"contract_id": contract_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Contract not found")
    return doc


@contracts_router.post("", status_code=status.HTTP_201_CREATED)
async def create_contract(payload: ContractCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("buyer", "administrator"))):
    now = utc_now()
    contract_id = new_id("CTR")
    doc = {
        **payload.model_dump(),
        "contract_id": contract_id,
        "owner_id": str(user["_id"]),
        "status": "draft",
        "signatures": [],
        "history": [{"event": "created", "actor_user_id": user["user_id"], "at": now}],
        "created_at": now,
        "updated_at": now,
    }
    await db.contracts.insert_one(doc)
    await append_audit_event(db, action="contract.created", actor=user, entity_type="contract", entity_id=contract_id)
    return success(request, {"contract": serialize_doc(doc)})


@contracts_router.get("")
async def list_contracts(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(get_current_user)):
    query: dict[str, Any] = {} if is_admin(user) or user.get("account_type") == "auditor" else {"$or": [{"owner_id": str(user["_id"])}, {"vendor_id": user.get("company_id") or "__none__"}]}
    rows, total = await paginate_collection(db.contracts, query, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@contracts_router.get("/{contract_id}")
async def get_contract(contract_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_contract(db, contract_id)
    if not is_admin(user) and user.get("account_type") != "auditor" and doc.get("owner_id") != str(user["_id"]) and doc.get("vendor_id") != user.get("company_id"):
        raise HTTPException(status_code=403, detail="Not authorized to view this contract")
    return success(request, {"contract": serialize_doc(doc)})


@contracts_router.patch("/{contract_id}")
async def amend_contract(contract_id: str, payload: ContractUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_contract(db, contract_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    if doc.get("status") != "draft":
        raise HTTPException(status_code=409, detail="Only draft contracts can be amended")
    changes = payload.model_dump(exclude_none=True)
    now = utc_now()
    changes["updated_at"] = now
    updated = await db.contracts.find_one_and_update(
        {"contract_id": contract_id},
        {"$set": changes, "$push": {"history": {"event": "amended", "actor_user_id": user["user_id"], "at": now}}},
        return_document=ReturnDocument.AFTER,
    )
    return success(request, {"contract": serialize_doc(updated)})


@contracts_router.post("/{contract_id}/submit-signature")
async def submit_signature(contract_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_contract(db, contract_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    now = utc_now()
    updated = await db.contracts.find_one_and_update(
        {"contract_id": contract_id},
        {"$set": {"status": "pending_signature", "signature_provider_status": "provider_required", "updated_at": now}, "$push": {"history": {"event": "submitted_for_signature", "actor_user_id": user["user_id"], "at": now}}},
        return_document=ReturnDocument.AFTER,
    )
    await append_audit_event(db, action="contract.signature.requested", actor=user, entity_type="contract", entity_id=contract_id)
    return success(request, {"contract": serialize_doc(updated), "provider_notice": "External eSign provider not configured; signature status tracked internally."})


@contracts_router.get("/{contract_id}/signatures")
async def contract_signatures(contract_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_contract(db, contract_id)
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "auditor"))
    return success(request, serialize_value(doc.get("signatures", [])))


@contracts_router.post("/{contract_id}/activate")
async def activate_contract(contract_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_contract(db, contract_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    now = utc_now()
    updated = await db.contracts.find_one_and_update(
        {"contract_id": contract_id},
        {"$set": {"status": "active", "activated_at": now, "updated_at": now}, "$push": {"history": {"event": "activated", "actor_user_id": user["user_id"], "at": now}}},
        return_document=ReturnDocument.AFTER,
    )
    await append_audit_event(db, action="contract.activated", actor=user, entity_type="contract", entity_id=contract_id)
    return success(request, {"contract": serialize_doc(updated)})


@contracts_router.post("/{contract_id}/terminate")
async def terminate_contract(contract_id: str, payload: TerminatePayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_contract(db, contract_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    now = utc_now()
    updated = await db.contracts.find_one_and_update(
        {"contract_id": contract_id},
        {"$set": {"status": "terminated", "termination_reason": payload.reason, "terminated_at": now, "updated_at": now}, "$push": {"history": {"event": "terminated", "reason": payload.reason, "actor_user_id": user["user_id"], "at": now}}},
        return_document=ReturnDocument.AFTER,
    )
    await append_audit_event(db, action="contract.terminated", actor=user, entity_type="contract", entity_id=contract_id)
    return success(request, {"contract": serialize_doc(updated)})


@contracts_router.get("/{contract_id}/history")
async def contract_history(contract_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_contract(db, contract_id)
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "auditor"))
    return success(request, serialize_value(doc.get("history", [])))


async def _get_order(db, order_id: str) -> dict[str, Any]:
    doc = await db.purchase_orders.find_one({"order_id": order_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    return doc


@orders_router.post("", status_code=status.HTTP_201_CREATED)
async def create_order(payload: OrderCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("buyer", "administrator"))):
    now = utc_now()
    order_id = new_id("PO")
    doc = {
        **payload.model_dump(),
        "order_id": order_id,
        "owner_id": str(user["_id"]),
        "status": "issued",
        "history": [{"event": "created", "actor_user_id": user["user_id"], "at": now}],
        "created_at": now,
        "updated_at": now,
    }
    await db.purchase_orders.insert_one(doc)
    await append_audit_event(db, action="order.created", actor=user, entity_type="order", entity_id=order_id)
    return success(request, {"order": serialize_doc(doc)})


@orders_router.get("")
async def list_orders(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(get_current_user)):
    query: dict[str, Any] = {} if is_admin(user) or user.get("account_type") == "auditor" else {"$or": [{"owner_id": str(user["_id"])}, {"vendor_id": user.get("company_id") or "__none__"}]}
    rows, total = await paginate_collection(db.purchase_orders, query, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@orders_router.get("/{order_id}")
async def get_order(order_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_order(db, order_id)
    if not is_admin(user) and doc.get("owner_id") != str(user["_id"]) and doc.get("vendor_id") != user.get("company_id"):
        raise HTTPException(status_code=403, detail="Not authorized to view this order")
    return success(request, {"order": serialize_doc(doc)})


@orders_router.patch("/{order_id}")
async def update_order(order_id: str, payload: OrderUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_order(db, order_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    changes = payload.model_dump(exclude_none=True)
    changes["updated_at"] = utc_now()
    updated = await db.purchase_orders.find_one_and_update({"order_id": order_id}, {"$set": changes}, return_document=ReturnDocument.AFTER)
    return success(request, {"order": serialize_doc(updated)})


@orders_router.post("/{order_id}/assign")
async def assign_supplier(order_id: str, payload: AssignSupplierPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_order(db, order_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    now = utc_now()
    updated = await db.purchase_orders.find_one_and_update(
        {"order_id": order_id},
        {"$set": {"vendor_id": payload.vendor_id, "status": "assigned", "updated_at": now}, "$push": {"history": {"event": "assigned", "vendor_id": payload.vendor_id, "at": now}}},
        return_document=ReturnDocument.AFTER,
    )
    return success(request, {"order": serialize_doc(updated)})


@orders_router.post("/{order_id}/confirm")
async def confirm_order(order_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles(*VENDOR_ROLES, "administrator"))):
    doc = await _get_order(db, order_id)
    if not is_admin(user) and doc.get("vendor_id") not in {user.get("company_id"), user["user_id"]}:
        raise HTTPException(status_code=403, detail="Only the assigned vendor can confirm this order")
    now = utc_now()
    updated = await db.purchase_orders.find_one_and_update(
        {"order_id": order_id},
        {"$set": {"status": "confirmed", "confirmed_at": now, "updated_at": now}, "$push": {"history": {"event": "confirmed", "actor_user_id": user["user_id"], "at": now}}},
        return_document=ReturnDocument.AFTER,
    )
    await append_audit_event(db, action="order.confirmed", actor=user, entity_type="order", entity_id=order_id)
    return success(request, {"order": serialize_doc(updated)})


@orders_router.get("/{order_id}/status")
async def order_status(order_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_order(db, order_id)
    if not is_admin(user) and doc.get("owner_id") != str(user["_id"]) and doc.get("vendor_id") != user.get("company_id"):
        raise HTTPException(status_code=403, detail="Not authorized to view this order status")
    return success(request, {"order_id": order_id, "status": doc.get("status")})


@orders_router.get("/{order_id}/history")
async def order_history(order_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_order(db, order_id)
    if not is_admin(user) and doc.get("owner_id") != str(user["_id"]) and doc.get("vendor_id") != user.get("company_id"):
        raise HTTPException(status_code=403, detail="Not authorized to view this order history")
    return success(request, serialize_value(doc.get("history", [])))
