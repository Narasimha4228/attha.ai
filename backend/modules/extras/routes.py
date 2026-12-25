"""Legacy-compatible safe endpoints for certifications upload and vendor ratings."""

from __future__ import annotations

from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from pymongo import ReturnDocument

from backend.core.constants import VENDOR_ROLES
from backend.core.helpers import append_audit_event, is_admin, new_id, serialize_doc, serialize_docs, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.middleware.permissions import require_roles
from backend.utils.responses import success

router = APIRouter()
MAX_CERT_BYTES = 10 * 1024 * 1024
ALLOWED_CERT_SUFFIXES = {".pdf", ".jpg", ".jpeg", ".png"}


class VerifyCertPayload(BaseModel):
    decision: Literal["approved", "rejected"]
    comments: str = Field(default="", max_length=1000)


class RatingCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    project_id: str = Field(min_length=2, max_length=100)
    manufacturer_id: str = Field(min_length=2, max_length=100)
    score: int = Field(ge=1, le=5)
    feedback: str = Field(default="", max_length=4000)


def _public_cert(doc: dict) -> dict:
    safe = serialize_doc(doc) or {}
    safe.pop("stored_path", None)
    return safe


@router.post("/certifications", status_code=status.HTTP_201_CREATED)
async def upload_certification(
    request: Request,
    file: UploadFile = File(...),
    title: str = Form(""),
    expiry_date: str = Form(""),
    db=Depends(get_db),
    user=Depends(require_roles(*VENDOR_ROLES, "administrator")),
):
    if not file.filename:
        raise HTTPException(status_code=422, detail="A certificate file is required")
    suffix = Path(file.filename).suffix.lower()
    if suffix not in ALLOWED_CERT_SUFFIXES:
        raise HTTPException(status_code=422, detail="Only PDF, JPG and PNG certificates are accepted")

    # Stream in chunks to avoid unbounded memory reads.
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_CERT_BYTES:
            raise HTTPException(status_code=413, detail="Certificate must be no larger than 10 MB")
        chunks.append(chunk)
    content = b"".join(chunks)

    # Validate magic bytes.
    valid_magic = (
        (suffix == ".pdf" and content.startswith(b"%PDF"))
        or (suffix in {".jpg", ".jpeg"} and content.startswith(b"\xff\xd8\xff"))
        or (suffix == ".png" and content.startswith(b"\x89PNG\r\n\x1a\n"))
    )
    if not valid_magic:
        raise HTTPException(status_code=422, detail="File contents do not match the declared certificate format")

    upload_dir = Path("uploads/certifications")
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid4().hex}{suffix}"
    (upload_dir / stored_name).write_bytes(content)

    cert_id = new_id("CERT")
    record = {
        "record_id": cert_id,
        "owner_id": str(user["_id"]),
        "title": title.strip() or Path(file.filename).name,
        "expiry_date": expiry_date.strip() or None,
        "file_name": Path(file.filename).name,
        "size_bytes": total,
        "stored_path": str(upload_dir / stored_name),
        "verification_status": "pending_verification",
        "created_at": utc_now(),
    }
    await db.certifications.insert_one(record)
    await append_audit_event(db, action="certification.uploaded", actor=user, entity_type="certification", entity_id=cert_id)
    return success(request, {"certification": _public_cert(record)})


@router.get("/certifications")
async def list_certifications(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    query = {} if is_admin(user) else {"owner_id": str(user["_id"])}
    rows = await db.certifications.find(query, {"_id": 0, "stored_path": 0}).sort("created_at", -1).limit(100).to_list(length=100)
    return success(request, serialize_docs(rows))


@router.patch("/certifications/{record_id}/verify")
async def verify_certification(
    record_id: str,
    payload: VerifyCertPayload,
    request: Request,
    db=Depends(get_db),
    user=Depends(require_roles("administrator")),
):
    status_value = "verified" if payload.decision == "approved" else "rejected"
    updated = await db.certifications.find_one_and_update(
        {"record_id": record_id},
        {"$set": {"verification_status": status_value, "verified_by": user["user_id"], "updated_at": utc_now()}},
        return_document=ReturnDocument.AFTER,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Certification not found")
    await append_audit_event(db, action="certification.verified", actor=user, entity_type="certification", entity_id=record_id, details={"status": status_value})
    return success(request, {"certification": _public_cert(updated)})


@router.post("/ratings", status_code=status.HTTP_201_CREATED)
async def create_rating(payload: RatingCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("buyer", "administrator"))):
    project = await db.projects.find_one({"project_id": payload.project_id})
    if project is None:
        raise HTTPException(status_code=404, detail="Referenced project not found")
    if not is_admin(user) and project.get("owner_id") != str(user["_id"]):
        raise HTTPException(status_code=403, detail="Only the project buyer can rate this project's manufacturer")
    record = {
        **payload.model_dump(),
        "record_id": new_id("RAT"),
        "owner_id": str(user["_id"]),
        "rated_by": user["user_id"],
        "created_at": utc_now(),
    }
    await db.ratings.insert_one(record)
    await append_audit_event(db, action="rating.created", actor=user, entity_type="rating", entity_id=record["record_id"])
    return success(request, {"rating": serialize_doc(record)})


@router.get("/ratings")
async def list_ratings(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    query = {} if is_admin(user) or user.get("account_type") == "auditor" else {"$or": [{"owner_id": str(user["_id"])}, {"manufacturer_id": user.get("company_id") or "__none__"}]}
    rows = await db.ratings.find(query, {"_id": 0}).sort("created_at", -1).limit(100).to_list(length=100)
    return success(request, serialize_docs(rows))
