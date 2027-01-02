"""Central permission engine & role-based visibility rules for Shared Indent Management.

One authoritative db.indents record; every role receives only the fields, tabs,
and actions authorised by its real permissions, organisation membership, and stage.
"""

from __future__ import annotations

from typing import Any

from backend.core.helpers import is_admin, user_roles

# 24 granular Indent Management permissions
ALL_INDENT_PERMISSIONS = (
    "indent.create",
    "indent.view_own",
    "indent.view_department",
    "indent.view_organisation",
    "indent.edit_draft",
    "indent.edit_returned",
    "indent.submit",
    "indent.cancel",
    "indent.view_boq",
    "indent.manage_boq",
    "indent.view_documents",
    "indent.upload_documents",
    "indent.approve_technical",
    "indent.approve_financial",
    "indent.approve_final",
    "indent.assign_approver",
    "indent.view_approval_history",
    "indent.view_audit_history",
    "indent.generate_rfq",
    "indent.view_rfq",
    "indent.view_supplier_bids",
    "indent.approve_award",
    "indent.view_manufacturing_progress",
    "indent.view_quality_reports",
)

# Central role -> permissions mapping (supports both base Attha roles and fine-grained secondary roles)
ROLE_INDENT_PERMISSIONS: dict[str, set[str]] = {
    "buyer": {
        "indent.create",
        "indent.view_own",
        "indent.view_department",
        "indent.view_organisation",
        "indent.edit_draft",
        "indent.edit_returned",
        "indent.submit",
        "indent.cancel",
        "indent.view_boq",
        "indent.manage_boq",
        "indent.view_documents",
        "indent.upload_documents",
        "indent.approve_final",
        "indent.assign_approver",
        "indent.view_approval_history",
        "indent.view_audit_history",
        "indent.generate_rfq",
        "indent.view_rfq",
        "indent.view_supplier_bids",
        "indent.approve_award",
        "indent.view_manufacturing_progress",
        "indent.view_quality_reports",
    },
    "procurement_officer": {
        "indent.view_organisation",
        "indent.view_boq",
        "indent.view_documents",
        "indent.view_approval_history",
        "indent.view_audit_history",
        "indent.generate_rfq",
        "indent.view_rfq",
        "indent.view_supplier_bids",
        "indent.view_manufacturing_progress",
        "indent.view_quality_reports",
    },
    "technical_head": {
        "indent.view_organisation",
        "indent.view_boq",
        "indent.view_documents",
        "indent.approve_technical",
        "indent.view_approval_history",
        "indent.view_audit_history",
        "indent.view_quality_reports",
    },
    "finance_head": {
        "indent.view_organisation",
        "indent.view_boq",
        "indent.view_documents",
        "indent.approve_financial",
        "indent.view_approval_history",
        "indent.view_audit_history",
    },
    "final_approver": {
        "indent.view_organisation",
        "indent.view_boq",
        "indent.view_documents",
        "indent.approve_final",
        "indent.view_approval_history",
        "indent.view_audit_history",
        "indent.approve_award",
    },
    "facilitation_centre": {
        "indent.create",
        "indent.view_own",
        "indent.edit_draft",
        "indent.edit_returned",
        "indent.submit",
        "indent.view_boq",
        "indent.manage_boq",
        "indent.view_documents",
        "indent.upload_documents",
        "indent.view_rfq",
    },
    "engineering_consultant": {
        "indent.view_boq",
        "indent.view_documents",
        "indent.approve_technical",
        "indent.view_approval_history",
        "indent.view_audit_history",
        "indent.view_quality_reports",
        "indent.view_manufacturing_progress",
    },
    "quality_inspector": {
        "indent.view_boq",
        "indent.view_documents",
        "indent.approve_technical",
        "indent.view_approval_history",
        "indent.view_quality_reports",
        "indent.view_manufacturing_progress",
    },
    "project_management_consultant": {
        "indent.view_boq",
        "indent.view_documents",
        "indent.approve_technical",
        "indent.view_approval_history",
        "indent.view_audit_history",
        "indent.view_manufacturing_progress",
        "indent.view_quality_reports",
    },
    "consultant": {
        "indent.view_boq",
        "indent.view_documents",
        "indent.approve_technical",
        "indent.view_approval_history",
        "indent.view_quality_reports",
        "indent.view_manufacturing_progress",
    },
    "financial_consultant": {
        "indent.view_boq",
        "indent.view_documents",
        "indent.approve_financial",
        "indent.view_approval_history",
    },
    "finance_officer": {
        "indent.view_organisation",
        "indent.view_boq",
        "indent.view_documents",
        "indent.approve_financial",
        "indent.view_approval_history",
        "indent.view_audit_history",
    },
    "finance_partner": {
        "indent.view_boq",
        "indent.view_documents",
        "indent.approve_financial",
        "indent.view_approval_history",
    },
    "vendor": {
        "indent.view_boq",
        "indent.view_rfq",
        "indent.view_manufacturing_progress",
        "indent.view_quality_reports",
    },
    "manufacturer": {
        "indent.view_boq",
        "indent.view_rfq",
        "indent.view_manufacturing_progress",
        "indent.view_quality_reports",
    },
    "auditor": {
        "indent.view_organisation",
        "indent.view_boq",
        "indent.view_documents",
        "indent.view_approval_history",
        "indent.view_audit_history",
        "indent.view_rfq",
        "indent.view_manufacturing_progress",
        "indent.view_quality_reports",
    },
    "security_officer": {
        "indent.view_organisation",
        "indent.view_audit_history",
        "indent.view_approval_history",
    },
    "administrator": set(ALL_INDENT_PERMISSIONS),
}

