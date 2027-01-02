"""FastAPI REST & WebSocket endpoints for Shared Principal Indent Management."""

from __future__ import annotations

from pathlib import Path

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from fastapi.responses import FileResponse
from jose import JWTError, jwt

from backend.config import settings
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.modules.indents import service, sync_service
from backend.modules.indents.events import indent_ws_hub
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
from backend.utils.responses import success
from backend.utils.security import get_jwt_secret

router = APIRouter()


def _decision_event_name(stage: str | None, decision: str) -> str:
    if decision == "RETURNED":
        return "indent.returned"
    if stage == "TECHNICAL_REVIEW":
        return "indent.technical_approved" if decision == "APPROVED" else "indent.technical_rejected"
    if stage == "FINANCIAL_REVIEW":
        return "indent.financial_approved" if decision == "APPROVED" else "indent.financial_rejected"
    if stage == "FINAL_APPROVAL":
        return "indent.final_approved" if decision == "APPROVED" else "indent.rejected"
    return "indent.final_approved" if decision == "APPROVED" else "indent.rejected"


# ─── Real-Time WebSocket (Authorised Broadcasts Only) ────────────────────────

@router.websocket("/ws/indents")
async def indent_events_ws(websocket: WebSocket):
    db = getattr(websocket.app.state, "db", None)
    token = websocket.cookies.get("attha_access") or websocket.query_params.get("token")
    if not db or not token:
        await websocket.close(code=1008)
        return
    try:
        claims = jwt.decode(
            token,
            get_jwt_secret(),
            algorithms=["HS256"],
            issuer=settings.jwt_issuer,
            options={"require_exp": True, "require_iss": True},
        )
        if claims.get("type") != "access":
            raise JWTError("Unexpected token type")
        user = await db.users.find_one({"_id": ObjectId(claims["sub"])})
        if not user or user.get("account_status") == "suspended":
            await websocket.close(code=1008)
            return
    except Exception:
        await websocket.close(code=1008)
        return

    conn = await indent_ws_hub.connect(websocket, user)
    try:
        while True:
            # Keep socket alive; respond to lightweight ping frames
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        indent_ws_hub.disconnect(conn)
    except Exception:
        indent_ws_hub.disconnect(conn)


# ─── Role-Specific Dashboards & Lookup ───────────────────────────────────────

@router.get("/dashboard/{role_dashboard}", summary="Live role-specific dashboard over the single authoritative indent record")
async def role_dashboard(role_dashboard: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await sync_service.get_role_dashboard(db, role_dashboard, user))


@router.get("/indents/summary", summary="Indent dashboard summary KPIs and charts")
async def indent_summary(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.get_dashboard_summary(db, user))


@router.get("/indents/approvers", summary="List active users eligible for approval assignment")
async def list_approvers(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.list_eligible_approvers(db))


