"""Module 11: Project Management (/api/v1/projects)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from pymongo import ReturnDocument

from backend.core.constants import ADMIN_ROLES
from backend.core.helpers import append_audit_event, check_owner_or_role, is_admin, new_id, paginate_collection, serialize_doc, serialize_docs, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.middleware.permissions import require_roles
from backend.utils.responses import success

router = APIRouter()


class ProjectCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=4000)
    requirement_id: str | None = Field(default=None, max_length=100)
    contract_id: str | None = Field(default=None, max_length=100)
    vendor_id: str | None = Field(default=None, max_length=100)
    buyer_name: str | None = Field(default=None, max_length=160)
    contract_value_paise: int | None = Field(default=None, ge=0)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    progress: int = Field(default=0, ge=0, le=100)
    status: str = Field(default="planned", max_length=40)
    start_date: datetime | None = None
    target_date: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict, max_length=50)


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=4000)
    vendor_id: str | None = Field(default=None, max_length=100)
    status: str | None = Field(default=None, max_length=40)
    progress: int | None = Field(default=None, ge=0, le=100)
    target_date: datetime | None = None
    metadata: dict[str, Any] | None = None


class TaskCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=2000)
    assignee_user_id: str | None = Field(default=None, max_length=100)
    due_date: datetime | None = None
    priority: str = Field(default="normal", max_length=20)
    status: str = Field(default="todo", max_length=30)


class TaskUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str | None = Field(default=None, max_length=160)
    status: str | None = Field(default=None, max_length=30)
    priority: str | None = Field(default=None, max_length=20)
    progress: int | None = Field(default=None, ge=0, le=100)


class DeliveryCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    batch_number: str = Field(min_length=1, max_length=80)
    quantity: int = Field(gt=0)
    unit: str = Field(default="units", max_length=30)
    carrier: str = Field(default="", max_length=120)
    tracking_ref: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=1000)


async def _get_project(db, project_id: str) -> dict[str, Any]:
    doc = await db.projects.find_one({"project_id": project_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return doc


def _assert_project_access(doc: dict[str, Any], user: dict[str, Any], write: bool = False) -> None:
    if is_admin(user):
        return
    if not write and user.get("account_type") in {"auditor", "quality_inspector", "project_management_consultant", "engineering_consultant", "consultant"}:
        return
    if doc.get("owner_id") == str(user["_id"]):
        return
    if doc.get("vendor_id") and doc.get("vendor_id") in {user.get("company_id"), user["user_id"]}:
        return
    raise HTTPException(status_code=403, detail="You do not have access to this project")


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_project(payload: ProjectCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("buyer", "project_management_consultant", "administrator"))):
    now = utc_now()
    project_id = new_id("PRJ")
    doc = {
        **payload.model_dump(),
        "project_id": project_id,
        "owner_id": str(user["_id"]),
        "owner_user_id": user["user_id"],
        "buyer_name": payload.buyer_name or user["full_name"],
        "created_at": now,
        "updated_at": now,
    }
    await db.projects.insert_one(doc)
    await append_audit_event(db, action="project.created", actor=user, entity_type="project", entity_id=project_id)
    return success(request, {"project": serialize_doc(doc)})


@router.get("")
async def list_projects(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(get_current_user)):
    query: dict[str, Any] = {} if (is_admin(user) or user.get("account_type") == "auditor") else {
        "$or": [{"owner_id": str(user["_id"])}, {"vendor_id": user.get("company_id") or "__none__"}, {"vendor_id": user["user_id"]}]
    }
    rows, total = await paginate_collection(db.projects, query, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.get("/{project_id}")
async def get_project(project_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_project(db, project_id)
    _assert_project_access(doc, user)
    return success(request, {"project": serialize_doc(doc)})


@router.patch("/{project_id}")
async def update_project(project_id: str, payload: ProjectUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_project(db, project_id)
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "project_management_consultant"))
    changes = payload.model_dump(exclude_none=True)
    changes["updated_at"] = utc_now()
    updated = await db.projects.find_one_and_update({"project_id": project_id}, {"$set": changes}, return_document=ReturnDocument.AFTER)
    await append_audit_event(db, action="project.updated", actor=user, entity_type="project", entity_id=project_id, details={"fields": list(changes.keys())})
    return success(request, {"project": serialize_doc(updated)})


@router.get("/{project_id}/dashboard")
async def project_dashboard(project_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_project(db, project_id)
    _assert_project_access(doc, user)
    tasks = await db.tasks.count_documents({"project_id": project_id})
    tasks_done = await db.tasks.count_documents({"project_id": project_id, "status": "done"})
    milestones = await db.milestones.count_documents({"project_id": project_id})
    deliveries = await db.deliveries.count_documents({"project_id": project_id})
    inspections = await db.inspections.count_documents({"project_id": project_id})
    return success(request, {
        "project": serialize_doc(doc),
        "metrics": {"tasks_total": tasks, "tasks_done": tasks_done, "milestones_total": milestones, "deliveries_total": deliveries, "inspections_total": inspections},
    })


@router.post("/{project_id}/tasks", status_code=status.HTTP_201_CREATED)
async def create_task(project_id: str, payload: TaskCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_project(db, project_id)
    _assert_project_access(doc, user, write=True)
    now = utc_now()
    task_id = new_id("TSK")
    task = {**payload.model_dump(), "task_id": task_id, "project_id": project_id, "owner_id": str(user["_id"]), "progress": 0, "created_at": now, "updated_at": now}
    await db.tasks.insert_one(task)
    return success(request, {"task": serialize_doc(task)})


@router.get("/{project_id}/tasks")
async def list_tasks(project_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_project(db, project_id)
    _assert_project_access(doc, user)
    rows = await db.tasks.find({"project_id": project_id}, {"_id": 0}).sort("created_at", -1).limit(200).to_list(length=200)
    return success(request, serialize_docs(rows))


@router.patch("/{project_id}/tasks/{task_id}")
async def update_task(project_id: str, task_id: str, payload: TaskUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_project(db, project_id)
    _assert_project_access(doc, user, write=True)
    changes = payload.model_dump(exclude_none=True)
    changes["updated_at"] = utc_now()
    updated = await db.tasks.find_one_and_update({"project_id": project_id, "task_id": task_id}, {"$set": changes}, return_document=ReturnDocument.AFTER)
    if updated is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return success(request, {"task": serialize_doc(updated)})


@router.get("/{project_id}/timeline")
async def project_timeline(project_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_project(db, project_id)
    _assert_project_access(doc, user)
    tasks = await db.tasks.find({"project_id": project_id}, {"_id": 0, "task_id": 1, "title": 1, "status": 1, "due_date": 1}).to_list(length=200)
    milestones = await db.milestones.find({"project_id": project_id}, {"_id": 0, "milestone_id": 1, "title": 1, "status": 1, "due_date": 1}).to_list(length=200)
    events = [
        *[{"type": "task", "id": t["task_id"], "title": t["title"], "status": t["status"], "date": t.get("due_date")} for t in tasks],
        *[{"type": "milestone", "id": m["milestone_id"], "title": m["title"], "status": m["status"], "date": m.get("due_date")} for m in milestones],
    ]
    return success(request, serialize_docs(events))


@router.post("/{project_id}/deliveries", status_code=status.HTTP_201_CREATED)
async def create_delivery(project_id: str, payload: DeliveryCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_project(db, project_id)
    _assert_project_access(doc, user, write=True)
    now = utc_now()
    delivery = {**payload.model_dump(), "delivery_id": new_id("DLV"), "project_id": project_id, "recorded_by": user["user_id"], "status": "dispatched", "created_at": now}
    await db.deliveries.insert_one(delivery)
    await append_audit_event(db, action="project.delivery.registered", actor=user, entity_type="project", entity_id=project_id, details={"delivery_id": delivery["delivery_id"]})
    return success(request, {"delivery": serialize_doc(delivery)})


@router.get("/{project_id}/deliveries")
async def list_deliveries(project_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_project(db, project_id)
    _assert_project_access(doc, user)
    rows = await db.deliveries.find({"project_id": project_id}, {"_id": 0}).sort("created_at", -1).limit(200).to_list(length=200)
    return success(request, serialize_docs(rows))
