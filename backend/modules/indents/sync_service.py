"""Shared Indent Synchronisation, Role Dashboards, Visibility & Manufacturing Link service.

Queries strictly the single authoritative db.indents record across every role.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from backend.core.helpers import emit_notification, is_admin, serialize_doc, serialize_docs, user_roles
from backend.modules.indents.events import indent_ws_hub
from backend.modules.indents.permissions import (
    FINANCIAL_ROLES,
    MANUFACTURER_ROLES,
    OPS_ROLES,
    PROCUREMENT_ROLES,
    STAGE_TO_ROLE_LABEL,
    TECHNICAL_ROLES,
    compute_indent_visibility,
    is_manufacturer_only,
    primary_dashboard_key,
)
from backend.modules.indents.schemas import ApprovalDecisionPayload
from backend.modules.indents import service


async def notify_role_pool(
    db,
    *,
    role_names: tuple[str, ...] | set[str] | frozenset[str],
    exclude_mongo_id: str | None = None,
    title: str,
    message: str,
    indent_id: str,
) -> list[str]:
    """Notify active users matching a role pool and return their public user_ids."""
    users = await db.users.find(
        {
            "account_status": {"$ne": "suspended"},
            "$or": [
                {"account_type": {"$in": list(role_names)}},
                {"roles": {"$in": list(role_names)}},
            ],
        },
        {"_id": 1, "user_id": 1},
    ).limit(50).to_list(length=50)
    notified_ids: list[str] = []
    for u in users:
        if exclude_mongo_id and str(u["_id"]) == exclude_mongo_id:
            continue
        await emit_notification(
            db,
            recipient_id=str(u["_id"]),
            title=title,
            message=message,
            category="approval",
            entity_type="indent",
            entity_id=indent_id,
        )
        if u.get("user_id"):
            notified_ids.append(str(u["user_id"]))
    return notified_ids


async def sync_indent_pointer_fields(db, indent_id: str) -> dict[str, Any] | None:
    """Keep current_stage, current_approver_id, current_approver_role & version accurate on db.indents."""
    indent = await db.indents.find_one({"indent_id": indent_id})
    if not indent:
        return None
    status = str(indent.get("status", "DRAFT"))
    approver_id = None
    approver_role = STAGE_TO_ROLE_LABEL.get(status)
    pending = await db.indent_approvals.find(
        {"indent_id": indent_id, "revision": indent.get("revision", 1), "decision": "PENDING"},
        {"approver_user_id": 1, "stage": 1, "sequence_order": 1},
    ).sort("sequence_order", 1).to_list(length=10)
    if pending and status in {"SUBMITTED", "TECHNICAL_REVIEW", "FINANCIAL_REVIEW", "FINAL_APPROVAL"}:
        active = pending[0]
        approver_id = active.get("approver_user_id")
        approver_role = STAGE_TO_ROLE_LABEL.get(active.get("stage", status), approver_role)
    updated = await db.indents.find_one_and_update(
        {"indent_id": indent_id},
        {
            "$set": {
                "current_stage": status,
                "current_approver_id": approver_id,
                "current_approver_role": approver_role,
            },
            "$inc": {"version": 1},
        },
        return_document=True,
    )
    return updated or indent


async def get_shared_indent_visibility(db, indent_id: str, user: dict[str, Any]) -> dict[str, Any]:
    indent = await service.get_indent_or_404(db, indent_id)
    iid = indent["indent_id"]
    approvals = await db.indent_approvals.find({"indent_id": iid}, {"_id": 0}).to_list(length=100)
    rfqs = await db.rfqs.find({"indent_id": iid}, {"_id": 0}).to_list(length=50)
    policy = await db.configurations.find_one({"key": f"doa_self_approval:{indent['principal_id']}"})
    vis = compute_indent_visibility(
        user,
        indent,
        approvals,
        rfqs,
        allow_self_approval=bool(policy and policy.get("allow_self_approval") is True),
    )
    return {
        "indent_id": iid,
        "indent_number": indent["indent_number"],
        "status": indent["status"],
        "current_stage": indent.get("current_stage") or indent["status"],
        "current_approver_role": indent.get("current_approver_role") or STAGE_TO_ROLE_LABEL.get(indent["status"]),
        **vis,
    }


async def get_manufacturing_progress(db, indent: dict[str, Any], rfqs: list[dict[str, Any]]) -> dict[str, Any]:
    """Assemble Tab 7 (Manufacturing) live from existing orders, projects, inspections & deliveries."""
    req_ids = [r.get("requirement_id") for r in rfqs if r.get("requirement_id")]
    if indent.get("linked_requirement_id"):
        req_ids.append(indent["linked_requirement_id"])
    req_ids = list({rid for rid in req_ids if rid})

    project_ids: list[str] = []
    if indent.get("project_id"):
        project_ids.append(indent["project_id"])

    projects: list[dict[str, Any]] = []
    if req_ids or project_ids:
        clauses: list[dict[str, Any]] = []
        if project_ids:
            clauses.append({"project_id": {"$in": project_ids}})
        if req_ids:
            clauses.append({"requirement_id": {"$in": req_ids}})
        projects = await db.projects.find({"$or": clauses}, {"_id": 0}).limit(20).to_list(length=20)
        project_ids = list({*project_ids, *(p["project_id"] for p in projects if p.get("project_id"))})

    orders = []
    if indent.get("work_order_id"):
        orders = await db.purchase_orders.find({"order_id": indent["work_order_id"]}, {"_id": 0}).to_list(length=20)
    elif req_ids:
        contract_ids = await db.contracts.distinct("contract_id", {"requirement_id": {"$in": req_ids}})
        if contract_ids:
            orders = await db.purchase_orders.find({"contract_id": {"$in": contract_ids}}, {"_id": 0}).limit(20).to_list(length=20)

    inspections = []
    deliveries = []
    if project_ids:
        inspections = await db.inspections.find({"project_id": {"$in": project_ids}}, {"_id": 0}).sort("created_at", -1).limit(20).to_list(length=20)
        deliveries = await db.deliveries.find({"project_id": {"$in": project_ids}}, {"_id": 0}).sort("created_at", -1).limit(20).to_list(length=20)

    return {
        "projects": serialize_docs(projects),
        "work_orders": serialize_docs(orders),
        "inspections": serialize_docs(inspections),
        "deliveries": serialize_docs(deliveries),
    }


async def get_shared_indent_detail(db, indent_id: str, user: dict[str, Any]) -> dict[str, Any]:
    """Single authoritative indent detail filtered strictly by backend permissions & confidentiality."""
    indent = await service.get_indent_or_404(db, indent_id)
    iid = indent["indent_id"]
    approvals = await db.indent_approvals.find({"indent_id": iid}, {"_id": 0}).sort([("revision", -1), ("sequence_order", 1), ("created_at", 1)]).to_list(length=100)
    rfqs = await db.rfqs.find({"indent_id": iid}, {"_id": 0}).sort("created_at", -1).to_list(length=50)
    policy = await db.configurations.find_one({"key": f"doa_self_approval:{indent['principal_id']}"})
    vis = compute_indent_visibility(
        user,
        indent,
        approvals,
        rfqs,
        allow_self_approval=bool(policy and policy.get("allow_self_approval") is True),
    )
    if not vis["can_view"]:
        raise HTTPException(status_code=403, detail="You do not have permission to view this indent at its current stage.")

    items = await db.indent_items.find({"indent_id": iid}, {"_id": 0}).sort("created_at", 1).to_list(length=500)
    documents = await db.indent_documents.find({"indent_id": iid}, {"_id": 0, "stored_path": 0, "upload_token": 0}).sort("created_at", -1).to_list(length=200)
    audit_logs = []
    if "timeline" in vis["visible_tabs"]:
        audit_logs = await db.indent_audit_logs.find({"indent_id": iid}, {"_id": 0}).sort("created_at", -1).limit(200).to_list(length=200)

    safe_indent = serialize_doc(indent) or {}
    safe_rfqs = serialize_docs(rfqs)
    safe_approvals = serialize_docs(approvals) if "approvals" in vis["visible_tabs"] else []

    # Manufacturer confidentiality enforcement (never leak Principal internals or rival bids!)
    if vis["hide_internal_remarks"]:
        safe_indent.pop("remarks", None)
        safe_indent.pop("estimated_budget_paise", None)
        safe_indent.pop("boq_total_paise", None)
        safe_approvals = []
        audit_logs = []
        uid_str = str(user["_id"])
        for rfq in safe_rfqs:
            rfq["responses"] = [r for r in (rfq.get("responses") or []) if r.get("submitted_by") == uid_str]
            rfq.pop("estimated_budget_paise", None)
        for it in items:
            it.pop("estimated_unit_price_paise", None)
            it.pop("estimated_total_price_paise", None)
        documents = [d for d in documents if d.get("category") in {"engineering_drawing", "technical_specification", "quality_standard", "reference_image", "boq_sheet"}]

    manufacturing = await get_manufacturing_progress(db, indent, rfqs)

    return {
        "indent": safe_indent,
        "items": serialize_docs(items),
        "documents": [service._safe_doc_public(d) for d in documents],
        "approvals": safe_approvals,
        "audit_logs": serialize_docs(audit_logs),
        "rfqs": safe_rfqs,
        "manufacturing": manufacturing,
        "visibility": vis,
    }


async def get_shared_indent_list(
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
    """Role- and stage-aware listing over the single authoritative db.indents collection."""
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

    roles = user_roles(user)
    if not is_admin(user) and "auditor" not in roles:
        principal_id, _ = service.derive_principal_context(user)
        assigned_ids = await db.indent_approvals.distinct(
            "indent_id",
            {"$or": [{"approver_user_id": user.get("user_id")}, {"approver_id": str(user["_id"])}]},
        )
        scope_clauses: list[dict[str, Any]] = []
        if is_manufacturer_only(user):
            vendor_ids = [v for v in (user.get("company_id"), user.get("user_id")) if v]
            rfq_indent_ids = await db.rfqs.distinct(
                "indent_id",
                {"$or": [{"status": "open"}, {"invitations.vendor_id": {"$in": vendor_ids}}]},
            )
            scope_clauses.append({"indent_id": {"$in": [i for i in rfq_indent_ids if i]}})
        else:
            scope_clauses.extend([
                {"principal_id": principal_id},
                {"owner_id": str(user["_id"])},
            ])
            if assigned_ids:
                scope_clauses.append({"indent_id": {"$in": assigned_ids}})
            if roles & TECHNICAL_ROLES:
                scope_clauses.append({"status": {"$in": ["SUBMITTED", "TECHNICAL_REVIEW", "FINANCIAL_REVIEW", "FINAL_APPROVAL", "APPROVED", "RETURNED", "REJECTED", "RFQ_CREATED"]}})
            if roles & FINANCIAL_ROLES:
                scope_clauses.append({"status": {"$in": ["FINANCIAL_REVIEW", "FINAL_APPROVAL", "APPROVED", "RETURNED", "REJECTED", "RFQ_CREATED", "ON_HOLD"]}})
            if roles & PROCUREMENT_ROLES:
                scope_clauses.append({"status": {"$in": ["APPROVED", "RFQ_CREATED"]}})
            if "security_officer" in roles:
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

    mfg_only = is_manufacturer_only(user)
    if mfg_only:
        for r in rows:
            r.pop("estimated_budget_paise", None)
            r.pop("boq_total_paise", None)
            r.pop("remarks", None)
    return serialize_docs(rows), total


async def decide_current_approval_convenience(
    db,
    indent_id: str,
    decision: str,
    payload: ApprovalDecisionPayload,
    user: dict[str, Any],
) -> dict[str, Any]:
    """Allow POST /indents/{id}/approvals/approve|reject|return without looking up approval_id first."""
    indent = await service.get_indent_or_404(db, indent_id)
    iid = indent["indent_id"]
    approvals = await db.indent_approvals.find({"indent_id": iid}, {"_id": 0}).sort("sequence_order", 1).to_list(length=50)
    rfqs = await db.rfqs.find({"indent_id": iid}, {"_id": 0}).to_list(length=20)
    vis = compute_indent_visibility(user, indent, approvals, rfqs)
    ap_id = vis.get("pending_approval_id")
    if not ap_id:
        raise HTTPException(status_code=403, detail="You do not have an active pending approval stage for this indent.")
    result = await service.decide_approval(db, iid, ap_id, decision, payload, user)
    await sync_indent_pointer_fields(db, iid)
    return result


async def get_role_dashboard(db, role_dashboard: str, user: dict[str, Any]) -> dict[str, Any]:
    """Unified live dashboard aggregator over the single authoritative db.indents collection."""
    roles = user_roles(user)
    key = role_dashboard.lower().strip()
    if key == "auto":
        key = primary_dashboard_key(user)

    allowed_dashboards = {
        "indent-creator",
        "technical-head",
        "finance-head",
        "final-approver",
        "procurement-officer",
        "manufacturer",
        "platform-operations",
    }
    if key not in allowed_dashboards:
        raise HTTPException(status_code=404, detail=f"Unknown dashboard '{role_dashboard}'.")

    # Enforce backend dashboard access (admin can inspect all dashboards)
    if not is_admin(user):
        if key == "platform-operations" and not (roles & OPS_ROLES):
            raise HTTPException(status_code=403, detail="Not authorized for Platform Operations dashboard.")
        if key == "technical-head" and not (roles & TECHNICAL_ROLES):
            raise HTTPException(status_code=403, detail="Not authorized for Technical Head dashboard.")
        if key == "finance-head" and not (roles & FINANCIAL_ROLES):
            raise HTTPException(status_code=403, detail="Not authorized for Finance Head dashboard.")
        if key == "final-approver" and not (roles & FINAL_ROVER_SET()):
            raise HTTPException(status_code=403, detail="Not authorized for Final Approver dashboard.")
        if key == "procurement-officer" and not (roles & PROCUREMENT_ROLES):
            raise HTTPException(status_code=403, detail="Not authorized for Procurement Officer dashboard.")

    principal_id, _ = service.derive_principal_context(user)
    uid = str(user["_id"])
    pub_uid = str(user.get("user_id", ""))

    # Build role-specific sections from the SAME db.indents documents!
    sections: list[dict[str, Any]] = []
    stats: dict[str, int] = {}

    if key == "indent-creator":
        base_q = {} if is_admin(user) else {"$or": [{"owner_id": uid}, {"principal_id": principal_id}]}
        mine = await db.indents.find(base_q, {"_id": 0}).sort("updated_at", -1).limit(100).to_list(length=100)
        submitted = [i for i in mine if i.get("status") != "DRAFT"]
        drafts = [i for i in mine if i.get("status") == "DRAFT"]
        tracking = [i for i in mine if i.get("status") in {"SUBMITTED", "TECHNICAL_REVIEW", "FINANCIAL_REVIEW", "FINAL_APPROVAL", "RETURNED", "APPROVED", "RFQ_CREATED"}]
        stats = {
            "total": len(mine),
            "drafts": len(drafts),
            "submitted": len(submitted),
            "in_review": len([i for i in mine if i.get("status") in {"SUBMITTED", "TECHNICAL_REVIEW", "FINANCIAL_REVIEW", "FINAL_APPROVAL"}]),
            "approved": len([i for i in mine if i.get("status") in {"APPROVED", "RFQ_CREATED"}]),
            "returned_or_rejected": len([i for i in mine if i.get("status") in {"RETURNED", "REJECTED"}]),
        }
        sections = [
            {"id": "my_indents", "title": "My Indents", "items": serialize_docs(mine[:20])},
            {"id": "submitted", "title": "Submitted & Active Tracking", "items": serialize_docs(tracking[:20])},
        ]

    elif key == "technical-head":
        pending_ids = await db.indent_approvals.distinct("indent_id", {"stage": "TECHNICAL_REVIEW", "decision": "PENDING"})
        done_ids = await db.indent_approvals.distinct("indent_id", {"stage": "TECHNICAL_REVIEW", "decision": "APPROVED"})
        pending = await db.indents.find({"indent_id": {"$in": pending_ids}, "status": {"$in": ["SUBMITTED", "TECHNICAL_REVIEW"]}}, {"_id": 0}).sort("updated_at", -1).limit(50).to_list(length=50)
        approved = await db.indents.find({"indent_id": {"$in": done_ids}}, {"_id": 0}).sort("updated_at", -1).limit(50).to_list(length=50)
        stats = {"pending_technical": len(pending), "approved_technical": len(approved)}
        sections = [
            {"id": "pending_technical", "title": "Pending Technical Reviews", "items": serialize_docs(pending)},
            {"id": "approved_technical", "title": "Approved Technical Reviews", "items": serialize_docs(approved)},
        ]

    elif key == "finance-head":
        pending_ids = await db.indent_approvals.distinct("indent_id", {"stage": "FINANCIAL_REVIEW", "decision": "PENDING"})
        done_ids = await db.indent_approvals.distinct("indent_id", {"stage": "FINANCIAL_REVIEW", "decision": "APPROVED"})
        pending = await db.indents.find({"indent_id": {"$in": pending_ids}, "status": "FINANCIAL_REVIEW"}, {"_id": 0}).sort("updated_at", -1).limit(50).to_list(length=50)
        approved = await db.indents.find({"indent_id": {"$in": done_ids}}, {"_id": 0}).sort("updated_at", -1).limit(50).to_list(length=50)
        stats = {"pending_financial": len(pending), "approved_financial": len(approved)}
        sections = [
            {"id": "pending_financial", "title": "Pending Financial Reviews", "items": serialize_docs(pending)},
            {"id": "approved_financial", "title": "Approved Financial Reviews", "items": serialize_docs(approved)},
        ]

    elif key == "final-approver":
        pending_ids = await db.indent_approvals.distinct("indent_id", {"stage": "FINAL_APPROVAL", "decision": "PENDING"})
        pending = await db.indents.find({"indent_id": {"$in": pending_ids}, "status": "FINAL_APPROVAL"}, {"_id": 0}).sort("updated_at", -1).limit(50).to_list(length=50)
        approved = await db.indents.find({"status": {"$in": ["APPROVED", "RFQ_CREATED"]}}, {"_id": 0}).sort("approved_at", -1).limit(50).to_list(length=50)
        stats = {"pending_final": len(pending), "final_approved": len(approved)}
        sections = [
            {"id": "pending_final", "title": "Pending Final Approvals", "items": serialize_docs(pending)},
            {"id": "approved_indents", "title": "Approved Indents", "items": serialize_docs(approved)},
        ]

    elif key == "procurement-officer":
        ready = await db.indents.find({"status": "APPROVED"}, {"_id": 0}).sort("approved_at", -1).limit(50).to_list(length=50)
        rfq_issued = await db.indents.find({"status": "RFQ_CREATED"}, {"_id": 0}).sort("updated_at", -1).limit(50).to_list(length=50)
        stats = {"ready_for_rfq": len(ready), "rfq_created": len(rfq_issued)}
        sections = [
            {"id": "ready_for_rfq", "title": "Approved Indents Ready for RFQ", "items": serialize_docs(ready)},
            {"id": "rfq_created", "title": "Active RFQs Linked to Indents", "items": serialize_docs(rfq_issued)},
        ]

    elif key == "manufacturer":
        vendor_ids = [v for v in (user.get("company_id"), pub_uid) if v]
        rfqs = await db.rfqs.find(
            {"$or": [{"status": "open"}, {"invitations.vendor_id": {"$in": vendor_ids}}]},
            {"_id": 0, "rfq_id": 1, "indent_id": 1, "indent_number": 1, "title": 1, "status": 1, "due_date": 1, "boq_snapshot": 1, "created_at": 1},
        ).sort("created_at", -1).limit(50).to_list(length=50)
        linked_indents = [r["indent_id"] for r in rfqs if r.get("indent_id")]
        # Strictly strip confidential Principal remarks & budget for manufacturers
        indents = await db.indents.find(
            {"indent_id": {"$in": linked_indents}},
            {"_id": 0, "indent_id": 1, "indent_number": 1, "title": 1, "category": 1, "status": 1, "required_delivery_date": 1, "delivery_location": 1},
        ).to_list(length=50)
        stats = {"open_rfqs": len([r for r in rfqs if r.get("status") == "open"]), "invited_indents": len(indents)}
        sections = [
            {"id": "rfq_opportunities", "title": "RFQs Available for Quotation", "items": serialize_docs(rfqs)},
            {"id": "linked_indents", "title": "Linked Manufacturing Indents", "items": serialize_docs(indents)},
        ]

    else:  # platform-operations
        all_rows = await db.indents.find({}, {"_id": 0}).sort("updated_at", -1).limit(100).to_list(length=100)
        by_stage: dict[str, int] = {}
        for r in all_rows:
            st = str(r.get("status", "DRAFT"))
            by_stage[st] = by_stage.get(st, 0) + 1
        stats = {
            "total": len(all_rows),
            "pending_review": sum(by_stage.get(s, 0) for s in ("SUBMITTED", "TECHNICAL_REVIEW", "FINANCIAL_REVIEW", "FINAL_APPROVAL")),
            "approved": by_stage.get("APPROVED", 0),
            "rfq_created": by_stage.get("RFQ_CREATED", 0),
            "returned_or_rejected": by_stage.get("RETURNED", 0) + by_stage.get("REJECTED", 0),
        }
        sections = [
            {"id": "operational_monitoring", "title": "All Indents — Live Operational Stage", "items": serialize_docs(all_rows[:40])},
        ]

    recent_activity = await db.indent_audit_logs.find({}, {"_id": 0}).sort("created_at", -1).limit(12).to_list(length=12) if not is_manufacturer_only(user) else []
    return {
        "dashboard": key,
        "stats": stats,
        "sections": sections,
        "recent_activity": serialize_docs(recent_activity),
        "websocket_url": "/api/v1/ws/indents",
    }


def FINAL_ROVER_SET() -> frozenset[str]:
    return frozenset({"final_approver", "buyer", "administrator"})


async def broadcast_indent_event(
    db,
    event_name: str,
    indent_id: str,
    actor: dict[str, Any] | None = None,
    *,
    invited_vendor_ids: list[str] | None = None,
    remarks: str | None = None,
) -> None:
    """Refresh pointer fields on the single indent, notify next role pool, and emit WS event."""
    updated = await sync_indent_pointer_fields(db, indent_id)
    if not updated:
        return
    exclude = str(actor["_id"]) if actor else None
    num = updated.get("indent_number", indent_id)
    title = updated.get("title", "")
    target_user_ids: list[str] = []

    if event_name == "indent.submitted":
        target_user_ids = await notify_role_pool(
            db,
            role_names=TECHNICAL_ROLES - {"administrator"},
            exclude_mongo_id=exclude,
            title=f"Technical Review Pending: {num}",
            message=f"{title} is ready for Technical Review.",
            indent_id=indent_id,
        )
    elif event_name == "indent.technical_approved":
        target_user_ids = await notify_role_pool(
            db,
            role_names=FINANCIAL_ROLES - {"administrator"},
            exclude_mongo_id=exclude,
            title=f"Financial Review Pending: {num}",
            message=f"Technical review approved for {title}. Ready for Financial Review.",
            indent_id=indent_id,
        )
    elif event_name == "indent.financial_approved":
        target_user_ids = await notify_role_pool(
            db,
            role_names=FINAL_ROVER_SET() - {"administrator"},
            exclude_mongo_id=exclude,
            title=f"Final Approval Pending: {num}",
            message=f"Financial review approved for {title}. Ready for Final Authority approval.",
            indent_id=indent_id,
        )
    elif event_name == "indent.final_approved":
        target_user_ids = await notify_role_pool(
            db,
            role_names=PROCUREMENT_ROLES - {"administrator"},
            exclude_mongo_id=exclude,
            title=f"Indent Approved — Ready for RFQ: {num}",
            message=f"{title} received final approval and is ready for RFQ generation.",
            indent_id=indent_id,
        )

    await indent_ws_hub.broadcast(
        event_name,
        indent=updated,
        actor_user_id=actor.get("user_id") if actor else None,
        extra={"remarks": remarks} if remarks else None,
        target_user_ids=target_user_ids,
        invited_vendor_ids=invited_vendor_ids,
    )