TECHNICAL_ROLES = frozenset({"technical_head", "engineering_consultant", "quality_inspector", "project_management_consultant", "consultant", "administrator"})
FINANCIAL_ROLES = frozenset({"finance_head", "finance_officer", "financial_consultant", "finance_partner", "administrator"})
FINAL_APPROVER_ROLES = frozenset({"final_approver", "buyer", "administrator"})
PROCUREMENT_ROLES = frozenset({"procurement_officer", "buyer", "administrator"})
MANUFACTURER_ROLES = frozenset({"vendor", "manufacturer"})
OPS_ROLES = frozenset({"administrator", "auditor", "security_officer"})

STAGE_TO_PERMISSION = {
    "TECHNICAL_REVIEW": "indent.approve_technical",
    "FINANCIAL_REVIEW": "indent.approve_financial",
    "FINAL_APPROVAL": "indent.approve_final",
}

STAGE_TO_ROLE_LABEL = {
    "TECHNICAL_REVIEW": "Technical Head",
    "FINANCIAL_REVIEW": "Finance Head",
    "FINAL_APPROVAL": "Final Approver",
    "APPROVED": "Procurement Officer",
    "RFQ_CREATED": "Manufacturer / Procurement",
}


def get_user_permissions(user: dict[str, Any]) -> set[str]:
    roles = user_roles(user)
    perms: set[str] = set()
    for role in roles:
        perms |= ROLE_INDENT_PERMISSIONS.get(role, set())
    for explicit in user.get("permissions", []) or []:
        if str(explicit).startswith("indent."):
            perms.add(str(explicit))
    return perms


def has_indent_permission(user: dict[str, Any], permission: str) -> bool:
    return is_admin(user) or permission in get_user_permissions(user)


