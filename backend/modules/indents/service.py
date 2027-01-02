"""Business logic, state machine, validation, approval workflow, and RFQ integration for Principal Indents."""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, UploadFile
from pymongo import ReturnDocument

from backend.core.constants import ADMIN_ROLES
from backend.core.helpers import (
    append_audit_event,
    emit_notification,
    has_any_role,
    is_admin,
    new_id,
    serialize_doc,
    serialize_docs,
    serialize_value,
    sha256_json,
    utc_now,
)
from backend.modules.indents.schemas import (
    ApprovalDecisionPayload,
    AssignApproversPayload,
    DocumentCategory,
    DocumentMetadataCreate,
    DocumentUploadUrlRequest,
    GenerateRfqPayload,
    IndentCreate,
    IndentItemCreate,
    IndentItemUpdate,
    IndentReasonPayload,
    IndentSubmitPayload,
    IndentUpdate,
)
from backend.modules.matching.routes import DEFAULT_WEIGHTS, _gather_candidates, _score_vendor

logger = logging.getLogger("attha.api.indents")

PRINCIPAL_CREATOR_ROLES = ("buyer", "administrator", "facilitation_centre")
APPROVAL_ELIGIBLE_ROLES = (
    "buyer",
    "engineering_consultant",
    "quality_inspector",
    "project_management_consultant",
    "financial_consultant",
    "consultant",
    "finance_officer",
    "finance_partner",
    "administrator",
)

APPROVAL_STAGE_ORDER = ["TECHNICAL_REVIEW", "FINANCIAL_REVIEW", "FINAL_APPROVAL"]
STAGE_DEFAULT_ROLES = {
    "TECHNICAL_REVIEW": ("engineering_consultant", "quality_inspector", "project_management_consultant", "consultant", "administrator"),
    "FINANCIAL_REVIEW": ("finance_officer", "financial_consultant", "finance_partner", "administrator"),
    "FINAL_APPROVAL": ("buyer", "administrator"),
}

EDITABLE_STATUSES = frozenset({"DRAFT", "RETURNED"})
DELETABLE_STATUSES = frozenset({"DRAFT"})
CANCELLABLE_STATUSES = frozenset({"DRAFT", "SUBMITTED", "TECHNICAL_REVIEW", "FINANCIAL_REVIEW", "FINAL_APPROVAL", "RETURNED", "ON_HOLD"})
HOLDABLE_STATUSES = frozenset({"SUBMITTED", "TECHNICAL_REVIEW", "FINANCIAL_REVIEW", "FINAL_APPROVAL"})

MAX_DOC_BYTES = 15 * 1024 * 1024  # 15 MB per supporting document
ALLOWED_DOC_SUFFIXES = {".pdf", ".dwg", ".dxf", ".xlsx", ".xls", ".csv", ".doc", ".docx", ".png", ".jpg", ".jpeg"}
UPLOAD_ROOT = Path("uploads/indents")


def derive_principal_context(user: dict[str, Any]) -> tuple[str, str]:
    """Derive trusted Principal ID and org name solely from the authenticated user."""
    principal_id = str(user.get("company_id") or user["_id"])
    org_name = str(user.get("company_name") or user.get("full_name") or "Principal Organisation")
    return principal_id, org_name


async def resolve_principal_org_name(db, user: dict[str, Any]) -> tuple[str, str]:
    principal_id, fallback_name = derive_principal_context(user)
    if user.get("company_id"):
        comp = await db.companies.find_one({"company_id": user["company_id"]}, {"company_name": 1})
        if comp and comp.get("company_name"):
            return principal_id, str(comp["company_name"])
    return principal_id, fallback_name


