"""Modules 12 & 13: Milestones (/api/v1/milestones) & Approvals (/api/v1/milestone-approvals).

Critical invariant: technical completion, milestone approval, and financial payment
authorization are strictly separate records and workflows.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from pymongo import ReturnDocument

from backend.core.constants import ADMIN_ROLES, APPROVER_ROLES
from backend.core.helpers import append_audit_event, check_owner_or_role, is_admin, new_id, paginate_collection, serialize_doc, serialize_value, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.middleware.permissions import require_roles
from backend.utils.responses import success

milestones_router = APIRouter()
approvals_router = APIRouter()


class MilestoneCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    project_id: str = Field(min_length=2, max_length=100)
    title: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=4000)
    amount_paise: int = Field(default=0, ge=0)
    due_date: datetime | None = None
    required_approver_roles: list[str] = Field(default_factory=lambda: ["buyer"], max_length=10)


class MilestoneUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    amount_paise: int | None = Field(default=None, ge=0)
    due_date: datetime | None = None


class EvidencePayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    file_name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=1000)
    vault_object_id: str | None = Field(default=None, max_length=100)
    checksum_sha256: str | None = Field(default=None, max_length=64)


class CommentPayload(BaseModel):
    comments: str = Field(default="", max_length=2000)


class ApprovalRequestCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    milestone_id: str = Field(min_length=2, max_length=100)
    project_id: str = Field(min_length=2, max_length=100)
    required_approvers: list[str] = Field(min_length=1, max_length=20)
    notes: str = Field(default="", max_length=2000)


class DelegateApproverPayload(BaseModel):
    delegate_user_id: str = Field(min_length=2, max_length=100)
    reason: str = Field(default="", max_length=1000)


async def _get_milestone(db, milestone_id: str) -> dict[str, Any]:
    doc = await db.milestones.find_one({"milestone_id": milestone_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Milestone not found")
    return doc


@milestones_router.post("", status_code=status.HTTP_201_CREATED)
async def create_milestone(payload: MilestoneCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("buyer", "project_management_consultant", "administrator"))):
    project = await db.projects.find_one({"project_id": payload.project_id})
    if project is None:
        raise HTTPException(status_code=404, detail="Referenced project not found")
    check_owner_or_role(project, user, allowed_roles=(*ADMIN_ROLES, "project_management_consultant"))
    now = utc_now()
    milestone_id = new_id("MIL")
    doc = {
        **payload.model_dump(),
        "milestone_id": milestone_id,
        "owner_id": str(user["_id"]),
        "vendor_id": project.get("vendor_id"),
        "status": "draft",
        "evidence": [],
        "history": [{"event": "created", "actor_user_id": user["user_id"], "at": now}],
        "created_at": now,
        "updated_at": now,
    }
    await db.milestones.insert_one(doc)
    await append_audit_event(db, action="milestone.created", actor=user, entity_type="milestone", entity_id=milestone_id)
    return success(request, {"milestone": serialize_doc(doc)})


@milestones_router.get("")
async def list_milestones(request: Request, project_id: str | None = Query(default=None), page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(get_current_user)):
    query: dict[str, Any] = {}
    if project_id:
        query["project_id"] = project_id
    if not is_admin(user) and user.get("account_type") not in {"auditor", "finance_officer", "quality_inspector", "project_management_consultant"}:
        query["$or"] = [{"owner_id": str(user["_id"])}, {"vendor_id": user.get("company_id") or "__none__"}]
    rows, total = await paginate_collection(db.milestones, query, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@milestones_router.get("/{milestone_id}")
async def get_milestone(milestone_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_milestone(db, milestone_id)
    if not is_admin(user) and user.get("account_type") not in {"auditor", "finance_officer", "quality_inspector", "project_management_consultant"}:
        if doc.get("owner_id") != str(user["_id"]) and doc.get("vendor_id") != user.get("company_id"):
            raise HTTPException(status_code=403, detail="Not authorized to view this milestone")
    return success(request, {"milestone": serialize_doc(doc)})


@milestones_router.patch("/{milestone_id}")
async def update_milestone(milestone_id: str, payload: MilestoneUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_milestone(db, milestone_id)
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "project_management_consultant"))
    if doc.get("status") != "draft":
        raise HTTPException(status_code=409, detail="Only draft milestones can be updated")
    changes = payload.model_dump(exclude_none=True)
    changes["updated_at"] = utc_now()
    updated = await db.milestones.find_one_and_update({"milestone_id": milestone_id}, {"$set": changes}, return_document=ReturnDocument.AFTER)
    return success(request, {"milestone": serialize_doc(updated)})


@milestones_router.post("/{milestone_id}/submit")
async def submit_milestone(milestone_id: str, payload: CommentPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_milestone(db, milestone_id)
    now = utc_now()
    if not is_admin(user) and doc.get("vendor_id") != user.get("company_id") and doc.get("owner_id") != str(user["_id"]):
        raise HTTPException(status_code=403, detail="Not authorized to submit completion for this milestone")
    updated = await db.milestones.find_one_and_update(
        {"milestone_id": milestone_id},
        {"$set": {"status": "submitted", "submitted_at": now, "updated_at": now}, "$push": {"history": {"event": "submitted", "comments": payload.comments, "actor_user_id": user["user_id"], "at": now}}},
        return_document=ReturnDocument.AFTER,
    )
    await append_audit_event(db, action="milestone.submitted", actor=user, entity_type="milestone", entity_id=milestone_id)
    return success(request, {"milestone": serialize_doc(updated)})


@milestones_router.post("/{milestone_id}/evidence", status_code=status.HTTP_201_CREATED)
async def add_evidence(milestone_id: str, payload: EvidencePayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_milestone(db, milestone_id)
    if not is_admin(user) and doc.get("vendor_id") != user.get("company_id") and doc.get("owner_id") != str(user["_id"]):
        raise HTTPException(status_code=403, detail="Not authorized to add evidence to this milestone")
    now = utc_now()
    ev = {**payload.model_dump(), "evidence_id": new_id("EVD", 8), "uploaded_by": user["user_id"], "uploaded_at": now}
    await db.milestones.update_one({"milestone_id": milestone_id}, {"$push": {"evidence": ev, "history": {"event": "evidence_added", "evidence_id": ev["evidence_id"], "at": now}}, "$set": {"updated_at": now}})
    return success(request, {"evidence": serialize_value(ev)})


@milestones_router.get("/{milestone_id}/evidence")
async def get_evidence(milestone_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_milestone(db, milestone_id)
    return success(request, serialize_value(doc.get("evidence", [])))


@milestones_router.post("/{milestone_id}/revision-request")
async def revision_request(milestone_id: str, payload: CommentPayload, request: Request, db=Depends(get_db), user=Depends(require_roles(*APPROVER_ROLES))):
    await _get_milestone(db, milestone_id)
    now = utc_now()
    updated = await db.milestones.find_one_and_update(
        {"milestone_id": milestone_id},
        {"$set": {"status": "revision_requested", "updated_at": now}, "$push": {"history": {"event": "revision_requested", "comments": payload.comments, "actor_user_id": user["user_id"], "at": now}}},
        return_document=ReturnDocument.AFTER,
    )
    return success(request, {"milestone": serialize_doc(updated)})


@milestones_router.post("/{milestone_id}/complete")
async def complete_milestone(milestone_id: str, payload: CommentPayload, request: Request, db=Depends(get_db), user=Depends(require_roles("quality_inspector", "engineering_consultant", "project_management_consultant", "buyer", "administrator"))):
    await _get_milestone(db, milestone_id)
    now = utc_now()
    # Explicitly does NOT imply financial approval or payment authorization!
    updated = await db.milestones.find_one_and_update(
        {"milestone_id": milestone_id},
        {"$set": {"status": "technically_completed", "technically_completed_at": now, "updated_at": now}, "$push": {"history": {"event": "technically_completed", "comments": payload.comments, "actor_user_id": user["user_id"], "at": now}}},
        return_document=ReturnDocument.AFTER,
    )
    await append_audit_event(db, action="milestone.technically_completed", actor=user, entity_type="milestone", entity_id=milestone_id)
    return success(request, {"milestone": serialize_doc(updated), "note": "Technical completion does NOT authorize payment. Create and complete milestone approval requests independently."})


@milestones_router.get("/{milestone_id}/history")
async def milestone_history(milestone_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_milestone(db, milestone_id)
    return success(request, serialize_value(doc.get("history", [])))


async def _get_approval(db, approval_id: str) -> dict[str, Any]:
    doc = await db.milestone_approvals.find_one({"approval_id": approval_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Milestone approval request not found")
    return doc


@approvals_router.post("", status_code=status.HTTP_201_CREATED)
async def create_approval(payload: ApprovalRequestCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("buyer", "project_management_consultant", "administrator"))):
    milestone = await _get_milestone(db, payload.milestone_id)
    now = utc_now()
    approval_id = new_id("APR")
    doc = {
        **payload.model_dump(),
        "approval_id": approval_id,
        "owner_id": str(user["_id"]),
        "vendor_id": milestone.get("vendor_id"),
        "status": "pending",
        "decisions": [],
        "history": [{"event": "created", "actor_user_id": user["user_id"], "at": now}],
        "created_at": now,
        "updated_at": now,
    }
    await db.milestone_approvals.insert_one(doc)
    await append_audit_event(db, action="approval.created", actor=user, entity_type="milestone_approval", entity_id=approval_id)
    return success(request, {"approval": serialize_doc(doc)})


@approvals_router.get("")
async def list_approvals(request: Request, milestone_id: str | None = Query(default=None), page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(get_current_user)):
    query: dict[str, Any] = {}
    if milestone_id:
        query["milestone_id"] = milestone_id
    if not is_admin(user) and user.get("account_type") not in {"auditor", "finance_officer", "quality_inspector", "project_management_consultant", "engineering_consultant"}:
        query["$or"] = [{"owner_id": str(user["_id"])}, {"required_approvers": user["user_id"]}, {"required_approvers": user["account_type"]}]
    rows, total = await paginate_collection(db.milestone_approvals, query, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@approvals_router.get("/{approval_id}")
async def get_approval(approval_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_approval(db, approval_id)
    return success(request, {"approval": serialize_doc(doc)})


async def _decide_approval(db, approval_id: str, decision: str, comments: str, user: dict[str, Any]):
    doc = await _get_approval(db, approval_id)
    required = doc.get("required_approvers", [])
    if not is_admin(user) and user["user_id"] not in required and user["account_type"] not in required:
        raise HTTPException(status_code=403, detail="You are not a designated approver for this milestone")
    if any(d.get("approver_user_id") == user["user_id"] for d in doc.get("decisions", [])):
        raise HTTPException(status_code=409, detail="You have already recorded a decision on this approval request")
    now = utc_now()
    entry = {"approver_user_id": user["user_id"], "role": user["account_type"], "decision": decision, "comments": comments, "decided_at": now}
    decisions = [*doc.get("decisions", []), entry]
    if decision == "rejected":
        new_status = "rejected"
    elif decision == "revision_requested":
        new_status = "revision_requested"
    else:
        approved_actors = {d["approver_user_id"] for d in decisions if d["decision"] == "approved"} | {d["role"] for d in decisions if d["decision"] == "approved"}
        new_status = "approved" if all(req in approved_actors for req in required) else "partially_approved"
    updated = await db.milestone_approvals.find_one_and_update(
        {"approval_id": approval_id},
        {"$set": {"status": new_status, "updated_at": now}, "$push": {"decisions": entry, "history": {"event": decision, "actor_user_id": user["user_id"], "at": now}}},
        return_document=ReturnDocument.AFTER,
    )
    await db.approval_events.insert_one({"event_id": new_id("APV"), "approval_id": approval_id, "milestone_id": doc["milestone_id"], **entry})
    await append_audit_event(db, action=f"approval.{decision}", actor=user, entity_type="milestone_approval", entity_id=approval_id, details={"status": new_status})
    return serialize_doc(updated)


@approvals_router.post("/{approval_id}/approve")
async def approve(approval_id: str, payload: CommentPayload, request: Request, db=Depends(get_db), user=Depends(require_roles(*APPROVER_ROLES))):
    return success(request, {"approval": await _decide_approval(db, approval_id, "approved", payload.comments, user)})


@approvals_router.post("/{approval_id}/reject")
async def reject(approval_id: str, payload: CommentPayload, request: Request, db=Depends(get_db), user=Depends(require_roles(*APPROVER_ROLES))):
    return success(request, {"approval": await _decide_approval(db, approval_id, "rejected", payload.comments, user)})


@approvals_router.post("/{approval_id}/request-revision")
async def request_revision(approval_id: str, payload: CommentPayload, request: Request, db=Depends(get_db), user=Depends(require_roles(*APPROVER_ROLES))):
    return success(request, {"approval": await _decide_approval(db, approval_id, "revision_requested", payload.comments, user)})


@approvals_router.get("/{approval_id}/approvers")
async def get_approvers(approval_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_approval(db, approval_id)
    return success(request, {"required_approvers": doc.get("required_approvers", []), "decisions": serialize_value(doc.get("decisions", []))})


@approvals_router.get("/{approval_id}/history")
async def approval_history(approval_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_approval(db, approval_id)
    return success(request, serialize_value(doc.get("history", [])))


@approvals_router.post("/{approval_id}/delegate")
async def delegate_approver(approval_id: str, payload: DelegateApproverPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_approval(db, approval_id)
    if not is_admin(user) and user["user_id"] not in doc.get("required_approvers", []) and doc.get("owner_id") != str(user["_id"]):
        raise HTTPException(status_code=403, detail="Not authorized to delegate this approval")
    delegate = await db.users.find_one({"user_id": payload.delegate_user_id}, {"user_id": 1, "account_type": 1})
    if delegate is None:
        raise HTTPException(status_code=404, detail="Delegate user not found")
    if delegate.get("account_type") == "facilitation_centre":
        raise HTTPException(status_code=403, detail="Facilitation centres cannot approve or sign on behalf of participants")
    now = utc_now()
    await db.milestone_approvals.update_one(
        {"approval_id": approval_id},
        {"$addToSet": {"required_approvers": payload.delegate_user_id}, "$push": {"history": {"event": "delegated", "to": payload.delegate_user_id, "reason": payload.reason, "at": now}}, "$set": {"updated_at": now}},
    )
    return success(request, {"approval_id": approval_id, "delegated_to": payload.delegate_user_id})
