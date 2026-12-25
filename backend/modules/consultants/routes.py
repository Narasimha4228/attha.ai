"""Module 15: Consultants (/api/v1/consultants) & Assignments (/api/v1/consultant-assignments)."""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from pymongo import ReturnDocument

from backend.core.constants import ADMIN_ROLES, CONSULTANT_ROLES
from backend.core.helpers import append_audit_event, check_owner_or_role, is_admin, new_id, paginate_collection, serialize_doc, serialize_docs, serialize_value, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.middleware.permissions import require_roles
from backend.utils.responses import success

consultants_router = APIRouter()
assignments_router = APIRouter()


class ConsultantCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=2, max_length=160)
    category: str = Field(default="engineering", max_length=80)
    description: str = Field(default="", max_length=2000)
    specialisations: list[str] = Field(default_factory=list, max_length=40)
    service_regions: list[str] = Field(default_factory=list, max_length=40)


class ConsultantUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str | None = Field(default=None, max_length=160)
    category: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=2000)


class ItemEntry(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    details: str = Field(default="", max_length=2000)
    year: int | None = None


class AssignmentCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    consultant_id: str = Field(min_length=2, max_length=100)
    project_id: str = Field(min_length=2, max_length=100)
    scope: str = Field(min_length=5, max_length=2000)
    fee_paise: int = Field(default=0, ge=0)


class ReportPayload(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    summary: str = Field(min_length=5, max_length=8000)


class InvoicePayload(BaseModel):
    invoice_number: str = Field(min_length=2, max_length=80)
    amount_paise: int = Field(gt=0)
    notes: str = Field(default="", max_length=1000)


async def _get_consultant(db, consultant_id: str) -> dict[str, Any]:
    doc = await db.consultants.find_one({"consultant_id": consultant_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Consultant not found")
    return doc


@consultants_router.post("", status_code=status.HTTP_201_CREATED)
async def register_consultant(payload: ConsultantCreate, request: Request, db=Depends(get_db), user=Depends(require_roles(*CONSULTANT_ROLES, "administrator"))):
    now = utc_now()
    cid = new_id("CON")
    doc = {
        **payload.model_dump(),
        "consultant_id": cid,
        "owner_id": str(user["_id"]),
        "owner_user_id": user["user_id"],
        "verification_status": "pending_verification",
        "qualifications": [],
        "experience": [],
        "created_at": now,
        "updated_at": now,
    }
    await db.consultants.insert_one(doc)
    await append_audit_event(db, action="consultant.registered", actor=user, entity_type="consultant", entity_id=cid)
    return success(request, {"consultant": serialize_doc(doc)})


@consultants_router.get("")
async def search_consultants(request: Request, q: str | None = Query(default=None), category: str | None = Query(default=None), page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(get_current_user)):
    query: dict[str, Any] = {}
    if q:
        query["name"] = {"$regex": re.escape(q.strip()), "$options": "i"}
    if category:
        query["category"] = category
    rows, total = await paginate_collection(db.consultants, query, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@consultants_router.get("/{consultant_id}")
async def get_consultant(consultant_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {"consultant": serialize_doc(await _get_consultant(db, consultant_id))})


@consultants_router.patch("/{consultant_id}")
async def update_consultant(consultant_id: str, payload: ConsultantUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_consultant(db, consultant_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    changes = payload.model_dump(exclude_none=True)
    changes["updated_at"] = utc_now()
    updated = await db.consultants.find_one_and_update({"consultant_id": consultant_id}, {"$set": changes}, return_document=ReturnDocument.AFTER)
    return success(request, {"consultant": serialize_doc(updated)})


@consultants_router.post("/{consultant_id}/qualifications")
async def add_qualification(consultant_id: str, payload: ItemEntry, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_consultant(db, consultant_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    entry = {**payload.model_dump(), "id": new_id("QLF", 8), "created_at": utc_now()}
    await db.consultants.update_one({"consultant_id": consultant_id}, {"$push": {"qualifications": entry}})
    return success(request, {"qualification": serialize_value(entry)})


@consultants_router.post("/{consultant_id}/experience")
async def add_experience(consultant_id: str, payload: ItemEntry, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_consultant(db, consultant_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    entry = {**payload.model_dump(), "id": new_id("CEX", 8), "created_at": utc_now()}
    await db.consultants.update_one({"consultant_id": consultant_id}, {"$push": {"experience": entry}})
    return success(request, {"experience": serialize_value(entry)})


@consultants_router.post("/{consultant_id}/specialisations")
async def add_specialisation(consultant_id: str, payload: ItemEntry, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_consultant(db, consultant_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    await db.consultants.update_one({"consultant_id": consultant_id}, {"$addToSet": {"specialisations": payload.title}})
    return success(request, {"consultant_id": consultant_id, "specialisation": payload.title})


@consultants_router.post("/{consultant_id}/verification")
async def verify_consultant(consultant_id: str, request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    updated = await db.consultants.find_one_and_update({"consultant_id": consultant_id}, {"$set": {"verification_status": "verified", "verified_by": admin["user_id"], "verified_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    if updated is None:
        raise HTTPException(status_code=404, detail="Consultant not found")
    await append_audit_event(db, action="consultant.verified", actor=admin, entity_type="consultant", entity_id=consultant_id)
    return success(request, {"consultant": serialize_doc(updated)})


@consultants_router.get("/{consultant_id}/assignments")
async def consultant_assignments(consultant_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    rows = await db.consultant_assignments.find({"consultant_id": consultant_id}, {"_id": 0}).sort("created_at", -1).limit(100).to_list(length=100)
    return success(request, serialize_docs(rows))


@consultants_router.get("/{consultant_id}/performance")
async def consultant_performance(consultant_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    total = await db.consultant_assignments.count_documents({"consultant_id": consultant_id})
    completed = await db.consultant_assignments.count_documents({"consultant_id": consultant_id, "status": "approved"})
    return success(request, {"consultant_id": consultant_id, "assignments_total": total, "reports_approved": completed})


async def _get_assignment(db, assignment_id: str) -> dict[str, Any]:
    doc = await db.consultant_assignments.find_one({"assignment_id": assignment_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Assignment not found")
    return doc


@assignments_router.post("", status_code=status.HTTP_201_CREATED)
async def create_assignment(payload: AssignmentCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("buyer", "project_management_consultant", "administrator"))):
    now = utc_now()
    aid = new_id("CAS")
    doc = {**payload.model_dump(), "assignment_id": aid, "owner_id": str(user["_id"]), "status": "pending", "reports": [], "invoice": None, "payment_status": "unpaid", "created_at": now, "updated_at": now}
    await db.consultant_assignments.insert_one(doc)
    await append_audit_event(db, action="consultant_assignment.created", actor=user, entity_type="consultant_assignment", entity_id=aid)
    return success(request, {"assignment": serialize_doc(doc)})


@assignments_router.get("")
async def list_assignments(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(get_current_user)):
    query = {} if is_admin(user) or user.get("account_type") in CONSULTANT_ROLES else {"owner_id": str(user["_id"])}
    rows, total = await paginate_collection(db.consultant_assignments, query, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@assignments_router.get("/{assignment_id}")
async def get_assignment(assignment_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {"assignment": serialize_doc(await _get_assignment(db, assignment_id))})


@assignments_router.post("/{assignment_id}/accept")
async def accept_assignment(assignment_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles(*CONSULTANT_ROLES, "administrator"))):
    await _get_assignment(db, assignment_id)
    updated = await db.consultant_assignments.find_one_and_update({"assignment_id": assignment_id}, {"$set": {"status": "accepted", "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    return success(request, {"assignment": serialize_doc(updated)})


@assignments_router.post("/{assignment_id}/decline")
async def decline_assignment(assignment_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles(*CONSULTANT_ROLES, "administrator"))):
    await _get_assignment(db, assignment_id)
    updated = await db.consultant_assignments.find_one_and_update({"assignment_id": assignment_id}, {"$set": {"status": "declined", "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    return success(request, {"assignment": serialize_doc(updated)})


@assignments_router.post("/{assignment_id}/report")
async def submit_report(assignment_id: str, payload: ReportPayload, request: Request, db=Depends(get_db), user=Depends(require_roles(*CONSULTANT_ROLES, "administrator"))):
    await _get_assignment(db, assignment_id)
    report = {**payload.model_dump(), "report_id": new_id("CRP", 8), "submitted_by": user["user_id"], "submitted_at": utc_now()}
    updated = await db.consultant_assignments.find_one_and_update({"assignment_id": assignment_id}, {"$push": {"reports": report}, "$set": {"status": "report_submitted", "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    return success(request, {"assignment": serialize_doc(updated)})


@assignments_router.post("/{assignment_id}/approve")
async def approve_report(assignment_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_assignment(db, assignment_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    updated = await db.consultant_assignments.find_one_and_update({"assignment_id": assignment_id}, {"$set": {"status": "approved", "approved_by": user["user_id"], "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    return success(request, {"assignment": serialize_doc(updated)})


@assignments_router.post("/{assignment_id}/invoice")
async def submit_invoice(assignment_id: str, payload: InvoicePayload, request: Request, db=Depends(get_db), user=Depends(require_roles(*CONSULTANT_ROLES, "administrator"))):
    await _get_assignment(db, assignment_id)
    inv = {**payload.model_dump(), "invoice_id": new_id("INV", 8), "submitted_by": user["user_id"], "submitted_at": utc_now()}
    await db.consultant_invoices.insert_one({**inv, "assignment_id": assignment_id})
    updated = await db.consultant_assignments.find_one_and_update({"assignment_id": assignment_id}, {"$set": {"invoice": inv, "payment_status": "pending_authorization", "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    return success(request, {"assignment": serialize_doc(updated)})


@assignments_router.get("/{assignment_id}/payment")
async def assignment_payment_status(assignment_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_assignment(db, assignment_id)
    return success(request, {"assignment_id": assignment_id, "payment_status": doc.get("payment_status", "unpaid"), "invoice": serialize_value(doc.get("invoice"))})