async def next_indent_number(db) -> str:
    """Atomically generate unique sequential indent numbers (IND-YYYY-0001)."""
    year = utc_now().year
    counter_key = f"indent_seq_{year}"
    counter = await db.counters.find_one_and_update(
        {"_id": counter_key},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    seq = int(counter.get("seq", 1))
    return f"IND-{year}-{seq:04d}"


async def _log_indent_audit(
    db,
    *,
    indent_id: str,
    principal_id: str,
    action: str,
    actor: dict[str, Any] | None,
    details: dict[str, Any] | None = None,
    previous_status: str | None = None,
    new_status: str | None = None,
) -> dict[str, Any]:
    now = utc_now()
    log_id = new_id("ILG")
    doc = {
        "log_id": log_id,
        "indent_id": indent_id,
        "principal_id": principal_id,
        "action": action,
        "actor_id": str(actor["_id"]) if actor else "system",
        "actor_user_id": actor.get("user_id") if actor else "system",
        "actor_name": actor.get("full_name") if actor else "System",
        "actor_role": actor.get("account_type") if actor else "system",
        "previous_status": previous_status,
        "new_status": new_status,
        "details": serialize_value(details or {}),
        "created_at": now,
    }
    await db.indent_audit_logs.insert_one(doc)
    await append_audit_event(
        db,
        action=f"indent.{action}",
        actor=actor,
        entity_type="indent",
        entity_id=indent_id,
        details={"previous_status": previous_status, "new_status": new_status, **(details or {})},
    )
    return serialize_doc(doc) or doc


async def get_indent_or_404(db, indent_id: str) -> dict[str, Any]:
    doc = await db.indents.find_one({"$or": [{"indent_id": indent_id}, {"indent_number": indent_id}]})
    if doc is None:
        raise HTTPException(status_code=404, detail="Indent not found")
    return doc


def can_view_indent(doc: dict[str, Any], user: dict[str, Any], is_assigned_approver: bool = False) -> bool:
    if is_admin(user) or user.get("account_type") == "auditor":
        return True
    principal_id, _ = derive_principal_context(user)
    if doc.get("principal_id") == principal_id or doc.get("owner_id") == str(user["_id"]):
        return True
    if is_assigned_approver:
        return True
    # Allow internal finance/review roles to view submitted indents within oversight scope
    if has_any_role(user, ("finance_officer", "security_officer")) and doc.get("status") != "DRAFT":
        return True
    return False


async def assert_indent_access(db, doc: dict[str, Any], user: dict[str, Any], *, require_owner: bool = False) -> None:
    if is_admin(user):
        return
    principal_id, _ = derive_principal_context(user)
    is_owner = doc.get("principal_id") == principal_id or doc.get("owner_id") == str(user["_id"])
    if require_owner:
        if not is_owner:
            raise HTTPException(status_code=403, detail="Only the owning Principal organisation can modify this indent")
        return
    assigned = await db.indent_approvals.find_one(
        {
            "indent_id": doc["indent_id"],
            "$or": [
                {"approver_user_id": user.get("user_id")},
                {"approver_id": str(user["_id"])},
            ],
        },
        {"_id": 1},
    )
    if not can_view_indent(doc, user, is_assigned_approver=assigned is not None):
        raise HTTPException(status_code=403, detail="You do not have access to this indent")


async def recalc_boq_totals(db, indent_id: str) -> dict[str, Any]:
    items = await db.indent_items.find({"indent_id": indent_id}, {"estimated_total_price_paise": 1, "quantity": 1}).to_list(length=500)
    boq_total_paise = sum(int(item.get("estimated_total_price_paise", 0)) for item in items)
    total_qty = round(sum(float(item.get("quantity", 0)) for item in items), 3)
    indent = await db.indents.find_one({"indent_id": indent_id}, {"estimated_budget_paise": 1})
    effective_budget = boq_total_paise if items else int((indent or {}).get("estimated_budget_paise", 0))
    now = utc_now()
    updated = await db.indents.find_one_and_update(
        {"indent_id": indent_id},
        {
            "$set": {
                "boq_item_count": len(items),
                "boq_total_paise": boq_total_paise,
                "total_quantity": total_qty,
                "estimated_budget_paise": effective_budget,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    return {"boq_item_count": len(items), "boq_total_paise": boq_total_paise, "total_quantity": total_qty, "estimated_budget_paise": effective_budget, "indent": updated}


def _compute_validation_errors(doc: dict[str, Any], items: list[dict[str, Any]], docs: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    if not doc.get("title") or len(str(doc.get("title", "")).strip()) < 3:
        errors.append("Indent title is required (minimum 3 characters).")
    if not doc.get("department"):
        errors.append("Department is required.")
    if not doc.get("category"):
        errors.append("Indent category is required.")
    if not doc.get("description") or len(str(doc.get("description", "")).strip()) < 10:
        errors.append("Requirement description must be at least 10 characters.")

    tech = doc.get("technical_requirements") or {}
    if not tech.get("item_name") and not items:
        errors.append("Provide either Technical Item Name or at least one BOQ item.")
    if not tech.get("technical_specifications") and not any(it.get("technical_specifications") for it in items):
        warnings.append("Adding detailed technical specifications helps AI matching and supplier quoting.")

    if not items:
        errors.append("At least one BOQ item is required before submitting for approval.")
    else:
        for it in items:
            if float(it.get("quantity", 0)) <= 0:
                errors.append(f"BOQ item {it.get('item_code')} must have a positive quantity.")
            if int(it.get("estimated_unit_price_paise", 0)) < 0:
                errors.append(f"BOQ item {it.get('item_code')} cannot have a negative unit price.")

    budget = int(doc.get("estimated_budget_paise", 0))
    if budget <= 0:
        errors.append("Estimated budget must be greater than zero.")

    if not doc.get("required_delivery_date"):
        errors.append("Required delivery date is mandatory.")
    if not doc.get("delivery_location"):
        errors.append("Delivery location is required.")

    if not docs:
        warnings.append("No technical documents uploaded yet. Supporting drawings/BOQ PDFs are recommended.")

    if not doc.get("declaration_accepted"):
        errors.append("Principal declaration checkbox must be accepted before submission.")

    return errors, warnings


async def _validate_project_ref(db, project_id: str | None) -> str | None:
    if not project_id:
        return None
    proj = await db.projects.find_one({"project_id": project_id}, {"title": 1})
    if proj is None:
        raise HTTPException(status_code=404, detail=f"Referenced project '{project_id}' was not found")
    return proj.get("title")


def _safe_doc_public(doc: dict[str, Any]) -> dict[str, Any]:
    safe = serialize_doc(doc) or {}
    safe.pop("stored_path", None)
    safe.pop("upload_token", None)
    return safe


# ─── CRUD Operations ──────────────────────────────────────────────────────────

async def create_indent(db, payload: IndentCreate, user: dict[str, Any]) -> dict[str, Any]:
    if not has_any_role(user, PRINCIPAL_CREATOR_ROLES):
        raise HTTPException(status_code=403, detail="Only authorised Principal (buyer) accounts can raise indents")

    project_title = await _validate_project_ref(db, payload.project_id)
    principal_id, principal_org_name = await resolve_principal_org_name(db, user)
    indent_id = new_id("IND")
    indent_number = await next_indent_number(db)
    now = utc_now()

    data = payload.model_dump(exclude={"initial_items"})
    data["currency"] = data["currency"].upper()
    doc = {
        **data,
        "indent_id": indent_id,
        "indent_number": indent_number,
        "principal_id": principal_id,
        "principal_org_name": principal_org_name,
        "owner_id": str(user["_id"]),
        "created_by_user_id": user["user_id"],
        "created_by_name": user["full_name"],
        "project_title": project_title,
        "status": "DRAFT",
        "revision": 1,
        "boq_item_count": 0,
        "boq_total_paise": 0,
        "total_quantity": 0,
        "document_count": 0,
        "rfq_count": 0,
        "validation_errors": [],
        "validation_warnings": [],
        "last_validated_at": None,
        "submitted_at": None,
        "approved_at": None,
        "cancelled_at": None,
        "linked_requirement_id": None,
        "created_at": now,
        "updated_at": now,
    }
    await db.indents.insert_one(doc)

    # Optionally insert initial BOQ items in one step
    if payload.initial_items:
        for item in payload.initial_items:
            total_paise = int(round(item.quantity * item.estimated_unit_price_paise))
            item_doc = {
                **item.model_dump(),
                "item_id": new_id("BOQ"),
                "indent_id": indent_id,
                "principal_id": principal_id,
                "estimated_total_price_paise": total_paise,
                "created_by_user_id": user["user_id"],
                "created_at": now,
                "updated_at": now,
            }
            await db.indent_items.insert_one(item_doc)
        totals = await recalc_boq_totals(db, indent_id)
        doc = totals["indent"] or doc

    await _log_indent_audit(
        db,
        indent_id=indent_id,
        principal_id=principal_id,
        action="created",
        actor=user,
        new_status="DRAFT",
        details={"indent_number": indent_number, "category": doc["category"], "boq_items": doc.get("boq_item_count", 0)},
    )
    return serialize_doc(doc) or doc


async def list_indents(
    db,
    user: dict[str, Any],
    *,
    page: int = 1,
    limit: int = 20,
    status_filter: str | None = None,
    priority: str | None = None,
    category: str | None = None,
    search: str | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
) -> tuple[list[dict[str, Any]], int]:
    query: dict[str, Any] = {}
    if status_filter:
        statuses = [s.strip().upper() for s in status_filter.split(",") if s.strip()]
        query["status"] = {"$in": statuses} if len(statuses) > 1 else statuses[0]
    if priority:
        query["priority"] = priority.lower()
    if category:
        query["category"] = category.lower()
    if search:
        rx = {"$regex": search.strip(), "$options": "i"}
        query["$or"] = [
            {"indent_number": rx},
            {"title": rx},
            {"department": rx},
            {"project_cost_centre": rx},
            {"project_title": rx},
            {"description": rx},
        ]

    # Principal-level data isolation
    if not is_admin(user) and user.get("account_type") != "auditor":
        principal_id, _ = derive_principal_context(user)
        assigned_ids = await db.indent_approvals.distinct(
            "indent_id",
            {"$or": [{"approver_user_id": user.get("user_id")}, {"approver_id": str(user["_id"])}]},
        )
        scope_clauses: list[dict[str, Any]] = [
            {"principal_id": principal_id},
            {"owner_id": str(user["_id"])},
        ]
        if assigned_ids:
            scope_clauses.append({"indent_id": {"$in": assigned_ids}})
        if has_any_role(user, ("finance_officer", "security_officer")):
            scope_clauses.append({"status": {"$ne": "DRAFT"}})
        if "$or" in query:
            query = {"$and": [{"$or": query.pop("$or")}, {"$or": scope_clauses}], **query}
        else:
            query["$or"] = scope_clauses

    allowed_sort = {
        "created_at": "created_at",
        "updated_at": "updated_at",
        "indent_number": "indent_number",
        "estimated_budget_paise": "estimated_budget_paise",
        "required_delivery_date": "required_delivery_date",
        "priority": "priority",
        "status": "status",
    }
    sf = allowed_sort.get(sort_by, "created_at")
    sd = 1 if sort_dir.lower() == "asc" else -1
    page = max(1, page)
    limit = max(1, min(100, limit))
    total = await db.indents.count_documents(query)
    rows = await db.indents.find(query, {"_id": 0}).sort(sf, sd).skip((page - 1) * limit).limit(limit).to_list(length=limit)
    return serialize_docs(rows), total


async def get_indent_detail(db, indent_id: str, user: dict[str, Any]) -> dict[str, Any]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user)
    iid = doc["indent_id"]
    items = await db.indent_items.find({"indent_id": iid}, {"_id": 0}).sort("created_at", 1).to_list(length=500)
    documents = await db.indent_documents.find({"indent_id": iid}, {"_id": 0, "stored_path": 0, "upload_token": 0}).sort("created_at", -1).to_list(length=200)
    approvals = await db.indent_approvals.find({"indent_id": iid}, {"_id": 0}).sort([("sequence_order", 1), ("created_at", 1)]).to_list(length=100)
    audit_logs = await db.indent_audit_logs.find({"indent_id": iid}, {"_id": 0}).sort("created_at", -1).limit(200).to_list(length=200)
    rfqs = await db.rfqs.find({"indent_id": iid}, {"_id": 0}).sort("created_at", -1).to_list(length=50)
    return {
        "indent": serialize_doc(doc),
        "items": serialize_docs(items),
        "documents": [_safe_doc_public(d) for d in documents],
        "approvals": serialize_docs(approvals),
        "audit_logs": serialize_docs(audit_logs),
        "rfqs": serialize_docs(rfqs),
    }


async def update_indent(db, indent_id: str, payload: IndentUpdate, user: dict[str, Any]) -> dict[str, Any]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user, require_owner=True)
    if doc.get("status") not in EDITABLE_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot edit indent in status '{doc.get('status')}'. Only DRAFT or RETURNED indents can be modified.",
        )

    changes = payload.model_dump(exclude_none=True)
    if "currency" in changes:
        changes["currency"] = changes["currency"].upper()
    if "project_id" in changes:
        changes["project_title"] = await _validate_project_ref(db, changes["project_id"])
    if not changes:
        return serialize_doc(doc) or doc

    # If BOQ items exist, budget remains driven by BOQ total unless cleared
    if int(doc.get("boq_item_count", 0)) > 0 and "estimated_budget_paise" in changes:
        changes["estimated_budget_paise"] = int(doc.get("boq_total_paise", 0))

    now = utc_now()
    changes["updated_at"] = now
    updated = await db.indents.find_one_and_update(
        {"indent_id": doc["indent_id"], "status": {"$in": list(EDITABLE_STATUSES)}},
        {"$set": changes},
        return_document=ReturnDocument.AFTER,
    )
    if updated is None:
        raise HTTPException(status_code=409, detail="Indent status changed concurrently; please refresh and try again.")
    await _log_indent_audit(
        db,
        indent_id=doc["indent_id"],
        principal_id=doc["principal_id"],
        action="updated",
        actor=user,
        previous_status=doc.get("status"),
        new_status=updated.get("status"),
        details={"fields": sorted(changes.keys())},
    )
    return serialize_doc(updated) or updated


async def delete_indent(db, indent_id: str, user: dict[str, Any]) -> dict[str, Any]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user, require_owner=True)
    if doc.get("status") not in DELETABLE_STATUSES:
        raise HTTPException(status_code=409, detail="Only DRAFT indents can be deleted. Cancel submitted indents instead.")
    iid = doc["indent_id"]
    await db.indent_items.delete_many({"indent_id": iid})
    await db.indent_documents.delete_many({"indent_id": iid})
    await db.indent_approvals.delete_many({"indent_id": iid})
    await db.indents.delete_one({"indent_id": iid})
    await _log_indent_audit(
        db,
        indent_id=iid,
        principal_id=doc["principal_id"],
        action="deleted",
        actor=user,
        previous_status="DRAFT",
        new_status=None,
    )
    return {"indent_id": iid, "deleted": True}


# ─── BOQ Items ────────────────────────────────────────────────────────────────

async def add_boq_item(db, indent_id: str, payload: IndentItemCreate, user: dict[str, Any]) -> dict[str, Any]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user, require_owner=True)
    if doc.get("status") not in EDITABLE_STATUSES:
        raise HTTPException(status_code=409, detail="BOQ items can only be added while the indent is in DRAFT or RETURNED status.")
    now = utc_now()
    item_id = new_id("BOQ")
    total_paise = int(round(payload.quantity * payload.estimated_unit_price_paise))
    item_doc = {
        **payload.model_dump(),
        "item_id": item_id,
        "indent_id": doc["indent_id"],
        "principal_id": doc["principal_id"],
        "estimated_total_price_paise": total_paise,
        "created_by_user_id": user["user_id"],
        "created_at": now,
        "updated_at": now,
    }
    await db.indent_items.insert_one(item_doc)
    totals = await recalc_boq_totals(db, doc["indent_id"])
    await _log_indent_audit(
        db,
        indent_id=doc["indent_id"],
        principal_id=doc["principal_id"],
        action="boq_item.added",
        actor=user,
        details={"item_id": item_id, "item_code": payload.item_code, "estimated_total_price_paise": total_paise},
    )
    return {
        "item": serialize_doc(item_doc),
        "boq_total_paise": totals["boq_total_paise"],
        "boq_item_count": totals["boq_item_count"],
    }