@router.get("/approvals/my-pending", summary="List pending indent approvals assigned to the signed-in user")
async def my_pending_approvals(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    rows = await service.list_my_pending_approvals(db, user)
    return success(request, rows, {"total": len(rows)})


# ─── Shared Indent CRUD & Lifecycle ──────────────────────────────────────────

@router.post(
    "/indents",
    status_code=status.HTTP_201_CREATED,
    summary="Raise a new Principal indent (starts in DRAFT status)",
    responses={403: {"description": "Role not permitted to raise indents"}},
)
async def create_indent(payload: IndentCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    indent = await service.create_indent(db, payload, user)
    await sync_service.broadcast_indent_event(db, "indent.created", indent["indent_id"], user)
    return success(request, {"indent": indent})


@router.get("/indents", summary="List shared indents visible to the authenticated role and stage")
async def list_indents(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    indent_status: str | None = Query(default=None, alias="status"),
    priority: str | None = Query(default=None),
    category: str | None = Query(default=None),
    search: str | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc"),
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    rows, total = await sync_service.get_shared_indent_list(
        db,
        user,
        page=page,
        limit=limit,
        status_filter=indent_status,
        priority=priority,
        category=category,
        search=search,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.get("/indents/{indent_id}", summary="Get shared indent detail filtered by caller permissions and confidentiality")
async def get_indent(indent_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await sync_service.get_shared_indent_detail(db, indent_id, user))


@router.get("/indents/{indent_id}/visibility", summary="Inspect caller's computed permissions, visible tabs, and allowed actions")
async def indent_visibility(indent_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await sync_service.get_shared_indent_visibility(db, indent_id, user))


@router.patch(
    "/indents/{indent_id}",
    summary="Update a DRAFT or RETURNED indent",
    responses={409: {"description": "Indent is not editable in its current status"}},
)
async def update_indent(indent_id: str, payload: IndentUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    updated = await service.update_indent(db, indent_id, payload, user)
    await sync_service.sync_indent_pointer_fields(db, updated["indent_id"])
    return success(request, {"indent": updated})


@router.delete(
    "/indents/{indent_id}",
    summary="Delete a DRAFT indent",
    responses={409: {"description": "Only DRAFT indents can be deleted"}},
)
async def delete_indent(indent_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.delete_indent(db, indent_id, user))


@router.post("/indents/{indent_id}/validate", summary="Validate indent completeness before submission")
async def validate_indent(indent_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.validate_indent(db, indent_id, user))


@router.post(
    "/indents/{indent_id}/submit",
    summary="Submit a validated DRAFT or RETURNED indent into the shared approval workflow",
    responses={409: {"description": "Already submitted or invalid transition"}, 422: {"description": "Validation failed"}},
)
async def submit_indent(indent_id: str, request: Request, payload: IndentSubmitPayload | None = None, db=Depends(get_db), user=Depends(get_current_user)):
    res = await service.submit_indent(db, indent_id, payload or IndentSubmitPayload(), user)
    await sync_service.broadcast_indent_event(db, "indent.submitted", res["indent"]["indent_id"], user)
    return success(request, res)


@router.post("/indents/{indent_id}/cancel", summary="Cancel an indent prior to RFQ issuance")
async def cancel_indent(indent_id: str, request: Request, payload: IndentReasonPayload | None = None, db=Depends(get_db), user=Depends(get_current_user)):
    res = await service.cancel_indent(db, indent_id, payload or IndentReasonPayload(), user)
    await sync_service.broadcast_indent_event(db, "indent.cancelled", res["indent_id"], user, remarks=(payload.reason if payload else None))
    return success(request, {"indent": res})


@router.post("/indents/{indent_id}/hold", summary="Place an active review indent on hold")
async def hold_indent(indent_id: str, request: Request, payload: IndentReasonPayload | None = None, db=Depends(get_db), user=Depends(get_current_user)):
    res = await service.hold_indent(db, indent_id, payload or IndentReasonPayload(), user)
    await sync_service.sync_indent_pointer_fields(db, res["indent_id"])
    return success(request, {"indent": res})


@router.post("/indents/{indent_id}/resume", summary="Resume an ON_HOLD indent")
async def resume_indent(indent_id: str, request: Request, payload: IndentReasonPayload | None = None, db=Depends(get_db), user=Depends(get_current_user)):
    res = await service.resume_indent(db, indent_id, payload or IndentReasonPayload(), user)
    await sync_service.sync_indent_pointer_fields(db, res["indent_id"])
    return success(request, {"indent": res})


@router.get("/indents/{indent_id}/timeline", summary="Get auditable activity timeline for an indent")
async def indent_timeline(indent_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    vis = await sync_service.get_shared_indent_visibility(db, indent_id, user)
    if not vis["can_view"] or "timeline" not in vis["visible_tabs"]:
        raise HTTPException(status_code=403, detail="You do not have permission to view this indent timeline.")
    return success(request, await service.get_timeline(db, indent_id, user))


@router.get("/indents/{indent_id}/approval-history", summary="Get immutable approval history (hidden from manufacturers)")
async def indent_approval_history(indent_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    vis = await sync_service.get_shared_indent_visibility(db, indent_id, user)
    if not vis["can_view"] or "approvals" not in vis["visible_tabs"]:
        raise HTTPException(status_code=403, detail="You do not have permission to view internal approval history.")
    return success(request, await service.list_indent_approvals(db, indent_id, user))


# ─── BOQ Items ───────────────────────────────────────────────────────────────

@router.post("/indents/{indent_id}/items", status_code=status.HTTP_201_CREATED, summary="Add a BOQ line item to an indent")
async def add_item(indent_id: str, payload: IndentItemCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.add_boq_item(db, indent_id, payload, user))


@router.get("/indents/{indent_id}/items", summary="List BOQ items for an indent")
async def list_items(indent_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.list_boq_items(db, indent_id, user))


@router.patch("/indents/{indent_id}/items/{item_id}", summary="Update a BOQ line item")
async def update_item(indent_id: str, item_id: str, payload: IndentItemUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.update_boq_item(db, indent_id, item_id, payload, user))


@router.delete("/indents/{indent_id}/items/{item_id}", summary="Delete a BOQ line item")
async def delete_item(indent_id: str, item_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.delete_boq_item(db, indent_id, item_id, user))


# ─── Document Management ─────────────────────────────────────────────────────

@router.post("/indents/{indent_id}/documents/upload-url", summary="Generate a short-lived upload token and target URL")
async def document_upload_url(indent_id: str, payload: DocumentUploadUrlRequest, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.request_upload_url(db, indent_id, payload, user))


@router.post("/indents/{indent_id}/documents", status_code=status.HTTP_201_CREATED, summary="Upload a technical document (multipart file or JSON metadata)")
async def upload_or_register_document(
    indent_id: str,
    request: Request,
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    content_type = (request.headers.get("content-type") or "").lower()
    if "multipart/form-data" in content_type:
        form = await request.form()
        uploaded = form.get("file")
        if uploaded is None or not hasattr(uploaded, "read"):
            raise HTTPException(status_code=422, detail="A file upload field named 'file' is required.")
        cat_raw = str(form.get("category") or "engineering_drawing")
        desc = str(form.get("description") or "")
        allowed_cats = {"engineering_drawing", "boq_sheet", "technical_specification", "quality_standard", "reference_image", "other"}
        category: DocumentCategory = cat_raw if cat_raw in allowed_cats else "other"  # type: ignore[assignment]
        doc = await service.upload_indent_document_file(db, indent_id, uploaded, category, desc, user)
        return success(request, {"document": doc})

    body = await request.json()
    payload = DocumentMetadataCreate.model_validate(body)
    doc = await service.register_indent_document_metadata(db, indent_id, payload, user)
    return success(request, {"document": doc})


@router.get("/indents/{indent_id}/documents", summary="List documents attached to an indent")
async def list_documents(indent_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.list_indent_documents(db, indent_id, user))


@router.get("/indents/{indent_id}/documents/{document_id}/download-url", summary="Get protected download URL for an indent document")
async def document_download_url(indent_id: str, document_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.get_document_download_url(db, indent_id, document_id, user))


@router.get("/indents/{indent_id}/documents/{document_id}/download", summary="Download an attached indent document securely")
async def download_document(indent_id: str, document_id: str, db=Depends(get_db), user=Depends(get_current_user)):
    vis = await sync_service.get_shared_indent_visibility(db, indent_id, user)
    if not vis["can_view"]:
        raise HTTPException(status_code=403, detail="Not authorized to download this document.")
    indent = await service.get_indent_or_404(db, indent_id)
    drec = await db.indent_documents.find_one({"indent_id": indent["indent_id"], "document_id": document_id})
    if drec is None or not drec.get("stored_path"):
        raise HTTPException(status_code=404, detail="Stored document file not found")
    path = Path(drec["stored_path"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="Document file is unavailable on server")
    return FileResponse(path, filename=drec["file_name"], media_type=drec.get("content_type") or "application/octet-stream")


@router.delete("/indents/{indent_id}/documents/{document_id}", summary="Remove a document from a DRAFT or RETURNED indent")
async def delete_document(indent_id: str, document_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.delete_indent_document(db, indent_id, document_id, user))


# ─── Approval Workflow (by stage convenience + by approval_id) ───────────────

@router.post("/indents/{indent_id}/approvals/assign", status_code=status.HTTP_201_CREATED, summary="Configure sequential, parallel or hybrid approvers for an indent")
async def assign_approvers(indent_id: str, payload: AssignApproversPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    rows = await service.assign_approvers(db, indent_id, payload, user)
    await sync_service.sync_indent_pointer_fields(db, indent_id)
    return success(request, rows)


@router.get("/indents/{indent_id}/approvals", summary="Get full immutable approval history for an indent")
async def list_approvals(indent_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    vis = await sync_service.get_shared_indent_visibility(db, indent_id, user)
    if not vis["can_view"] or "approvals" not in vis["visible_tabs"]:
        raise HTTPException(status_code=403, detail="You do not have permission to view internal approval history.")
    return success(request, await service.list_indent_approvals(db, indent_id, user))


@router.post("/indents/{indent_id}/approvals/approve", summary="Approve caller's currently assigned pending approval stage")
async def approve_current(indent_id: str, request: Request, payload: ApprovalDecisionPayload | None = None, db=Depends(get_db), user=Depends(get_current_user)):
    res = await sync_service.decide_current_approval_convenience(db, indent_id, "APPROVED", payload or ApprovalDecisionPayload(), user)
    ev = _decision_event_name(res["approval"].get("stage"), "APPROVED")
    await sync_service.broadcast_indent_event(db, ev, res["indent"]["indent_id"], user, remarks=(payload.remarks if payload else None))
    return success(request, res)


@router.post("/indents/{indent_id}/approvals/reject", summary="Reject caller's currently assigned pending approval stage")
async def reject_current(indent_id: str, payload: ApprovalDecisionPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    res = await sync_service.decide_current_approval_convenience(db, indent_id, "REJECTED", payload, user)
    ev = _decision_event_name(res["approval"].get("stage"), "REJECTED")
    await sync_service.broadcast_indent_event(db, ev, res["indent"]["indent_id"], user, remarks=payload.remarks)
    return success(request, res)


@router.post("/indents/{indent_id}/approvals/return", summary="Return caller's currently assigned indent for correction")
async def return_current(indent_id: str, payload: ApprovalDecisionPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    res = await sync_service.decide_current_approval_convenience(db, indent_id, "RETURNED", payload, user)
    await sync_service.broadcast_indent_event(db, "indent.returned", res["indent"]["indent_id"], user, remarks=payload.remarks)
    return success(request, res)


@router.post("/indents/{indent_id}/approvals/{approval_id}/approve", summary="Approve an assigned indent approval stage")
async def approve_stage(indent_id: str, approval_id: str, request: Request, payload: ApprovalDecisionPayload | None = None, db=Depends(get_db), user=Depends(get_current_user)):
    res = await service.decide_approval(db, indent_id, approval_id, "APPROVED", payload or ApprovalDecisionPayload(), user)
    ev = _decision_event_name(res["approval"].get("stage"), "APPROVED")
    await sync_service.broadcast_indent_event(db, ev, res["indent"]["indent_id"], user, remarks=(payload.remarks if payload else None))
    return success(request, res)


@router.post("/indents/{indent_id}/approvals/{approval_id}/reject", summary="Reject an assigned indent approval stage (remarks required)")
async def reject_stage(indent_id: str, approval_id: str, payload: ApprovalDecisionPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    res = await service.decide_approval(db, indent_id, approval_id, "REJECTED", payload, user)
    ev = _decision_event_name(res["approval"].get("stage"), "REJECTED")
    await sync_service.broadcast_indent_event(db, ev, res["indent"]["indent_id"], user, remarks=payload.remarks)
    return success(request, res)


@router.post("/indents/{indent_id}/approvals/{approval_id}/return", summary="Return an indent for correction (remarks required)")
async def return_stage(indent_id: str, approval_id: str, payload: ApprovalDecisionPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    res = await service.decide_approval(db, indent_id, approval_id, "RETURNED", payload, user)
    await sync_service.broadcast_indent_event(db, "indent.returned", res["indent"]["indent_id"], user, remarks=payload.remarks)
    return success(request, res)


# ─── RFQ & AI Matching Integration ───────────────────────────────────────────

@router.post(
    "/indents/{indent_id}/rfqs",
    status_code=status.HTTP_201_CREATED,
    summary="Generate an RFQ and run AI manufacturer matching from an APPROVED indent",
    responses={409: {"description": "Indent not approved or duplicate RFQ"}},
)
async def generate_rfq(indent_id: str, request: Request, payload: GenerateRfqPayload | None = None, db=Depends(get_db), user=Depends(get_current_user)):
    res = await service.generate_rfq_from_indent(db, indent_id, payload or GenerateRfqPayload(), user)
    # Link rfq_id directly onto the single authoritative indent record
    await db.indents.update_one(
        {"indent_id": res["indent"]["indent_id"]},
        {"$set": {"rfq_id": res["rfq"]["rfq_id"]}},
    )
    invited = [inv["vendor_id"] for inv in (res["rfq"].get("invitations") or []) if inv.get("vendor_id")]
    await sync_service.broadcast_indent_event(
        db,
        "indent.rfq_created",
        res["indent"]["indent_id"],
        user,
        invited_vendor_ids=invited,
    )
    return success(request, res)


@router.get("/indents/{indent_id}/rfqs", summary="List RFQs generated from this indent")
async def list_rfqs(indent_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    vis = await sync_service.get_shared_indent_visibility(db, indent_id, user)
    if not vis["can_view"] or "rfqs" not in vis["visible_tabs"]:
        raise HTTPException(status_code=403, detail="Not authorized to view RFQs for this indent.")
    rows = await service.list_indent_rfqs(db, indent_id, user)
    if vis["hide_internal_remarks"]:
        uid_str = str(user["_id"])
        for r in rows:
            r["responses"] = [resp for resp in (r.get("responses") or []) if resp.get("submitted_by") == uid_str]
            r.pop("estimated_budget_paise", None)
    return success(request, rows)
