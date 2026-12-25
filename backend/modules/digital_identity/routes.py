"""Module 21: Digital Signature & Stamping (/api/v1/digital-identity)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from pymongo import ReturnDocument

from backend.core.helpers import append_audit_event, new_id, serialize_doc, serialize_docs, sha256_json, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.middleware.permissions import require_roles
from backend.utils.responses import success

router = APIRouter()


class CertificateRegister(BaseModel):
    subject_name: str = Field(min_length=2, max_length=200)
    issuer: str = Field(min_length=2, max_length=200)
    serial_number: str = Field(min_length=2, max_length=120)
    fingerprint_sha256: str = Field(min_length=16, max_length=128)


class SignatureRequestCreate(BaseModel):
    entity_type: str = Field(min_length=2, max_length=60)
    entity_id: str = Field(min_length=2, max_length=100)
    document_hash_sha256: str = Field(min_length=16, max_length=128)
    signers: list[str] = Field(min_length=1, max_length=20)


class StampCreate(BaseModel):
    entity_type: str = Field(min_length=2, max_length=60)
    entity_id: str = Field(min_length=2, max_length=100)
    event_type: str = Field(min_length=2, max_length=80)
    document_hash: str | None = None


@router.post("/certificates/register", status_code=status.HTTP_201_CREATED)
async def register_certificate(payload: CertificateRegister, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    now = utc_now()
    cid = new_id("CRT")
    doc = {**payload.model_dump(), "certificate_id": cid, "owner_id": str(user["_id"]), "owner_user_id": user["user_id"], "verification_status": "pending_ca_verification", "created_at": now}
    await db.digital_certificates.insert_one(doc)
    await append_audit_event(db, action="certificate.registered", actor=user, entity_type="certificate", entity_id=cid)
    return success(request, {"certificate": serialize_doc(doc)})


@router.get("/certificates/{cert_id}")
async def get_certificate(cert_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.digital_certificates.find_one({"certificate_id": cert_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Certificate not found")
    return success(request, {"certificate": serialize_doc(doc)})


@router.post("/certificates/{cert_id}/verify")
async def verify_certificate(cert_id: str, user=Depends(require_roles("administrator", "security_officer"))):
    raise HTTPException(status_code=503, detail="External CA certificate verification provider is not configured")


@router.post("/signatures/requests", status_code=status.HTTP_201_CREATED)
async def create_signature_request(payload: SignatureRequestCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    now = utc_now()
    rid = new_id("SIG")
    doc = {**payload.model_dump(), "request_id": rid, "owner_id": str(user["_id"]), "status": "pending_provider", "signatures": [], "created_at": now}
    await db.signature_requests.insert_one(doc)
    await append_audit_event(db, action="signature.requested", actor=user, entity_type="signature_request", entity_id=rid)
    return success(request, {"signature_request": serialize_doc(doc)})


@router.get("/signatures/requests/{request_id}")
async def get_signature_request(request_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.signature_requests.find_one({"request_id": request_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Signature request not found")
    return success(request, {"signature_request": serialize_doc(doc)})


@router.post("/signatures/requests/{request_id}/sign")
async def execute_sign(request_id: str, user=Depends(get_current_user)):
    raise HTTPException(status_code=503, detail="Authorized eSign provider is not configured")


@router.post("/signatures/verify")
async def verify_signature(user=Depends(get_current_user)):
    raise HTTPException(status_code=503, detail="External signature verification provider is not configured")


@router.post("/stamps", status_code=status.HTTP_201_CREATED)
async def create_stamp(payload: StampCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    now = utc_now()
    prev = await db.digital_stamps.find_one({"entity_id": payload.entity_id}, sort=[("created_at", -1)])
    prev_hash = prev["stamp_hash"] if prev else "GENESIS"
    stamp_id = new_id("STP")
    body = {
        "stamp_id": stamp_id,
        "entity_type": payload.entity_type,
        "entity_id": payload.entity_id,
        "event_type": payload.event_type,
        "document_hash": payload.document_hash,
        "actor_user_id": user["user_id"],
        "previous_hash": prev_hash,
        "created_at": now.isoformat().replace("+00:00", "Z"),
    }
    stamp_hash = sha256_json(body)
    doc = {**body, "stamp_hash": stamp_hash, "created_at": now}
    await db.digital_stamps.insert_one(doc)
    return success(request, {"stamp": serialize_doc(doc)})


@router.get("/stamps/{stamp_id}")
async def get_stamp(stamp_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.digital_stamps.find_one({"stamp_id": stamp_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Digital stamp not found")
    return success(request, {"stamp": serialize_doc(doc)})


@router.post("/timestamps")
async def obtain_timestamp(user=Depends(get_current_user)):
    raise HTTPException(status_code=503, detail="Trusted RFC-3161 Timestamp Authority provider is not configured")


@router.post("/timestamps/verify")
async def verify_timestamp(user=Depends(get_current_user)):
    raise HTTPException(status_code=503, detail="Trusted RFC-3161 Timestamp Authority provider is not configured")


@router.get("/audit-chain/{entity_id}")
async def entity_audit_chain(entity_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    stamps = await db.digital_stamps.find({"entity_id": entity_id}, {"_id": 0}).sort("created_at", 1).limit(200).to_list(length=200)
    events = await db.audit_events.find({"entity_id": entity_id}, {"_id": 0}).sort("sequence", 1).limit(200).to_list(length=200)
    return success(request, {"entity_id": entity_id, "stamps": serialize_docs(stamps), "audit_events": serialize_docs(events)})