async def list_boq_items(db, indent_id: str, user: dict[str, Any]) -> list[dict[str, Any]]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user)
    rows = await db.indent_items.find({"indent_id": doc["indent_id"]}, {"_id": 0}).sort("created_at", 1).to_list(length=500)
    return serialize_docs(rows)


async def update_boq_item(db, indent_id: str, item_id: str, payload: IndentItemUpdate, user: dict[str, Any]) -> dict[str, Any]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user, require_owner=True)
    if doc.get("status") not in EDITABLE_STATUSES:
        raise HTTPException(status_code=409, detail="BOQ items can only be edited while the indent is in DRAFT or RETURNED status.")
    item = await db.indent_items.find_one({"indent_id": doc["indent_id"], "item_id": item_id})
    if item is None:
        raise HTTPException(status_code=404, detail="BOQ item not found")
    changes = payload.model_dump(exclude_none=True)
    qty = float(changes.get("quantity", item["quantity"]))
    unit_price = int(changes.get("estimated_unit_price_paise", item["estimated_unit_price_paise"]))
    changes["estimated_total_price_paise"] = int(round(qty * unit_price))
    changes["updated_at"] = utc_now()
    updated = await db.indent_items.find_one_and_update(
        {"indent_id": doc["indent_id"], "item_id": item_id},
        {"$set": changes},
        return_document=ReturnDocument.AFTER,
    )
    totals = await recalc_boq_totals(db, doc["indent_id"])
    return {
        "item": serialize_doc(updated),
        "boq_total_paise": totals["boq_total_paise"],
        "boq_item_count": totals["boq_item_count"],
    }


async def delete_boq_item(db, indent_id: str, item_id: str, user: dict[str, Any]) -> dict[str, Any]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user, require_owner=True)
    if doc.get("status") not in EDITABLE_STATUSES:
        raise HTTPException(status_code=409, detail="BOQ items can only be deleted while the indent is in DRAFT or RETURNED status.")
    res = await db.indent_items.delete_one({"indent_id": doc["indent_id"], "item_id": item_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="BOQ item not found")
    totals = await recalc_boq_totals(db, doc["indent_id"])
    await _log_indent_audit(
        db,
        indent_id=doc["indent_id"],
        principal_id=doc["principal_id"],
        action="boq_item.deleted",
        actor=user,
        details={"item_id": item_id},
    )
    return {"item_id": item_id, "deleted": True, "boq_total_paise": totals["boq_total_paise"], "boq_item_count": totals["boq_item_count"]}


# ─── Document Management (Safe Chunked Storage + Signed Token URLs) ──────────

def _check_file_suffix(file_name: str) -> str:
    suffix = Path(file_name).suffix.lower()
    if suffix not in ALLOWED_DOC_SUFFIXES:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported file format '{suffix}'. Allowed: {', '.join(sorted(ALLOWED_DOC_SUFFIXES))}",
        )
    return suffix


