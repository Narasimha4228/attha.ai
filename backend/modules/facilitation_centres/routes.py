"""Facilitation Centre APIs (/api/v1/facilitation-centres).

Invariant: Operators may assist MSMEs with onboarding and documentation but cannot
impersonate participants or sign/approve on their behalf.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from pymongo import ReturnDocument

from backend.core.constants import ADMIN_ROLES
from backend.core.helpers import append_audit_event, check_owner_or_role, new_id, paginate_collection, serialize_doc, serialize_value, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.middleware.permissions import require_roles
from backend.utils.responses import success

router = APIRouter()


class CentreCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    state: str = Field(min_length=2, max_length=100)
    district: str = Field(default="", max_length=100)
    address: str = Field(default="", max_length=300)
    contact_email: str = Field(default="", max_length=200)


class CentreUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=160)
    address: str | None = Field(default=None, max_length=300)
    contact_email: str | None = Field(default=None, max_length=200)


class OperatorCreate(BaseModel):
    user_id: str = Field(min_length=2, max_length=100)
    full_name: str = Field(min_length=2, max_length=120)
    designation: str = Field(default="Operator", max_length=80)


class AssistanceCaseCreate(BaseModel):
    participant_user_id: str = Field(min_length=2, max_length=100)
    case_type: str = Field(min_length=2, max_length=80)
    title: str = Field(min_length=2, max_length=160)
    notes: str = Field(default="", max_length=2000)


class CaseDocumentPayload(BaseModel):
    file_name: str = Field(min_length=1, max_length=200)
    document_type: str = Field(default="supporting_doc", max_length=80)


@router.post("", status_code=status.HTTP_201_CREATED)
async def register_centre(payload: CentreCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("facilitation_centre", "administrator"))):
    cid = new_id("FCT")
    doc = {**payload.model_dump(), "centre_id": cid, "owner_id": str(user["_id"]), "operators": [], "status": "active", "created_at": utc_now(), "updated_at": utc_now()}
    await db.facilitation_centres.insert_one(doc)
    await append_audit_event(db, action="facilitation_centre.created", actor=user, entity_type="facilitation_centre", entity_id=cid)
    return success(request, {"centre": serialize_doc(doc)})


@router.get("")
async def list_centres(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(get_current_user)):
    rows, total = await paginate_collection(db.facilitation_centres, {}, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.post("/assistance/{case_id}/documents", status_code=status.HTTP_201_CREATED)
async def upload_case_document(case_id: str, payload: CaseDocumentPayload, request: Request, db=Depends(get_db), user=Depends(require_roles("facilitation_centre", "administrator"))):
    doc = await db.assistance_cases.find_one({"case_id": case_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Assistance case not found")
    entry = {**payload.model_dump(), "document_id": new_id("CDOC", 8), "uploaded_by": user["user_id"], "at": utc_now()}
    await db.assistance_cases.update_one({"case_id": case_id}, {"$push": {"documents": entry}, "$set": {"updated_at": utc_now()}})
    return success(request, {"document": serialize_value(entry)})


@router.post("/assistance/{case_id}/submit")
async def submit_case(case_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles("facilitation_centre", "administrator"))):
    updated = await db.assistance_cases.find_one_and_update(
        {"case_id": case_id},
        {"$set": {"status": "submitted_for_approval", "requires_participant_approval": True, "submitted_by": user["user_id"], "updated_at": utc_now()}},
        return_document=ReturnDocument.AFTER,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Assistance case not found")
    await append_audit_event(db, action="facilitation.case.submitted", actor=user, entity_type="assistance_case", entity_id=case_id)
    return success(request, {"case": serialize_doc(updated), "note": "Final approval and signature remain with the authorized participant."})


@router.get("/{centre_id}")
async def get_centre(centre_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.facilitation_centres.find_one({"centre_id": centre_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Facilitation centre not found")
    return success(request, {"centre": serialize_doc(doc)})


@router.patch("/{centre_id}")
async def update_centre(centre_id: str, payload: CentreUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.facilitation_centres.find_one({"centre_id": centre_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Facilitation centre not found")
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    changes = {**payload.model_dump(exclude_none=True), "updated_at": utc_now()}
    updated = await db.facilitation_centres.find_one_and_update({"centre_id": centre_id}, {"$set": changes}, return_document=ReturnDocument.AFTER)
    return success(request, {"centre": serialize_doc(updated)})


@router.post("/{centre_id}/operators", status_code=status.HTTP_201_CREATED)
async def add_operator(centre_id: str, payload: OperatorCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.facilitation_centres.find_one({"centre_id": centre_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Facilitation centre not found")
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    entry = {**payload.model_dump(), "added_at": utc_now(), "can_sign_for_participants": False}
    await db.facilitation_centres.update_one({"centre_id": centre_id}, {"$push": {"operators": entry}})
    return success(request, {"operator": serialize_value(entry)})


@router.get("/{centre_id}/operators")
async def list_operators(centre_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.facilitation_centres.find_one({"centre_id": centre_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Facilitation centre not found")
    return success(request, serialize_value(doc.get("operators", [])))


@router.post("/{centre_id}/assistance", status_code=status.HTTP_201_CREATED)
async def create_case(centre_id: str, payload: AssistanceCaseCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("facilitation_centre", "administrator"))):
    case_id = new_id("CAS")
    doc = {**payload.model_dump(), "case_id": case_id, "centre_id": centre_id, "owner_id": str(user["_id"]), "status": "draft", "documents": [], "created_at": utc_now(), "updated_at": utc_now()}
    await db.assistance_cases.insert_one(doc)
    return success(request, {"case": serialize_doc(doc)})


@router.get("/{centre_id}/assistance")
async def list_cases(centre_id: str, request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(get_current_user)):
    rows, total = await paginate_collection(db.assistance_cases, {"centre_id": centre_id}, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.get("/{centre_id}/performance")
async def centre_performance(centre_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    total = await db.assistance_cases.count_documents({"centre_id": centre_id})
    submitted = await db.assistance_cases.count_documents({"centre_id": centre_id, "status": "submitted_for_approval"})
    return success(request, {"centre_id": centre_id, "cases_total": total, "cases_submitted": submitted})
