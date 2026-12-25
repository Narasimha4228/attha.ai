"""Module 07: RFQ Management (/api/v1/rfqs)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from pymongo import ReturnDocument

from backend.core.constants import ADMIN_ROLES, VENDOR_ROLES
from backend.core.helpers import append_audit_event, check_owner_or_role, emit_notification, is_admin, new_id, paginate_collection, serialize_doc, serialize_value, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.utils.responses import success

router = APIRouter()


class RfqInvitePayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    vendor_ids: list[str] = Field(min_length=1, max_length=100)
    message: str = Field(default="", max_length=1000)


class RfqResponsePayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    vendor_id: str | None = Field(default=None, max_length=80)
    quoted_amount_paise: int = Field(gt=0)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    lead_time_days: int = Field(gt=0, le=1000)
    notes: str = Field(default="", max_length=4000)


class RfqAmendmentPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    summary: str = Field(min_length=5, max_length=2000)
    new_due_date: datetime | None = None


async def _get_rfq(db, rfq_id: str) -> dict[str, Any]:
    doc = await db.rfqs.find_one({"rfq_id": rfq_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="RFQ not found")
    return doc


@router.get("")
async def list_rfqs(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    rfq_status: str | None = Query(default=None, alias="status"),
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    query: dict[str, Any] = {}
    if rfq_status:
        query["status"] = rfq_status
    if not is_admin(user):
        if user.get("account_type") in VENDOR_ROLES:
            vendor_ids = [user.get("company_id")] if user.get("company_id") else []
            vendor_docs = await db.vendors.find({"authorized_user_ids": str(user["_id"])}, {"vendor_id": 1}).to_list(length=50)
            vendor_ids.extend(v["vendor_id"] for v in vendor_docs)
            query["$or"] = [{"status": "open"}, {"invitations.vendor_id": {"$in": [v for v in vendor_ids if v]}}]
        else:
            query["owner_id"] = str(user["_id"])
    rows, total = await paginate_collection(db.rfqs, query, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.get("/{rfq_id}")
async def get_rfq(rfq_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_rfq(db, rfq_id)
    if not is_admin(user) and doc.get("owner_id") != str(user["_id"]) and user.get("account_type") not in VENDOR_ROLES:
        raise HTTPException(status_code=403, detail="You do not have access to this RFQ")
    safe = serialize_doc(doc)
    if user.get("account_type") in VENDOR_ROLES and doc.get("owner_id") != str(user["_id"]):
        # Confidentiality: vendors only see their own submitted quotations.
        safe["responses"] = [r for r in safe.get("responses", []) if r.get("submitted_by") == str(user["_id"])]
    return success(request, {"rfq": safe})


@router.post("/{rfq_id}/invitations", status_code=status.HTTP_201_CREATED)
async def invite_vendors(rfq_id: str, payload: RfqInvitePayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_rfq(db, rfq_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    now = utc_now()
    existing_ids = {inv["vendor_id"] for inv in doc.get("invitations", [])}
    new_invs = [{"vendor_id": vid, "message": payload.message, "status": "invited", "invited_at": now} for vid in payload.vendor_ids if vid not in existing_ids]
    if new_invs:
        await db.rfqs.update_one({"rfq_id": rfq_id}, {"$push": {"invitations": {"$each": new_invs}}, "$set": {"updated_at": now}})
        for inv in new_invs:
            vendor = await db.vendors.find_one({"vendor_id": inv["vendor_id"]}, {"owner_id": 1})
            if vendor and vendor.get("owner_id"):
                await emit_notification(db, recipient_id=vendor["owner_id"], title="New RFQ Invitation", message=f"You have been invited to quote on {doc['title']}", category="rfq", entity_type="rfq", entity_id=rfq_id)
    return success(request, {"rfq_id": rfq_id, "invited": serialize_value(new_invs)})


@router.get("/{rfq_id}/invitations")
async def list_invitations(rfq_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_rfq(db, rfq_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    return success(request, serialize_value(doc.get("invitations", [])))


@router.post("/{rfq_id}/responses", status_code=status.HTTP_201_CREATED)
async def submit_response(rfq_id: str, payload: RfqResponsePayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    if user.get("account_type") not in {*VENDOR_ROLES, "facilitation_centre", "administrator"}:
        raise HTTPException(status_code=403, detail="Only vendors can submit RFQ quotations")
    doc = await _get_rfq(db, rfq_id)
    if doc.get("status") != "open":
        raise HTTPException(status_code=409, detail="This RFQ is no longer accepting quotations")
    now = utc_now()
    resp = {
        **payload.model_dump(),
        "response_id": new_id("QTE"),
        "vendor_id": payload.vendor_id or user.get("company_id") or user["user_id"],
        "submitted_by": str(user["_id"]),
        "submitted_by_user_id": user["user_id"],
        "submitted_at": now,
    }
    await db.rfqs.update_one({"rfq_id": rfq_id}, {"$push": {"responses": resp}, "$set": {"updated_at": now}})
    await append_audit_event(db, action="rfq.response.submitted", actor=user, entity_type="rfq", entity_id=rfq_id, details={"response_id": resp["response_id"]})
    await emit_notification(db, recipient_id=doc["owner_id"], title="New RFQ Quotation", message=f"A vendor submitted a quotation on {doc['title']}", category="rfq", entity_type="rfq", entity_id=rfq_id)
    return success(request, {"response": serialize_value(resp)})


@router.get("/{rfq_id}/responses")
async def list_responses(rfq_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_rfq(db, rfq_id)
    responses = serialize_value(doc.get("responses", []))
    if is_admin(user) or doc.get("owner_id") == str(user["_id"]):
        return success(request, responses)
    if user.get("account_type") in VENDOR_ROLES:
        return success(request, [r for r in responses if r.get("submitted_by") == str(user["_id"])])
    raise HTTPException(status_code=403, detail="You are not authorized to view RFQ quotations")


@router.post("/{rfq_id}/amendments", status_code=status.HTTP_201_CREATED)
async def add_amendment(rfq_id: str, payload: RfqAmendmentPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_rfq(db, rfq_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    now = utc_now()
    amend = {**payload.model_dump(exclude_none=True), "amendment_id": new_id("AMD", 8), "issued_by": user["user_id"], "issued_at": now}
    updates: dict[str, Any] = {"updated_at": now}
    if payload.new_due_date:
        updates["due_date"] = payload.new_due_date
    await db.rfqs.update_one({"rfq_id": rfq_id}, {"$push": {"amendments": amend}, "$set": updates})
    await append_audit_event(db, action="rfq.amended", actor=user, entity_type="rfq", entity_id=rfq_id)
    return success(request, {"amendment": serialize_value(amend)})


@router.post("/{rfq_id}/close")
async def close_rfq(rfq_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_rfq(db, rfq_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    updated = await db.rfqs.find_one_and_update({"rfq_id": rfq_id}, {"$set": {"status": "closed", "closed_at": utc_now(), "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    await append_audit_event(db, action="rfq.closed", actor=user, entity_type="rfq", entity_id=rfq_id)
    return success(request, {"rfq": serialize_doc(updated)})