def _verify_magic_bytes(suffix: str, content: bytes) -> bool:
    if suffix == ".pdf":
        return content.startswith(b"%PDF")
    if suffix in {".jpg", ".jpeg"}:
        return content.startswith(b"\xff\xd8\xff")
    if suffix == ".png":
        return content.startswith(b"\x89PNG\r\n\x1a\n")
    if suffix in {".xlsx", ".docx"}:
        return content.startswith(b"PK\x03\x04")
    if suffix in {".xls", ".doc"}:
        return content.startswith(b"\xd0\xcf\x11\xe0") or len(content) > 0
    return len(content) > 0


async def request_upload_url(db, indent_id: str, payload: DocumentUploadUrlRequest, user: dict[str, Any]) -> dict[str, Any]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user, require_owner=True)
    _check_file_suffix(payload.file_name)
    token = secrets.token_urlsafe(32)
    expires_at = utc_now() + timedelta(minutes=15)
    await db.indent_upload_tokens.insert_one({
        "token": token,
        "indent_id": doc["indent_id"],
        "principal_id": doc["principal_id"],
        "file_name": Path(payload.file_name).name,
        "content_type": payload.content_type,
        "category": payload.category,
        "size_bytes": payload.size_bytes,
        "created_by_user_id": user["user_id"],
        "expires_at": expires_at,
        "used": False,
    })
    return {
        "upload_url": f"/api/v1/indents/{doc['indent_id']}/documents",
        "upload_method": "POST",
        "upload_mode": "multipart_or_metadata",
        "upload_token": token,
        "expires_at": serialize_value(expires_at),
        "storage_backend": "local_protected_storage",
    }


async def upload_indent_document_file(
    db,
    indent_id: str,
    file: UploadFile,
    category: DocumentCategory,
    description: str,
    user: dict[str, Any],
) -> dict[str, Any]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user, require_owner=True)
    if not file.filename:
        raise HTTPException(status_code=422, detail="File name is required")
    suffix = _check_file_suffix(file.filename)

    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_DOC_BYTES:
            raise HTTPException(status_code=413, detail="Supporting document must not exceed 15 MB")
        chunks.append(chunk)
    content = b"".join(chunks)
    if total == 0:
        raise HTTPException(status_code=422, detail="Uploaded file is empty")
    if not _verify_magic_bytes(suffix, content):
        raise HTTPException(status_code=422, detail="File contents do not match the declared file format")

    sha256 = hashlib.sha256(content).hexdigest()
    target_dir = UPLOAD_ROOT / doc["indent_id"]
    target_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid4().hex}{suffix}"
    stored_path = target_dir / stored_name
    stored_path.write_bytes(content)

    now = utc_now()
    document_id = new_id("IDOC")
    record = {
        "document_id": document_id,
        "indent_id": doc["indent_id"],
        "principal_id": doc["principal_id"],
        "file_name": Path(file.filename).name,
        "category": category,
        "content_type": file.content_type or "application/octet-stream",
        "size_bytes": total,
        "checksum_sha256": sha256,
        "description": description.strip()[:1000],
        "stored_path": str(stored_path),
        "storage_status": "stored",
        "uploaded_by_user_id": user["user_id"],
        "uploaded_by_name": user["full_name"],
        "created_at": now,
    }
    await db.indent_documents.insert_one(record)
    count = await db.indent_documents.count_documents({"indent_id": doc["indent_id"]})
    await db.indents.update_one({"indent_id": doc["indent_id"]}, {"$set": {"document_count": count, "updated_at": now}})
    await _log_indent_audit(
        db,
        indent_id=doc["indent_id"],
        principal_id=doc["principal_id"],
        action="document.uploaded",
        actor=user,
        details={"document_id": document_id, "file_name": record["file_name"], "category": category, "size_bytes": total},
    )
    return _safe_doc_public(record)


async def register_indent_document_metadata(
    db,
    indent_id: str,
    payload: DocumentMetadataCreate,
    user: dict[str, Any],
) -> dict[str, Any]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user, require_owner=True)
    _check_file_suffix(payload.file_name)
    now = utc_now()
    document_id = new_id("IDOC")
    record = {
        "document_id": document_id,
        "indent_id": doc["indent_id"],
        "principal_id": doc["principal_id"],
        "file_name": Path(payload.file_name).name,
        "category": payload.category,
        "content_type": payload.content_type,
        "size_bytes": payload.size_bytes,
        "checksum_sha256": payload.checksum_sha256 or sha256_json({"file": payload.file_name, "indent_id": doc["indent_id"]}),
        "description": payload.description,
        "stored_path": None,
        "storage_status": "metadata_only",
        "uploaded_by_user_id": user["user_id"],
        "uploaded_by_name": user["full_name"],
        "created_at": now,
    }
    if payload.upload_token:
        await db.indent_upload_tokens.update_one({"token": payload.upload_token}, {"$set": {"used": True}})
    await db.indent_documents.insert_one(record)
    count = await db.indent_documents.count_documents({"indent_id": doc["indent_id"]})
    await db.indents.update_one({"indent_id": doc["indent_id"]}, {"$set": {"document_count": count, "updated_at": now}})
    await _log_indent_audit(
        db,
        indent_id=doc["indent_id"],
        principal_id=doc["principal_id"],
        action="document.registered",
        actor=user,
        details={"document_id": document_id, "file_name": record["file_name"], "category": payload.category},
    )
    return _safe_doc_public(record)


async def list_indent_documents(db, indent_id: str, user: dict[str, Any]) -> list[dict[str, Any]]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user)
    rows = await db.indent_documents.find({"indent_id": doc["indent_id"]}, {"_id": 0, "stored_path": 0, "upload_token": 0}).sort("created_at", -1).to_list(length=200)
    return [_safe_doc_public(r) for r in rows]


async def get_document_download_url(db, indent_id: str, document_id: str, user: dict[str, Any]) -> dict[str, Any]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user)
    drec = await db.indent_documents.find_one({"indent_id": doc["indent_id"], "document_id": document_id})
    if drec is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return {
        "document_id": document_id,
        "file_name": drec["file_name"],
        "download_url": f"/api/v1/indents/{doc['indent_id']}/documents/{document_id}/download",
        "file_available": bool(drec.get("stored_path") and Path(drec["stored_path"]).exists()),
        "checksum_sha256": drec.get("checksum_sha256"),
        "expires_in_seconds": 900,
    }


async def delete_indent_document(db, indent_id: str, document_id: str, user: dict[str, Any]) -> dict[str, Any]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user, require_owner=True)
    if doc.get("status") not in EDITABLE_STATUSES:
        raise HTTPException(status_code=409, detail="Documents can only be removed while the indent is DRAFT or RETURNED.")
    drec = await db.indent_documents.find_one_and_delete({"indent_id": doc["indent_id"], "document_id": document_id})
    if drec is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if drec.get("stored_path"):
        try:
            Path(drec["stored_path"]).unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not delete stored indent file %s", document_id)
    count = await db.indent_documents.count_documents({"indent_id": doc["indent_id"]})
    await db.indents.update_one({"indent_id": doc["indent_id"]}, {"$set": {"document_count": count, "updated_at": utc_now()}})
    return {"document_id": document_id, "deleted": True}


