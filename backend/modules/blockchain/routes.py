"""Blockchain APIs — Hyperledger Fabric (/api/v1/blockchain).

Off-chain SHA-256 document hash registration and verification work against MongoDB.
Live Hyperledger Fabric network submission honestly returns 503 until peers are configured.
"""

from __future__ import annotations

import hashlib

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from backend.core.helpers import append_audit_event, new_id, serialize_doc, serialize_docs, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.utils.responses import success

router = APIRouter()


class DocumentHashCreate(BaseModel):
    entity_type: str = Field(min_length=2, max_length=60)
    entity_id: str = Field(min_length=2, max_length=100)
    sha256_hash: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    description: str = Field(default="", max_length=500)


class VerifyHashPayload(BaseModel):
    entity_id: str = Field(min_length=2, max_length=100)
    sha256_hash: str = Field(pattern=r"^[a-fA-F0-9]{64}$")


class FabricTxCreate(BaseModel):
    asset_id: str = Field(min_length=2, max_length=100)
    event_type: str = Field(min_length=2, max_length=80)
    payload_hash: str = Field(pattern=r"^[a-fA-F0-9]{64}$")


@router.get("/network/status")
async def network_status(request: Request, user=Depends(get_current_user)):
    return success(request, {"network": "hyperledger_fabric", "status": "not_configured", "offchain_hash_registry": "available"})


@router.get("/channels")
async def channels(request: Request, user=Depends(get_current_user)):
    return success(request, [], {"note": "No Hyperledger Fabric channels configured"})


@router.post("/documents/hash", status_code=status.HTTP_201_CREATED)
async def register_document_hash(payload: DocumentHashCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    hid = new_id("HSH")
    doc = {
        **payload.model_dump(),
        "sha256_hash": payload.sha256_hash.lower(),
        "hash_id": hid,
        "registered_by": user["user_id"],
        "fabric_status": "not_anchored_provider_required",
        "created_at": utc_now(),
    }
    await db.document_hashes.insert_one(doc)
    await append_audit_event(db, action="blockchain.document_hash.registered", actor=user, entity_type=payload.entity_type, entity_id=payload.entity_id, details={"hash_id": hid})
    return success(request, {"document_hash": serialize_doc(doc)})


@router.post("/events/verify")
async def verify_event(payload: VerifyHashPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    match = await db.document_hashes.find_one({"entity_id": payload.entity_id, "sha256_hash": payload.sha256_hash.lower()})
    return success(request, {"verified_offchain": match is not None, "fabric_anchored": False, "record": serialize_doc(match)})


@router.post("/transactions", status_code=status.HTTP_202_ACCEPTED)
async def submit_transaction(payload: FabricTxCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    tx_id = new_id("FTX")
    doc = {**payload.model_dump(), "tx_id": tx_id, "submitted_by": user["user_id"], "status": "provider_required", "created_at": utc_now()}
    await db.fabric_transactions.insert_one(doc)
    raise HTTPException(status_code=503, detail=f"Hyperledger Fabric peer network is not configured (recorded pending reference {tx_id})")


@router.get("/transactions/{tx_id}")
async def get_transaction(tx_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.fabric_transactions.find_one({"tx_id": tx_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Fabric transaction reference not found")
    return success(request, {"transaction": serialize_doc(doc)})


@router.get("/transactions/{tx_id}/status")
async def transaction_status(tx_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.fabric_transactions.find_one({"tx_id": tx_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Fabric transaction reference not found")
    return success(request, {"tx_id": tx_id, "status": doc.get("status")})


@router.get("/assets/{asset_id}/history")
async def asset_history(asset_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    hashes = await db.document_hashes.find({"entity_id": asset_id}, {"_id": 0}).sort("created_at", -1).limit(100).to_list(length=100)
    txs = await db.fabric_transactions.find({"asset_id": asset_id}, {"_id": 0}).sort("created_at", -1).limit(100).to_list(length=100)
    return success(request, {"asset_id": asset_id, "document_hashes": serialize_docs(hashes), "fabric_transactions": serialize_docs(txs)})
