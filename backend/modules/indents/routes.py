"""FastAPI REST endpoints for Principal Indent Management (/api/v1/indents & /api/v1/approvals/my-pending)."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse

from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.modules.indents import service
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

router = APIRouter()


# ─── Dashboard & Approver Lookup ─────────────────────────────────────────────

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


# ─── Indent CRUD & Lifecycle ─────────────────────────────────────────────────

@router.post(
    "/indents",
    status_code=status.HTTP_201_CREATED,
    summary="Raise a new Principal indent (starts in DRAFT status)",
    responses={403: {"description": "Role not permitted to raise indents"}},
)
async def create_indent(payload: IndentCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    indent = await service.create_indent(db, payload, user)
    return success(request, {"indent": indent})


@router.get("/indents", summary="List indents visible to the authenticated Principal or approver")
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
    rows, total = await service.list_indents(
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


@router.get("/indents/{indent_id}", summary="Get complete indent details including BOQ, documents, approvals, timeline and RFQs")
async def get_indent(indent_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.get_indent_detail(db, indent_id, user))


@router.patch(
    "/indents/{indent_id}",
    summary="Update a DRAFT or RETURNED indent",
    responses={409: {"description": "Indent is not editable in its current status"}},
)
async def update_indent(indent_id: str, payload: IndentUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {"indent": await service.update_indent(db, indent_id, payload, user)})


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
    summary="Submit a validated DRAFT or RETURNED indent into the approval workflow",
    responses={409: {"description": "Already submitted or invalid transition"}, 422: {"description": "Validation failed"}},
)
async def submit_indent(indent_id: str, request: Request, payload: IndentSubmitPayload | None = None, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.submit_indent(db, indent_id, payload or IndentSubmitPayload(), user))


@router.post("/indents/{indent_id}/cancel", summary="Cancel an indent prior to RFQ issuance")
async def cancel_indent(indent_id: str, request: Request, payload: IndentReasonPayload | None = None, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {"indent": await service.cancel_indent(db, indent_id, payload or IndentReasonPayload(), user)})


@router.post("/indents/{indent_id}/hold", summary="Place an active review indent on hold")
async def hold_indent(indent_id: str, request: Request, payload: IndentReasonPayload | None = None, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {"indent": await service.hold_indent(db, indent_id, payload or IndentReasonPayload(), user)})


@router.post("/indents/{indent_id}/resume", summary="Resume an ON_HOLD indent")
async def resume_indent(indent_id: str, request: Request, payload: IndentReasonPayload | None = None, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {"indent": await service.resume_indent(db, indent_id, payload or IndentReasonPayload(), user)})


@router.get("/indents/{indent_id}/timeline", summary="Get auditable activity timeline for an indent")
async def indent_timeline(indent_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.get_timeline(db, indent_id, user))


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
    indent = await service.get_indent_or_404(db, indent_id)
    await service.assert_indent_access(db, indent, user)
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


# ─── Approval Workflow ───────────────────────────────────────────────────────

@router.post("/indents/{indent_id}/approvals/assign", status_code=status.HTTP_201_CREATED, summary="Configure sequential, parallel or hybrid approvers for an indent")
async def assign_approvers(indent_id: str, payload: AssignApproversPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.assign_approvers(db, indent_id, payload, user))


@router.get("/indents/{indent_id}/approvals", summary="Get full immutable approval history for an indent")
async def list_approvals(indent_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.list_indent_approvals(db, indent_id, user))


@router.post("/indents/{indent_id}/approvals/{approval_id}/approve", summary="Approve an assigned indent approval stage")
async def approve_stage(indent_id: str, approval_id: str, request: Request, payload: ApprovalDecisionPayload | None = None, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.decide_approval(db, indent_id, approval_id, "APPROVED", payload or ApprovalDecisionPayload(), user))


@router.post("/indents/{indent_id}/approvals/{approval_id}/reject", summary="Reject an assigned indent approval stage (remarks required)")
async def reject_stage(indent_id: str, approval_id: str, payload: ApprovalDecisionPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.decide_approval(db, indent_id, approval_id, "REJECTED", payload, user))


@router.post("/indents/{indent_id}/approvals/{approval_id}/return", summary="Return an indent for correction (remarks required)")
async def return_stage(indent_id: str, approval_id: str, payload: ApprovalDecisionPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.decide_approval(db, indent_id, approval_id, "RETURNED", payload, user))


# ─── RFQ & AI Matching Integration ───────────────────────────────────────────

@router.post(
    "/indents/{indent_id}/rfqs",
    status_code=status.HTTP_201_CREATED,
    summary="Generate an RFQ and run AI manufacturer matching from an APPROVED indent",
    responses={409: {"description": "Indent not approved or duplicate RFQ"}},
)
async def generate_rfq(indent_id: str, request: Request, payload: GenerateRfqPayload | None = None, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.generate_rfq_from_indent(db, indent_id, payload or GenerateRfqPayload(), user))


@router.get("/indents/{indent_id}/rfqs", summary="List RFQs generated from this indent")
async def list_rfqs(indent_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.list_indent_rfqs(db, indent_id, user))