# ─── Validation, Submit, Cancel, Hold & Timeline ──────────────────────────────

async def validate_indent(db, indent_id: str, user: dict[str, Any]) -> dict[str, Any]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user)
    iid = doc["indent_id"]
    items = await db.indent_items.find({"indent_id": iid}, {"_id": 0}).to_list(length=500)
    docs = await db.indent_documents.find({"indent_id": iid}, {"_id": 0}).to_list(length=200)
    errors, warnings = _compute_validation_errors(doc, items, docs)
    now = utc_now()
    await db.indents.update_one(
        {"indent_id": iid},
        {"$set": {"validation_errors": errors, "validation_warnings": warnings, "last_validated_at": now, "updated_at": now}},
    )
    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "boq_item_count": len(items),
        "document_count": len(docs),
        "estimated_budget_paise": int(doc.get("estimated_budget_paise", 0)),
    }


async def _ensure_default_approvals(db, doc: dict[str, Any], workflow_mode: str, actor: dict[str, Any]) -> list[dict[str, Any]]:
    """Ensure TECHNICAL_REVIEW, FINANCIAL_REVIEW, and FINAL_APPROVAL records exist for current revision."""
    iid = doc["indent_id"]
    existing = await db.indent_approvals.find({"indent_id": iid, "revision": doc.get("revision", 1), "decision": "PENDING"}).to_list(length=50)
    if existing:
        # Make sure assigned records match workflow_mode ordering
        return existing

    # Create fresh stage records (never overwrite historical decisions!)
    now = utc_now()
    created: list[dict[str, Any]] = []
    for idx, stage in enumerate(APPROVAL_STAGE_ORDER, start=1):
        seq = 1 if workflow_mode == "parallel" else (1 if (workflow_mode == "hybrid" and idx in (1, 2)) else (2 if workflow_mode == "hybrid" else idx))
        aid = new_id("IAP")
        rec = {
            "approval_id": aid,
            "indent_id": iid,
            "indent_number": doc["indent_number"],
            "principal_id": doc["principal_id"],
            "revision": doc.get("revision", 1),
            "stage": stage,
            "workflow_mode": workflow_mode,
            "sequence_order": seq,
            "required": True,
            "assigned_role_group": list(STAGE_DEFAULT_ROLES[stage]),
            "approver_id": None,
            "approver_user_id": None,
            "approver_name": None,
            "decision": "PENDING",
            "remarks": "",
            "reference_documents": [],
            "decided_at": None,
            "created_by_user_id": actor["user_id"],
            "created_at": now,
            "updated_at": now,
        }
        await db.indent_approvals.insert_one(rec)
        created.append(rec)
    return created