def primary_dashboard_key(user: dict[str, Any]) -> str:
    """Resolve the best default role-specific dashboard for the authenticated user."""
    roles = user_roles(user)
    if "administrator" in roles or "auditor" in roles or "security_officer" in roles:
        return "platform-operations"
    if roles & {"technical_head", "engineering_consultant", "quality_inspector", "project_management_consultant", "consultant"}:
        return "technical-head"
    if roles & {"finance_head", "finance_officer", "financial_consultant", "finance_partner"}:
        return "finance-head"
    if "procurement_officer" in roles:
        return "procurement-officer"
    if "final_approver" in roles:
        return "final-approver"
    if roles & MANUFACTURER_ROLES:
        return "manufacturer"
    return "indent-creator"


def is_manufacturer_only(user: dict[str, Any]) -> bool:
    roles = user_roles(user)
    return bool(roles & MANUFACTURER_ROLES) and not is_admin(user) and not (roles & {"buyer", "procurement_officer", "finance_officer", "auditor"})


def compute_indent_visibility(
    user: dict[str, Any],
    indent: dict[str, Any],
    approvals: list[dict[str, Any]],
    rfqs: list[dict[str, Any]],
    *,
    allow_self_approval: bool = False,
) -> dict[str, Any]:
    """Compute exact permissions, visible tabs, allowed actions, and confidentiality flags."""
    perms = get_user_permissions(user)
    roles = user_roles(user)
    uid = str(user["_id"])
    pub_uid = str(user.get("user_id", ""))
    principal_id = str(user.get("company_id") or user["_id"])

    is_owner = indent.get("principal_id") == principal_id or indent.get("owner_id") == uid
    is_creator = indent.get("owner_id") == uid or indent.get("created_by_user_id") == pub_uid
    mfg_only = is_manufacturer_only(user)

    vendor_ids = {v for v in (user.get("company_id"), pub_uid) if v}
    invited_to_rfq = any(
        r.get("status") == "open" or any(inv.get("vendor_id") in vendor_ids for inv in (r.get("invitations") or []))
        for r in rfqs
    )

    assigned_pending = [
        ap
        for ap in approvals
        if ap.get("decision") == "PENDING"
        and (
            ap.get("approver_user_id") == pub_uid
            or ap.get("approver_id") == uid
            or (not ap.get("approver_user_id") and bool(set(ap.get("assigned_role_group") or []) & roles))
        )
    ]
    assigned_ever = any(
        ap.get("approver_user_id") == pub_uid or ap.get("approver_id") == uid
        for ap in approvals
    )
    status = str(indent.get("status", "DRAFT"))

    # Who can see this indent?
    can_view = False
    if is_admin(user) or "auditor" in roles:
        can_view = True
    elif is_owner:
        can_view = True
    elif assigned_ever:
        can_view = True
    elif mfg_only:
        can_view = invited_to_rfq
    elif status != "DRAFT":
        if (roles & TECHNICAL_ROLES) and (status in {"SUBMITTED", "TECHNICAL_REVIEW", "FINANCIAL_REVIEW", "FINAL_APPROVAL", "APPROVED", "RETURNED", "REJECTED", "RFQ_CREATED"}):
            can_view = True
        elif (roles & FINANCIAL_ROLES) and (status in {"FINANCIAL_REVIEW", "FINAL_APPROVAL", "APPROVED", "RETURNED", "REJECTED", "RFQ_CREATED", "ON_HOLD"}):
            can_view = True
        elif (roles & PROCUREMENT_ROLES) and status in {"APPROVED", "RFQ_CREATED"}:
            can_view = True
        elif "security_officer" in roles:
            can_view = True

    # Determine active approvable stage for this user
    active_approval = None
    if not mfg_only and "facilitation_centre" not in roles and status in {"SUBMITTED", "TECHNICAL_REVIEW", "FINANCIAL_REVIEW", "FINAL_APPROVAL"}:
        for ap in sorted(assigned_pending, key=lambda x: int(x.get("sequence_order", 1))):
            if is_creator and not is_admin(user) and not allow_self_approval:
                continue
            stage_perm = STAGE_TO_PERMISSION.get(ap["stage"], "")
            if is_admin(user) or stage_perm in perms or ap.get("approver_user_id") == pub_uid:
                # For sequential/hybrid ensure no earlier pending required stage blocks
                wf = ap.get("workflow_mode") or indent.get("workflow_mode", "sequential")
                if wf in {"sequential", "hybrid"}:
                    earlier_open = any(
                        other.get("revision", 1) == ap.get("revision", 1)
                        and other.get("required", True)
                        and int(other.get("sequence_order", 1)) < int(ap.get("sequence_order", 1))
                        and other.get("decision") != "APPROVED"
                        for other in approvals
                    )
                    if earlier_open:
                        continue
                active_approval = ap
                break

    # Actions strictly computed server-side
    actions: list[str] = []
    if is_owner or is_admin(user):
        if status in {"DRAFT", "RETURNED"}:
            if "indent.edit_draft" in perms or "indent.edit_returned" in perms:
                actions.append("edit")
                actions.append("manage_boq")
                actions.append("upload_documents")
            if "indent.submit" in perms:
                actions.append("submit")
        if status == "DRAFT" and (is_owner or is_admin(user)):
            actions.append("delete")
        if status in {"DRAFT", "SUBMITTED", "TECHNICAL_REVIEW", "FINANCIAL_REVIEW", "FINAL_APPROVAL", "RETURNED", "ON_HOLD"} and "indent.cancel" in perms:
            actions.append("cancel")
        if status not in {"APPROVED", "RFQ_CREATED", "CANCELLED", "REJECTED"} and "indent.assign_approver" in perms:
            actions.append("assign_approver")
        if status == "APPROVED" and "indent.generate_rfq" in perms:
            actions.append("generate_rfq")

    if active_approval is not None:
        actions.extend(["approve", "reject", "return"])

    if status in {"SUBMITTED", "TECHNICAL_REVIEW", "FINANCIAL_REVIEW", "FINAL_APPROVAL"} and (is_admin(user) or (is_owner and "buyer" in roles) or "finance_officer" in roles):
        actions.append("hold")
    if status == "ON_HOLD" and (is_admin(user) or is_owner):
        actions.append("resume")

    # Also allow procurement officers to generate RFQ on approved indents
    if status == "APPROVED" and "indent.generate_rfq" in perms and "generate_rfq" not in actions:
        actions.append("generate_rfq")

    # Manufacturer actions
    if mfg_only and invited_to_rfq:
        actions.extend(["view_rfq", "submit_quotation"])

    # Visible tabs (backend enforces stripping too!)
    if mfg_only:
        visible_tabs = ["overview", "boq", "documents", "rfqs", "manufacturing"]
    else:
        visible_tabs = ["overview"]
        if "indent.view_boq" in perms or is_owner:
            visible_tabs.append("boq")
        if "indent.view_documents" in perms or is_owner:
            visible_tabs.append("documents")
        if "indent.view_approval_history" in perms or is_owner or assigned_ever:
            visible_tabs.append("approvals")
        if "indent.view_audit_history" in perms or is_owner:
            visible_tabs.append("timeline")
        if "indent.view_rfq" in perms or is_owner or len(rfqs) > 0:
            visible_tabs.append("rfqs")
        if "indent.view_manufacturing_progress" in perms or "indent.view_quality_reports" in perms or is_owner:
            visible_tabs.append("manufacturing")

    return {
        "can_view": can_view,
        "role_view": "manufacturer" if mfg_only else primary_dashboard_key(user),
        "permissions": sorted(perms),
        "allowed_actions": sorted(set(actions)),
        "visible_tabs": visible_tabs,
        "pending_approval_id": active_approval.get("approval_id") if active_approval else None,
        "pending_stage": active_approval.get("stage") if active_approval else None,
        "hide_internal_remarks": mfg_only,
        "hide_confidential_financials": mfg_only,
        "is_owner": is_owner,
        "is_creator": is_creator,
    }
