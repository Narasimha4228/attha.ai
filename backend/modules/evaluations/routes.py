"""Module 09: Vendor Evaluation & Selection (/api/v1/evaluations)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from pymongo import ReturnDocument

from backend.core.constants import ADMIN_ROLES
from backend.core.helpers import append_audit_event, check_owner_or_role, is_admin, new_id, paginate_collection, serialize_doc, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.middleware.permissions import require_roles
from backend.utils.responses import success

router = APIRouter()


class EvaluationCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    requirement_id: str = Field(min_length=2, max_length=100)
    vendor_id: str = Field(min_length=2, max_length=100)
    auction_id: str | None = Field(default=None, max_length=100)
    notes: str = Field(default="", max_length=2000)


class AssessmentPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    score: float = Field(ge=0, le=100)
    weight: float | None = Field(default=None, gt=0, le=100)
    remarks: str = Field(default="", max_length=2000)


class DecisionPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    comments: str = Field(default="", max_length=2000)


async def _get_eval(db, evaluation_id: str) -> dict[str, Any]:
    doc = await db.evaluations.find_one({"evaluation_id": evaluation_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    return doc


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_evaluation(payload: EvaluationCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("buyer", "engineering_consultant", "financial_consultant", "administrator"))):
    now = utc_now()
    eval_id = new_id("EVL")
    doc = {
        **payload.model_dump(),
        "evaluation_id": eval_id,
        "owner_id": str(user["_id"]),
        "status": "in_progress",
        "technical": None,
        "financial": None,
        "quality": None,
        "weighted_score": None,
        "created_at": now,
        "updated_at": now,
    }
    await db.evaluations.insert_one(doc)
    await append_audit_event(db, action="evaluation.created", actor=user, entity_type="evaluation", entity_id=eval_id)
    return success(request, {"evaluation": serialize_doc(doc)})


@router.get("")
async def list_evaluations(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    query = {} if is_admin(user) or user.get("account_type") == "auditor" else {"owner_id": str(user["_id"])}
    rows, total = await paginate_collection(db.evaluations, query, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.get("/{evaluation_id}")
async def get_evaluation(evaluation_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_eval(db, evaluation_id)
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "auditor"))
    return success(request, {"evaluation": serialize_doc(doc)})


async def _record_assessment(db, evaluation_id: str, kind: str, payload: AssessmentPayload, user: dict[str, Any]):
    doc = await _get_eval(db, evaluation_id)
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "engineering_consultant", "financial_consultant", "quality_inspector"))
    default_weights = {"technical": 40, "financial": 35, "quality": 25}
    entry = {"score": payload.score, "weight": payload.weight or default_weights[kind], "remarks": payload.remarks, "assessed_by": user["user_id"], "assessed_at": utc_now()}
    updated = await db.evaluations.find_one_and_update({"evaluation_id": evaluation_id}, {"$set": {kind: entry, "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    return serialize_doc(updated)


@router.post("/{evaluation_id}/technical")
async def technical_assessment(evaluation_id: str, payload: AssessmentPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {"evaluation": await _record_assessment(db, evaluation_id, "technical", payload, user)})


@router.post("/{evaluation_id}/financial")
async def financial_assessment(evaluation_id: str, payload: AssessmentPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {"evaluation": await _record_assessment(db, evaluation_id, "financial", payload, user)})


@router.post("/{evaluation_id}/quality")
async def quality_assessment(evaluation_id: str, payload: AssessmentPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {"evaluation": await _record_assessment(db, evaluation_id, "quality", payload, user)})


@router.post("/{evaluation_id}/score")
async def calculate_score(evaluation_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_eval(db, evaluation_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    parts = [doc.get(k) for k in ("technical", "financial", "quality") if doc.get(k)]
    if not parts:
        raise HTTPException(status_code=422, detail="Record at least one assessment before calculating weighted score")
    total_weight = sum(p["weight"] for p in parts)
    weighted = round(sum(p["score"] * p["weight"] for p in parts) / total_weight, 2)
    updated = await db.evaluations.find_one_and_update({"evaluation_id": evaluation_id}, {"$set": {"weighted_score": weighted, "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    return success(request, {"evaluation": serialize_doc(updated)})


@router.post("/{evaluation_id}/approve")
async def approve_evaluation(evaluation_id: str, payload: DecisionPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_eval(db, evaluation_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    updated = await db.evaluations.find_one_and_update({"evaluation_id": evaluation_id}, {"$set": {"status": "approved", "decision_comments": payload.comments, "decided_by": user["user_id"], "decided_at": utc_now(), "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    await append_audit_event(db, action="evaluation.approved", actor=user, entity_type="evaluation", entity_id=evaluation_id)
    return success(request, {"evaluation": serialize_doc(updated)})


@router.post("/{evaluation_id}/reject")
async def reject_evaluation(evaluation_id: str, payload: DecisionPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_eval(db, evaluation_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    updated = await db.evaluations.find_one_and_update({"evaluation_id": evaluation_id}, {"$set": {"status": "rejected", "decision_comments": payload.comments, "decided_by": user["user_id"], "decided_at": utc_now(), "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    await append_audit_event(db, action="evaluation.rejected", actor=user, entity_type="evaluation", entity_id=evaluation_id)
    return success(request, {"evaluation": serialize_doc(updated)})


@router.get("/{evaluation_id}/report")
async def evaluation_report(evaluation_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_eval(db, evaluation_id)
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "auditor"))
    return success(request, {"report": serialize_doc(doc), "generated_at": utc_now().isoformat().replace("+00:00", "Z")})