async def submit_indent(db, indent_id: str, payload: IndentSubmitPayload, user: dict[str, Any]) -> dict[str, Any]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user, require_owner=True)
    if doc.get("status") not in EDITABLE_STATUSES:
        raise HTTPException(status_code=409, detail=f"Indent in status '{doc.get('status')}' cannot be submitted.")

    iid = doc["indent_id"]
    items = await db.indent_items.find({"indent_id": iid}, {"_id": 0}).to_list(length=500)
    docs = await db.indent_documents.find({"indent_id": iid}, {"_id": 0}).to_list(length=200)
    errors, warnings = _compute_validation_errors(doc, items, docs)
    if errors:
        raise HTTPException(status_code=422, detail=f"Validation failed: {' '.join(errors)}")

    workflow_mode = payload.workflow_mode or doc.get("workflow_mode", "sequential")
    now = utc_now()
    new_revision = int(doc.get("revision", 1)) + (1 if doc.get("status") == "RETURNED" else 0)
    next_status = "TECHNICAL_REVIEW"

    # Atomic status transition prevents duplicate double-submit
    updated = await db.indents.find_one_and_update(
        {"indent_id": iid, "status": {"$in": list(EDITABLE_STATUSES)}},
        {
            "$set": {
                "status": next_status,
                "workflow_mode": workflow_mode,
                "revision": new_revision,
                "validation_errors": [],
                "validation_warnings": warnings,
                "submitted_at": now,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if updated is None:
        raise HTTPException(status_code=409, detail="Indent has already been submitted.")

    # Reset/create fresh approval rows for this revision without deleting history
    await _ensure_default_approvals(db, updated, workflow_mode, user)
    await _log_indent_audit(
        db,
        indent_id=iid,
        principal_id=doc["principal_id"],
        action="submitted" if doc.get("status") == "DRAFT" else "resubmitted",
        actor=user,
        previous_status=doc.get("status"),
        new_status=next_status,
        details={"workflow_mode": workflow_mode, "revision": new_revision, "remarks": payload.remarks},
    )

    # Notify explicitly assigned approvers (if any)
    assigned_rows = await db.indent_approvals.find({"indent_id": iid, "revision": new_revision, "decision": "PENDING"}).to_list(length=20)
    for ap in assigned_rows:
        if ap.get("approver_id"):
            await emit_notification(
                db,
                recipient_id=ap["approver_id"],
                title=f"Indent Approval Required ({ap['stage'].replace('_', ' ').title()})",
                message=f"Indent {doc['indent_number']} — {doc['title']} is awaiting your review.",
                category="approval",
                entity_type="indent",
                entity_id=iid,
            )

    return {"indent": serialize_doc(updated), "warnings": warnings}


async def cancel_indent(db, indent_id: str, payload: IndentReasonPayload, user: dict[str, Any]) -> dict[str, Any]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user, require_owner=True)
    if doc.get("status") not in CANCELLABLE_STATUSES:
        raise HTTPException(status_code=409, detail=f"Indent in status '{doc.get('status')}' cannot be cancelled.")
    now = utc_now()
    updated = await db.indents.find_one_and_update(
        {"indent_id": doc["indent_id"], "status": {"$in": list(CANCELLABLE_STATUSES)}},
        {"$set": {"status": "CANCELLED", "cancelled_at": now, "cancel_reason": payload.reason, "updated_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    if updated is None:
        raise HTTPException(status_code=409, detail="Indent state changed concurrently.")
    await _log_indent_audit(
        db,
        indent_id=doc["indent_id"],
        principal_id=doc["principal_id"],
        action="cancelled",
        actor=user,
        previous_status=doc.get("status"),
        new_status="CANCELLED",
        details={"reason": payload.reason},
    )
    return serialize_doc(updated) or updated


async def hold_indent(db, indent_id: str, payload: IndentReasonPayload, user: dict[str, Any]) -> dict[str, Any]:
    doc = await get_indent_or_404(db, indent_id)
    if not is_admin(user) and not has_any_role(user, ("buyer", "finance_officer")):
        raise HTTPException(status_code=403, detail="Not authorized to place indent on hold")
    await assert_indent_access(db, doc, user)
    if doc.get("status") not in HOLDABLE_STATUSES:
        raise HTTPException(status_code=409, detail=f"Indent in status '{doc.get('status')}' cannot be placed on hold.")
    now = utc_now()
    updated = await db.indents.find_one_and_update(
        {"indent_id": doc["indent_id"], "status": {"$in": list(HOLDABLE_STATUSES)}},
        {"$set": {"status": "ON_HOLD", "previous_active_status": doc["status"], "hold_reason": payload.reason, "updated_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    await _log_indent_audit(db, indent_id=doc["indent_id"], principal_id=doc["principal_id"], action="on_hold", actor=user, previous_status=doc.get("status"), new_status="ON_HOLD", details={"reason": payload.reason})
    return serialize_doc(updated) or updated


async def resume_indent(db, indent_id: str, payload: IndentReasonPayload, user: dict[str, Any]) -> dict[str, Any]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user)
    if doc.get("status") != "ON_HOLD":
        raise HTTPException(status_code=409, detail="Only ON_HOLD indents can be resumed.")
    target = doc.get("previous_active_status") or "TECHNICAL_REVIEW"
    now = utc_now()
    updated = await db.indents.find_one_and_update(
        {"indent_id": doc["indent_id"], "status": "ON_HOLD"},
        {"$set": {"status": target, "updated_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    await _log_indent_audit(db, indent_id=doc["indent_id"], principal_id=doc["principal_id"], action="resumed", actor=user, previous_status="ON_HOLD", new_status=target, details={"reason": payload.reason})
    return serialize_doc(updated) or updated


async def get_timeline(db, indent_id: str, user: dict[str, Any]) -> list[dict[str, Any]]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user)
    rows = await db.indent_audit_logs.find({"indent_id": doc["indent_id"]}, {"_id": 0}).sort("created_at", -1).limit(300).to_list(length=300)
    return serialize_docs(rows)


# ─── Configurable Approval Workflow ──────────────────────────────────────────

async def list_eligible_approvers(db) -> list[dict[str, Any]]:
    rows = await db.users.find(
        {"account_status": {"$ne": "suspended"}, "$or": [{"account_type": {"$in": list(APPROVAL_ELIGIBLE_ROLES)}}, {"roles": {"$in": list(APPROVAL_ELIGIBLE_ROLES)}}]},
        {"_id": 0, "user_id": 1, "full_name": 1, "email": 1, "account_type": 1, "roles": 1},
    ).sort("full_name", 1).limit(100).to_list(length=100)
    return serialize_docs(rows)


async def assign_approvers(db, indent_id: str, payload: AssignApproversPayload, user: dict[str, Any]) -> list[dict[str, Any]]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user, require_owner=True)
    if doc.get("status") in {"APPROVED", "RFQ_CREATED", "CANCELLED", "REJECTED"}:
        raise HTTPException(status_code=409, detail="Cannot reassign approvers for a finalized indent.")

    now = utc_now()
    rev = int(doc.get("revision", 1))
    # Remove only undecided PENDING rows for current revision before recreating
    await db.indent_approvals.delete_many({"indent_id": doc["indent_id"], "revision": rev, "decision": "PENDING"})

    created: list[dict[str, Any]] = []
    for item in payload.assignments:
        approver_user = await db.users.find_one({"user_id": item.approver_user_id}, {"_id": 1, "user_id": 1, "full_name": 1, "account_type": 1})
        if approver_user is None:
            raise HTTPException(status_code=404, detail=f"Approver user '{item.approver_user_id}' not found")
        if approver_user.get("account_type") == "facilitation_centre":
            raise HTTPException(status_code=403, detail="Facilitation centres cannot be assigned as indent approvers")
        aid = new_id("IAP")
        rec = {
            "approval_id": aid,
            "indent_id": doc["indent_id"],
            "indent_number": doc["indent_number"],
            "principal_id": doc["principal_id"],
            "revision": rev,
            "stage": item.stage,
            "workflow_mode": payload.workflow_mode,
            "sequence_order": item.sequence_order,
            "required": item.required,
            "assigned_role_group": list(STAGE_DEFAULT_ROLES[item.stage]),
            "approver_id": str(approver_user["_id"]),
            "approver_user_id": approver_user["user_id"],
            "approver_name": approver_user["full_name"],
            "approver_role": approver_user["account_type"],
            "decision": "PENDING",
            "remarks": "",
            "reference_documents": [],
            "decided_at": None,
            "created_by_user_id": user["user_id"],
            "created_at": now,
            "updated_at": now,
        }
        await db.indent_approvals.insert_one(rec)
        created.append(rec)
        await emit_notification(
            db,
            recipient_id=str(approver_user["_id"]),
            title="Assigned as Indent Approver",
            message=f"You have been assigned to {item.stage.replace('_', ' ').title()} for {doc['indent_number']}.",
            category="approval",
            entity_type="indent",
            entity_id=doc["indent_id"],
        )

    await db.indents.update_one({"indent_id": doc["indent_id"]}, {"$set": {"workflow_mode": payload.workflow_mode, "updated_at": now}})
    await _log_indent_audit(
        db,
        indent_id=doc["indent_id"],
        principal_id=doc["principal_id"],
        action="approvers.assigned",
        actor=user,
        details={"workflow_mode": payload.workflow_mode, "count": len(created)},
    )
    return serialize_docs(created)


async def list_indent_approvals(db, indent_id: str, user: dict[str, Any]) -> list[dict[str, Any]]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user)
    rows = await db.indent_approvals.find({"indent_id": doc["indent_id"]}, {"_id": 0}).sort([("revision", -1), ("sequence_order", 1), ("created_at", 1)]).to_list(length=200)
    return serialize_docs(rows)


async def list_my_pending_approvals(db, user: dict[str, Any]) -> list[dict[str, Any]]:
    user_roles = {str(user.get("account_type", "")), *(str(r) for r in (user.get("roles") or []))}
    if is_admin(user):
        query: dict[str, Any] = {"decision": "PENDING"}
    else:
        query = {
            "decision": "PENDING",
            "$or": [
                {"approver_user_id": user.get("user_id")},
                {"approver_id": str(user["_id"])},
                {"approver_user_id": None, "assigned_role_group": {"$in": list(user_roles)}},
            ],
        }
    rows = await db.indent_approvals.find(query, {"_id": 0}).sort("created_at", -1).limit(100).to_list(length=100)
    indent_ids = list({r["indent_id"] for r in rows})
    if indent_ids:
        indents_map = {
            ind["indent_id"]: ind
            for ind in await db.indents.find({"indent_id": {"$in": indent_ids}}, {"_id": 0}).to_list(length=100)
        }
        # Show only approvals for active review indents
        enriched = []
        for r in rows:
            ind = indents_map.get(r["indent_id"])
            if not ind or ind.get("status") not in {"SUBMITTED", "TECHNICAL_REVIEW", "FINANCIAL_REVIEW", "FINAL_APPROVAL"}:
                continue
            enriched.append({
                **serialize_doc(r),
                "indent_title": ind.get("title"),
                "indent_status": ind.get("status"),
                "indent_priority": ind.get("priority"),
                "estimated_budget_paise": ind.get("estimated_budget_paise"),
                "department": ind.get("department"),
                "principal_org_name": ind.get("principal_org_name"),
                "created_by_user_id": ind.get("created_by_user_id"),
            })
        return enriched
    return []


async def _check_can_decide(db, indent: dict[str, Any], approval: dict[str, Any], user: dict[str, Any]) -> None:
    if user.get("account_type") == "facilitation_centre":
        raise HTTPException(status_code=403, detail="Facilitation centres cannot approve or sign indents.")

    # Self-approval prohibition unless explicitly enabled by admin-configured delegation policy
    if indent.get("owner_id") == str(user["_id"]) and not is_admin(user):
        policy = await db.configurations.find_one({"key": f"doa_self_approval:{indent['principal_id']}"})
        if not (policy and policy.get("allow_self_approval") is True):
            raise HTTPException(
                status_code=403,
                detail="You cannot approve your own indent unless explicitly permitted by your Principal's delegation-of-authority policy.",
            )

    if is_admin(user):
        return

    if approval.get("approver_user_id"):
        if approval["approver_user_id"] != user.get("user_id"):
            raise HTTPException(status_code=403, detail="Only the explicitly assigned approver can decide this stage.")
        return

    allowed_group = approval.get("assigned_role_group") or STAGE_DEFAULT_ROLES.get(approval["stage"], ())
    if not has_any_role(user, allowed_group):
        raise HTTPException(status_code=403, detail=f"Your role is not authorised for the {approval['stage']} approval stage.")


async def decide_approval(
    db,
    indent_id: str,
    approval_id: str,
    decision: str,
    payload: ApprovalDecisionPayload,
    user: dict[str, Any],
) -> dict[str, Any]:
    indent = await get_indent_or_404(db, indent_id)
    iid = indent["indent_id"]
    if indent.get("status") not in {"SUBMITTED", "TECHNICAL_REVIEW", "FINANCIAL_REVIEW", "FINAL_APPROVAL"}:
        raise HTTPException(status_code=409, detail=f"Indent in status '{indent.get('status')}' is not awaiting approval.")

    approval = await db.indent_approvals.find_one({"indent_id": iid, "approval_id": approval_id})
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval record not found")
    if approval.get("decision") != "PENDING":
        raise HTTPException(status_code=409, detail=f"This approval stage has already been decided ({approval['decision']}).")

    await _check_can_decide(db, indent, approval, user)

    # Enforce sequence order for sequential/hybrid workflows
    workflow_mode = approval.get("workflow_mode") or indent.get("workflow_mode", "sequential")
    if decision == "APPROVED" and workflow_mode in {"sequential", "hybrid"}:
        earlier_pending = await db.indent_approvals.count_documents({
            "indent_id": iid,
            "revision": approval.get("revision", 1),
            "required": True,
            "sequence_order": {"$lt": int(approval.get("sequence_order", 1))},
            "decision": {"$ne": "APPROVED"},
        })
        if earlier_pending > 0:
            raise HTTPException(status_code=409, detail="Previous required approval stage must be completed first.")

    if decision in {"REJECTED", "RETURNED"} and not payload.remarks.strip():
        raise HTTPException(status_code=422, detail=f"Remarks are required when marking an approval as {decision}.")

    now = utc_now()
    # Atomic guard against concurrent duplicate approval decisions
    updated_ap = await db.indent_approvals.find_one_and_update(
        {"approval_id": approval_id, "decision": "PENDING"},
        {
            "$set": {
                "decision": decision,
                "remarks": payload.remarks,
                "reference_documents": payload.reference_documents,
                "approver_id": str(user["_id"]),
                "approver_user_id": user["user_id"],
                "approver_name": user["full_name"],
                "approver_role": user["account_type"],
                "decided_at": now,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if updated_ap is None:
        raise HTTPException(status_code=409, detail="Another approver already finalized this approval record.")

    # Compute next indent status
    prev_status = indent["status"]
    rev = approval.get("revision", 1)
    if decision == "REJECTED":
        next_status = "REJECTED"
    elif decision == "RETURNED":
        next_status = "RETURNED"
    else:
        remaining = await db.indent_approvals.find(
            {"indent_id": iid, "revision": rev, "required": True, "decision": "PENDING"},
            {"stage": 1, "sequence_order": 1},
        ).sort("sequence_order", 1).to_list(length=20)
        if not remaining:
            next_status = "APPROVED"
        else:
            next_status = remaining[0]["stage"]

    indent_updates: dict[str, Any] = {"status": next_status, "updated_at": now}
    if next_status == "APPROVED":
        indent_updates["approved_at"] = now
    updated_indent = await db.indents.find_one_and_update(
        {"indent_id": iid},
        {"$set": indent_updates},
        return_document=ReturnDocument.AFTER,
    )

    await _log_indent_audit(
        db,
        indent_id=iid,
        principal_id=indent["principal_id"],
        action=f"approval.{decision.lower()}",
        actor=user,
        previous_status=prev_status,
        new_status=next_status,
        details={"approval_id": approval_id, "stage": approval["stage"], "remarks": payload.remarks},
    )

    # Notify indent creator
    await emit_notification(
        db,
        recipient_id=indent["owner_id"],
        title=f"Indent {decision.title()}: {indent['indent_number']}",
        message=f"{user['full_name']} marked {approval['stage'].replace('_', ' ').title()} as {decision}. {payload.remarks}".strip(),
        category="approval",
        entity_type="indent",
        entity_id=iid,
    )

    return {"approval": serialize_doc(updated_ap), "indent": serialize_doc(updated_indent)}


# ─── RFQ & AI Manufacturer Matching Integration ──────────────────────────────

async def generate_rfq_from_indent(
    db,
    indent_id: str,
    payload: GenerateRfqPayload,
    user: dict[str, Any],
) -> dict[str, Any]:
    indent = await get_indent_or_404(db, indent_id)
    if not has_any_role(user, ("procurement_officer",)):
        await assert_indent_access(db, indent, user, require_owner=True)

    status_val = indent.get("status")
    if status_val in {"REJECTED", "CANCELLED"}:
        raise HTTPException(status_code=409, detail=f"A {status_val} indent cannot generate an RFQ.")
    if status_val not in {"APPROVED", "RFQ_CREATED"}:
        raise HTTPException(status_code=409, detail="All mandatory approvals must be completed (APPROVED) before generating an RFQ.")

    iid = indent["indent_id"]
    existing_rfqs = await db.rfqs.count_documents({"indent_id": iid})
    if existing_rfqs > 0 and not payload.allow_additional:
        raise HTTPException(status_code=409, detail="An RFQ has already been generated for this indent. Set allow_additional=true to issue another RFQ.")

    items = await db.indent_items.find({"indent_id": iid}, {"_id": 0}).sort("created_at", 1).to_list(length=500)
    if not items:
        raise HTTPException(status_code=422, detail="Indent has no BOQ items; cannot generate RFQ.")

    now = utc_now()
    tech = indent.get("technical_requirements") or {}

    # 1. Reuse existing requirements collection so AI Matchmaking & Auctions link cleanly
    req_id = indent.get("linked_requirement_id") or new_id("REQ")
    existing_req = await db.requirements.find_one({"requirement_id": req_id})
    req_doc = {
        "requirement_id": req_id,
        "indent_id": iid,
        "indent_number": indent["indent_number"],
        "title": indent["title"],
        "industry": indent.get("department") or "Manufacturing",
        "process": tech.get("manufacturing_process") or indent["category"].replace("_", " ").title(),
        "quantity": int(max(1, round(float(indent.get("total_quantity") or items[0]["quantity"])))),
        "material": tech.get("material_grade") or "",
        "location_state": indent.get("delivery_location") or "",
        "budget_paise": int(indent.get("estimated_budget_paise", 0)),
        "description": indent["description"],
        "required_certifications": [],
        "required_machinery": [],
        "owner_id": indent["owner_id"],
        "status": "rfq_issued",
        "bom_items": serialize_docs(items),
        "specifications": [{"parameter": k, "value": v} for k, v in tech.items() if v],
        "targetDate": indent.get("required_delivery_date"),
        "updated_at": now,
    }
    if existing_req is None:
        req_doc["created_at"] = now
        req_doc["history"] = [{"event": "created_from_indent", "indent_id": iid, "at": now}]
        await db.requirements.insert_one(req_doc)
    else:
        await db.requirements.update_one({"requirement_id": req_id}, {"$set": req_doc})

    # 2. Reuse existing AI Matchmaking weighted scorer
    match_result = None
    top_vendor_ids: list[str] = []
    if payload.run_ai_matching:
        candidates = await _gather_candidates(db)
        ranked = sorted([_score_vendor(req_doc, v, DEFAULT_WEIGHTS) for v in candidates], key=lambda x: x["score"], reverse=True)[:10]
        result_id = new_id("MTH")
        match_doc = {
            "result_id": result_id,
            "requirement_id": req_id,
            "indent_id": iid,
            "owner_id": str(user["_id"]),
            "weights": DEFAULT_WEIGHTS,
            "matches": ranked,
            "shortlisted_vendor_ids": [r["vendor_id"] for r in ranked[:3]],
            "feedback": [],
            "engine": "deterministic_weighted_v1",
            "advisory_only": True,
            "created_at": now,
            "updated_at": now,
        }
        await db.match_results.insert_one(match_doc)
        match_result = serialize_doc(match_doc)
        top_vendor_ids = [r["vendor_id"] for r in ranked[: payload.auto_invite_top_n]] if payload.auto_invite_top_n > 0 else []

    # 3. Create linked RFQ in existing db.rfqs collection preserving frozen BOQ snapshot
    invite_ids = list(dict.fromkeys([*payload.invite_vendor_ids, *top_vendor_ids]))
    invitations = [{"vendor_id": vid, "message": f"Invited from approved indent {indent['indent_number']}", "status": "invited", "invited_at": now} for vid in invite_ids]
    rfq_id = new_id("RFQ")
    rfq_doc = {
        "rfq_id": rfq_id,
        "indent_id": iid,
        "indent_number": indent["indent_number"],
        "indent_revision": indent.get("revision", 1),
        "requirement_id": req_id,
        "owner_id": indent["owner_id"],
        "principal_id": indent["principal_id"],
        "title": payload.title or f"RFQ: {indent['title']} ({indent['indent_number']})",
        "instructions": payload.instructions or indent.get("special_instructions", ""),
        "due_date": payload.due_date or indent.get("required_delivery_date") or (now + timedelta(days=14)),
        "status": "open",
        "estimated_budget_paise": int(indent.get("estimated_budget_paise", 0)),
        "currency": indent.get("currency", "INR"),
        "manufacturing_arrangement": indent.get("manufacturing_arrangement", "single_participant"),
        "boq_snapshot": serialize_docs(items),
        "specifications_snapshot": serialize_value(tech),
        "invitations": invitations,
        "responses": [],
        "amendments": [],
        "created_at": now,
        "updated_at": now,
    }
    await db.rfqs.insert_one(rfq_doc)

    # Notify invited vendors
    for vid in invite_ids:
        vendor = await db.vendors.find_one({"vendor_id": vid}, {"owner_id": 1})
        if vendor and vendor.get("owner_id"):
            await emit_notification(
                db,
                recipient_id=vendor["owner_id"],
                title="New RFQ Invitation from Approved Indent",
                message=f"You are invited to quote on {rfq_doc['title']}",
                category="rfq",
                entity_type="rfq",
                entity_id=rfq_id,
            )

    # 4. Update indent status to RFQ_CREATED
    updated_indent = await db.indents.find_one_and_update(
        {"indent_id": iid},
        {
            "$set": {
                "status": "RFQ_CREATED",
                "linked_requirement_id": req_id,
                "rfq_count": existing_rfqs + 1,
                "updated_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )

    await _log_indent_audit(
        db,
        indent_id=iid,
        principal_id=indent["principal_id"],
        action="rfq.generated",
        actor=user,
        previous_status=status_val,
        new_status="RFQ_CREATED",
        details={"rfq_id": rfq_id, "requirement_id": req_id, "invited_vendors": len(invite_ids)},
    )
    return {
        "rfq": serialize_doc(rfq_doc),
        "requirement_id": req_id,
        "match_result": match_result,
        "indent": serialize_doc(updated_indent),
    }


async def list_indent_rfqs(db, indent_id: str, user: dict[str, Any]) -> list[dict[str, Any]]:
    doc = await get_indent_or_404(db, indent_id)
    await assert_indent_access(db, doc, user)
    rows = await db.rfqs.find({"indent_id": doc["indent_id"]}, {"_id": 0}).sort("created_at", -1).to_list(length=50)
    return serialize_docs(rows)


# ─── Dashboard Summary (KPIs + Status Chart + Monthly Trend) ──────────────────

async def get_dashboard_summary(db, user: dict[str, Any]) -> dict[str, Any]:
    scope: dict[str, Any] = {}
    if not is_admin(user) and user.get("account_type") != "auditor":
        principal_id, _ = derive_principal_context(user)
        assigned_ids = await db.indent_approvals.distinct(
            "indent_id",
            {"$or": [{"approver_user_id": user.get("user_id")}, {"approver_id": str(user["_id"])}]},
        )
        clauses: list[dict[str, Any]] = [{"principal_id": principal_id}, {"owner_id": str(user["_id"])}]
        if assigned_ids:
            clauses.append({"indent_id": {"$in": assigned_ids}})
        scope["$or"] = clauses

    all_indents = await db.indents.find(scope, {"_id": 0, "indent_id": 1, "indent_number": 1, "title": 1, "department": 1, "priority": 1, "status": 1, "estimated_budget_paise": 1, "rfq_count": 1, "required_delivery_date": 1, "created_at": 1}).sort("created_at", -1).limit(500).to_list(length=500)

    status_counts: dict[str, int] = {}
    monthly_counts: dict[str, int] = {}
    total_budget_paise = 0
    rfqs_generated = 0
    for ind in all_indents:
        st = str(ind.get("status", "DRAFT"))
        status_counts[st] = status_counts.get(st, 0) + 1
        total_budget_paise += int(ind.get("estimated_budget_paise", 0))
        rfqs_generated += int(ind.get("rfq_count", 0))
        ca = ind.get("created_at")
        if isinstance(ca, datetime):
            key = ca.strftime("%Y-%m")
            monthly_counts[key] = monthly_counts.get(key, 0) + 1

    # Ensure last 6 months are present in order for clean chart rendering
    now = utc_now()
    monthly_series = []
    for offset in range(5, -1, -1):
        dt = now - timedelta(days=offset * 30)
        ym = dt.strftime("%Y-%m")
        monthly_series.append({"month": ym, "label": dt.strftime("%b %y"), "count": monthly_counts.get(ym, 0)})

    pending_statuses = {"SUBMITTED", "TECHNICAL_REVIEW", "FINANCIAL_REVIEW", "FINAL_APPROVAL"}
    recent_ids = [i["indent_id"] for i in all_indents[:25]]
    activity = []
    if recent_ids:
        activity = await db.indent_audit_logs.find({"indent_id": {"$in": recent_ids}}, {"_id": 0}).sort("created_at", -1).limit(12).to_list(length=12)

    my_pending_count = len(await list_my_pending_approvals(db, user))

    return {
        "kpis": {
            "total_indents": len(all_indents),
            "draft_indents": status_counts.get("DRAFT", 0),
            "pending_approvals": sum(status_counts.get(s, 0) for s in pending_statuses),
            "my_pending_approvals": my_pending_count,
            "approved_indents": status_counts.get("APPROVED", 0),
            "rejected_indents": status_counts.get("REJECTED", 0) + status_counts.get("RETURNED", 0),
            "rfqs_generated": rfqs_generated or status_counts.get("RFQ_CREATED", 0),
            "total_budget_paise": total_budget_paise,
        },
        "status_distribution": [{"status": k, "count": v} for k, v in sorted(status_counts.items())],
        "monthly_trend": monthly_series,
        "recent_indents": serialize_docs(all_indents[:8]),
        "recent_activity": serialize_docs(activity),
    }
