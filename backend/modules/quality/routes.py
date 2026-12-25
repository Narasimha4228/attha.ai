"""Module 14: Quality & Inspection (/api/v1/quality)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from pymongo import ReturnDocument

from backend.core.constants import INSPECTOR_ROLES
from backend.core.helpers import append_audit_event, new_id, paginate_collection, serialize_doc, serialize_value, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.middleware.permissions import require_roles
from backend.utils.responses import success

router = APIRouter()


class InspectionPlanCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=2, max_length=160)
    project_id: str = Field(min_length=2, max_length=100)
    standards: list[str] = Field(default_factory=list, max_length=20)
    checklist_items: list[str] = Field(default_factory=list, max_length=100)


class InspectionCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    project_id: str = Field(min_length=2, max_length=100)
    vendor_id: str | None = Field(default=None, max_length=100)
    plan_id: str | None = Field(default=None, max_length=100)
    title: str = Field(min_length=2, max_length=160)
    scheduled_date: datetime | None = None


class AssignInspectorPayload(BaseModel):
    inspector_user_id: str = Field(min_length=2, max_length=100)


class ChecklistPayload(BaseModel):
    items: list[dict[str, Any]] = Field(min_length=1, max_length=200)


class MeasurementsPayload(BaseModel):
    measurements: list[dict[str, Any]] = Field(min_length=1, max_length=200)


class EvidencePayload(BaseModel):
    file_name: str = Field(min_length=1, max_length=200)
    notes: str = Field(default="", max_length=1000)
    vault_object_id: str | None = None


class InspectionResultPayload(BaseModel):
    result: Literal["passed", "failed", "conditional"]
    summary: str = Field(default="", max_length=2000)


class NonConformanceCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    inspection_id: str | None = None
    project_id: str = Field(min_length=2, max_length=100)
    title: str = Field(min_length=2, max_length=160)
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    description: str = Field(default="", max_length=2000)


class NonConformanceUpdate(BaseModel):
    corrective_action: str | None = Field(default=None, max_length=2000)
    severity: Literal["low", "medium", "high", "critical"] | None = None
    status: str | None = Field(default=None, max_length=40)


async def _get_inspection(db, inspection_id: str) -> dict[str, Any]:
    doc = await db.inspections.find_one({"inspection_id": inspection_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Inspection not found")
    return doc


@router.post("/inspection-plans", status_code=status.HTTP_201_CREATED)
async def create_plan(payload: InspectionPlanCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("buyer", *INSPECTOR_ROLES))):
    now = utc_now()
    doc = {**payload.model_dump(), "plan_id": new_id("IPL"), "owner_id": str(user["_id"]), "created_at": now, "updated_at": now}
    await db.inspection_plans.insert_one(doc)
    return success(request, {"plan": serialize_doc(doc)})


@router.get("/inspection-plans")
async def list_plans(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(get_current_user)):
    rows, total = await paginate_collection(db.inspection_plans, {}, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.post("/inspections", status_code=status.HTTP_201_CREATED)
async def schedule_inspection(payload: InspectionCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("buyer", *INSPECTOR_ROLES))):
    now = utc_now()
    insp_id = new_id("INS")
    doc = {
        **payload.model_dump(),
        "inspection_id": insp_id,
        "owner_id": str(user["_id"]),
        "inspector_user_id": None,
        "status": "scheduled",
        "checklist": [],
        "measurements": [],
        "evidence": [],
        "result": None,
        "certificate_id": None,
        "created_at": now,
        "updated_at": now,
    }
    await db.inspections.insert_one(doc)
    await append_audit_event(db, action="inspection.scheduled", actor=user, entity_type="inspection", entity_id=insp_id)
    return success(request, {"inspection": serialize_doc(doc)})


@router.get("/inspections")
async def list_inspections(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(get_current_user)):
    rows, total = await paginate_collection(db.inspections, {}, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.get("/inspections/{inspection_id}")
async def get_inspection(inspection_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {"inspection": serialize_doc(await _get_inspection(db, inspection_id))})


@router.post("/inspections/{inspection_id}/assign")
async def assign_inspector(inspection_id: str, payload: AssignInspectorPayload, request: Request, db=Depends(get_db), user=Depends(require_roles("buyer", "administrator"))):
    await _get_inspection(db, inspection_id)
    updated = await db.inspections.find_one_and_update({"inspection_id": inspection_id}, {"$set": {"inspector_user_id": payload.inspector_user_id, "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    return success(request, {"inspection": serialize_doc(updated)})


@router.post("/inspections/{inspection_id}/start")
async def start_inspection(inspection_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles(*INSPECTOR_ROLES))):
    await _get_inspection(db, inspection_id)
    updated = await db.inspections.find_one_and_update({"inspection_id": inspection_id}, {"$set": {"status": "in_progress", "started_at": utc_now(), "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    return success(request, {"inspection": serialize_doc(updated)})


@router.post("/inspections/{inspection_id}/checklist")
async def submit_checklist(inspection_id: str, payload: ChecklistPayload, request: Request, db=Depends(get_db), user=Depends(require_roles(*INSPECTOR_ROLES))):
    await _get_inspection(db, inspection_id)
    updated = await db.inspections.find_one_and_update({"inspection_id": inspection_id}, {"$set": {"checklist": payload.items, "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    return success(request, {"inspection": serialize_doc(updated)})


@router.post("/inspections/{inspection_id}/measurements")
async def record_measurements(inspection_id: str, payload: MeasurementsPayload, request: Request, db=Depends(get_db), user=Depends(require_roles(*INSPECTOR_ROLES))):
    await _get_inspection(db, inspection_id)
    updated = await db.inspections.find_one_and_update({"inspection_id": inspection_id}, {"$push": {"measurements": {"$each": payload.measurements}}, "$set": {"updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    return success(request, {"inspection": serialize_doc(updated)})


@router.post("/inspections/{inspection_id}/evidence")
async def upload_evidence(inspection_id: str, payload: EvidencePayload, request: Request, db=Depends(get_db), user=Depends(require_roles(*INSPECTOR_ROLES))):
    await _get_inspection(db, inspection_id)
    entry = {**payload.model_dump(), "evidence_id": new_id("IEV", 8), "uploaded_by": user["user_id"], "uploaded_at": utc_now()}
    await db.inspections.update_one({"inspection_id": inspection_id}, {"$push": {"evidence": entry}, "$set": {"updated_at": utc_now()}})
    return success(request, {"evidence": serialize_value(entry)})


@router.post("/inspections/{inspection_id}/result")
async def record_result(inspection_id: str, payload: InspectionResultPayload, request: Request, db=Depends(get_db), user=Depends(require_roles(*INSPECTOR_ROLES))):
    await _get_inspection(db, inspection_id)
    now = utc_now()
    updated = await db.inspections.find_one_and_update({"inspection_id": inspection_id}, {"$set": {"status": "completed", "result": payload.result, "summary": payload.summary, "completed_at": now, "updated_at": now}}, return_document=ReturnDocument.AFTER)
    await append_audit_event(db, action="inspection.result.recorded", actor=user, entity_type="inspection", entity_id=inspection_id, details={"result": payload.result})
    return success(request, {"inspection": serialize_doc(updated)})


@router.post("/inspections/{inspection_id}/certificate")
async def generate_certificate(inspection_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles(*INSPECTOR_ROLES))):
    doc = await _get_inspection(db, inspection_id)
    if doc.get("result") != "passed":
        raise HTTPException(status_code=409, detail="Inspection certificate can only be issued for passed inspections")
    cert_id = new_id("QCR")
    now = utc_now()
    await db.inspections.update_one({"inspection_id": inspection_id}, {"$set": {"certificate_id": cert_id, "certified_at": now, "updated_at": now}})
    return success(request, {"certificate_id": cert_id, "inspection_id": inspection_id, "issued_by": user["user_id"], "issued_at": serialize_value(now)})


@router.get("/inspections/{inspection_id}/report")
async def inspection_report(inspection_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {"report": serialize_doc(await _get_inspection(db, inspection_id))})


@router.post("/non-conformances", status_code=status.HTTP_201_CREATED)
async def create_nc(payload: NonConformanceCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("buyer", *INSPECTOR_ROLES))):
    now = utc_now()
    nc_id = new_id("NCR")
    doc = {**payload.model_dump(), "nc_id": nc_id, "owner_id": str(user["_id"]), "status": "open", "corrective_action": "", "created_at": now, "updated_at": now}
    await db.non_conformances.insert_one(doc)
    await append_audit_event(db, action="nc.created", actor=user, entity_type="non_conformance", entity_id=nc_id)
    return success(request, {"non_conformance": serialize_doc(doc)})


@router.patch("/non-conformances/{nc_id}")
async def update_nc(nc_id: str, payload: NonConformanceUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    changes = payload.model_dump(exclude_none=True)
    changes["updated_at"] = utc_now()
    updated = await db.non_conformances.find_one_and_update({"nc_id": nc_id}, {"$set": changes}, return_document=ReturnDocument.AFTER)
    if updated is None:
        raise HTTPException(status_code=404, detail="Non-conformance not found")
    return success(request, {"non_conformance": serialize_doc(updated)})


@router.post("/non-conformances/{nc_id}/close")
async def close_nc(nc_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles(*INSPECTOR_ROLES))):
    updated = await db.non_conformances.find_one_and_update({"nc_id": nc_id}, {"$set": {"status": "closed", "closed_by": user["user_id"], "closed_at": utc_now(), "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    if updated is None:
        raise HTTPException(status_code=404, detail="Non-conformance not found")
    return success(request, {"non_conformance": serialize_doc(updated)})
