"""Module 16: Document & Knowledge Vault (/api/v1/vaults) & KMS (/api/v1/kms)."""

from __future__ import annotations

import hashlib
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from pymongo import ReturnDocument

from backend.core.constants import ADMIN_ROLES
from backend.core.helpers import append_audit_event, check_owner_or_role, is_admin, new_id, serialize_doc, serialize_value, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.middleware.permissions import require_roles
from backend.utils.responses import success

vaults_router = APIRouter()
kms_router = APIRouter()


class VaultCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=2, max_length=160)
    entity_ref: str = Field(min_length=2, max_length=100)
    description: str = Field(default="", max_length=1000)


class VaultObjectCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    vault_id: str = Field(min_length=2, max_length=100)
    file_name: str = Field(min_length=1, max_length=200)
    mime_type: str = Field(default="application/octet-stream", max_length=120)
    size_bytes: int = Field(default=0, ge=0)
    checksum_sha256: str | None = Field(default=None, max_length=64)
    classification: Literal["public", "internal", "confidential", "restricted"] = "confidential"


class ObjectVersionCreate(BaseModel):
    file_name: str = Field(min_length=1, max_length=200)
    size_bytes: int = Field(default=0, ge=0)
    checksum_sha256: str | None = Field(default=None, max_length=64)
    notes: str = Field(default="", max_length=500)


class AccessGrantCreate(BaseModel):
    user_id: str = Field(min_length=2, max_length=100)
    permission: Literal["read", "download", "version"] = "read"


class AccessRequestCreate(BaseModel):
    reason: str = Field(min_length=5, max_length=1000)


class ClassificationUpdate(BaseModel):
    classification: Literal["public", "internal", "confidential", "restricted"]


class KmsKeyCreate(BaseModel):
    alias: str = Field(min_length=2, max_length=120)
    purpose: str = Field(default="vault_encryption", max_length=120)


@vaults_router.post("/entity-vaults", status_code=status.HTTP_201_CREATED)
async def create_entity_vault(payload: VaultCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    now = utc_now()
    vid = new_id("EVL")
    doc = {**payload.model_dump(), "vault_id": vid, "vault_type": "entity", "owner_id": str(user["_id"]), "storage_backend": "provider_required_s3", "created_at": now}
    await db.entity_vaults.insert_one(doc)
    await append_audit_event(db, action="vault.entity.created", actor=user, entity_type="entity_vault", entity_id=vid)
    return success(request, {"vault": serialize_doc(doc)})


@vaults_router.get("/entity-vaults/{vault_id}")
async def get_entity_vault(vault_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.entity_vaults.find_one({"vault_id": vault_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Entity vault not found")
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "security_officer"))
    return success(request, {"vault": serialize_doc(doc)})


@vaults_router.post("/transaction-vaults", status_code=status.HTTP_201_CREATED)
async def create_tx_vault(payload: VaultCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    now = utc_now()
    vid = new_id("TVL")
    doc = {**payload.model_dump(), "vault_id": vid, "vault_type": "transaction", "owner_id": str(user["_id"]), "storage_backend": "provider_required_s3", "created_at": now}
    await db.transaction_vaults.insert_one(doc)
    await append_audit_event(db, action="vault.transaction.created", actor=user, entity_type="transaction_vault", entity_id=vid)
    return success(request, {"vault": serialize_doc(doc)})


@vaults_router.get("/transaction-vaults/{vault_id}")
async def get_tx_vault(vault_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.transaction_vaults.find_one({"vault_id": vault_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Transaction vault not found")
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "security_officer"))
    return success(request, {"vault": serialize_doc(doc)})


@vaults_router.post("/objects", status_code=status.HTTP_201_CREATED)
async def register_object(payload: VaultObjectCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    now = utc_now()
    oid = new_id("OBJ")
    doc = {
        **payload.model_dump(),
        "object_id": oid,
        "owner_id": str(user["_id"]),
        "current_version": 1,
        "versions": [{"version": 1, "file_name": payload.file_name, "size_bytes": payload.size_bytes, "checksum_sha256": payload.checksum_sha256, "uploaded_by": user["user_id"], "at": now}],
        "access_grants": [],
        "access_requests": [],
        "access_logs": [],
        "storage_status": "metadata_only_s3_not_configured",
        "created_at": now,
        "updated_at": now,
    }
    await db.vault_objects.insert_one(doc)
    await append_audit_event(db, action="vault.object.registered", actor=user, entity_type="vault_object", entity_id=oid)
    return success(request, {"object": serialize_doc(doc)})


async def _get_obj(db, object_id: str) -> dict[str, Any]:
    doc = await db.vault_objects.find_one({"object_id": object_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Vault object not found")
    return doc


def _has_object_access(doc: dict[str, Any], user: dict[str, Any]) -> bool:
    if is_admin(user) or user.get("account_type") == "security_officer":
        return True
    if doc.get("owner_id") == str(user["_id"]):
        return True
    return any(g.get("user_id") == user["user_id"] for g in doc.get("access_grants", []))


@vaults_router.get("/objects/{object_id}")
async def get_object(object_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_obj(db, object_id)
    if not _has_object_access(doc, user):
        raise HTTPException(status_code=403, detail="Access to this vault object is denied")
    await db.vault_objects.update_one({"object_id": object_id}, {"$push": {"access_logs": {"user_id": user["user_id"], "action": "view_metadata", "at": utc_now()}}})
    return success(request, {"object": serialize_doc(doc)})


@vaults_router.post("/objects/{object_id}/versions", status_code=status.HTTP_201_CREATED)
async def add_version(object_id: str, payload: ObjectVersionCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_obj(db, object_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    ver_num = int(doc.get("current_version", 1)) + 1
    entry = {**payload.model_dump(), "version": ver_num, "uploaded_by": user["user_id"], "at": utc_now()}
    updated = await db.vault_objects.find_one_and_update({"object_id": object_id}, {"$set": {"current_version": ver_num, "updated_at": utc_now()}, "$push": {"versions": entry}}, return_document=ReturnDocument.AFTER)
    return success(request, {"object": serialize_doc(updated)})


@vaults_router.get("/objects/{object_id}/versions")
async def list_versions(object_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_obj(db, object_id)
    if not _has_object_access(doc, user):
        raise HTTPException(status_code=403, detail="Access denied")
    return success(request, serialize_value(doc.get("versions", [])))


@vaults_router.post("/objects/{object_id}/access-grants", status_code=status.HTTP_201_CREATED)
async def grant_access(object_id: str, payload: AccessGrantCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_obj(db, object_id)
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "security_officer"))
    grant = {**payload.model_dump(), "grant_id": new_id("GRT", 8), "granted_by": user["user_id"], "granted_at": utc_now()}
    await db.vault_objects.update_one({"object_id": object_id}, {"$push": {"access_grants": grant}})
    await append_audit_event(db, action="vault.access.granted", actor=user, entity_type="vault_object", entity_id=object_id, details={"to": payload.user_id, "permission": payload.permission})
    return success(request, {"grant": serialize_value(grant)})


@vaults_router.delete("/objects/{object_id}/access-grants/{grant_id}")
async def revoke_access(object_id: str, grant_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_obj(db, object_id)
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "security_officer"))
    await db.vault_objects.update_one({"object_id": object_id}, {"$pull": {"access_grants": {"grant_id": grant_id}}})
    await append_audit_event(db, action="vault.access.revoked", actor=user, entity_type="vault_object", entity_id=object_id, details={"grant_id": grant_id})
    return success(request, {"object_id": object_id, "grant_id": grant_id, "revoked": True})


@vaults_router.post("/objects/{object_id}/access-requests", status_code=status.HTTP_201_CREATED)
async def request_access(object_id: str, payload: AccessRequestCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    await _get_obj(db, object_id)
    req = {"request_id": new_id("ACR", 8), "requested_by": user["user_id"], "reason": payload.reason, "status": "pending", "created_at": utc_now()}
    await db.vault_objects.update_one({"object_id": object_id}, {"$push": {"access_requests": req}})
    return success(request, {"request": serialize_value(req)})


@vaults_router.get("/objects/{object_id}/access-logs")
async def access_logs(object_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_obj(db, object_id)
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "security_officer", "auditor"))
    return success(request, serialize_value(doc.get("access_logs", [])))


@vaults_router.post("/objects/{object_id}/download-authorisation")
async def authorize_download(object_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_obj(db, object_id)
    if not _has_object_access(doc, user):
        raise HTTPException(status_code=403, detail="Not authorized to download this document")
    raise HTTPException(status_code=503, detail="Private AWS S3 signed-URL storage provider is not configured")


@vaults_router.post("/objects/{object_id}/classification")
async def set_classification(object_id: str, payload: ClassificationUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_obj(db, object_id)
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "security_officer"))
    updated = await db.vault_objects.find_one_and_update({"object_id": object_id}, {"$set": {"classification": payload.classification, "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    return success(request, {"object": serialize_doc(updated)})


@kms_router.post("/keys", status_code=status.HTTP_201_CREATED)
async def create_kms_key(payload: KmsKeyCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("administrator", "security_officer"))):
    now = utc_now()
    key_id = new_id("KEY")
    # Never generate or expose raw encryption keys in the app database or API response.
    doc = {"key_id": key_id, "alias": payload.alias, "purpose": payload.purpose, "provider": "aws_kms_not_configured", "status": "pending_provider", "created_by": user["user_id"], "created_at": now}
    await db.kms_keys.insert_one(doc)
    await append_audit_event(db, action="kms.key.metadata_created", actor=user, entity_type="kms_key", entity_id=key_id)
    return success(request, {"key": serialize_doc(doc)})


@kms_router.get("/keys/{key_id}")
async def get_kms_key(key_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles("administrator", "security_officer", "auditor"))):
    doc = await db.kms_keys.find_one({"key_id": key_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="KMS key metadata not found")
    return success(request, {"key": serialize_doc(doc)})


@kms_router.post("/keys/{key_id}/rotate")
async def rotate_kms_key(key_id: str, user=Depends(require_roles("administrator", "security_officer"))):
    raise HTTPException(status_code=503, detail="AWS KMS provider is not configured")


@kms_router.post("/encrypt")
async def kms_encrypt(user=Depends(require_roles("administrator", "security_officer"))):
    raise HTTPException(status_code=503, detail="AWS KMS encryption provider is not configured")


@kms_router.post("/decrypt")
async def kms_decrypt(user=Depends(require_roles("administrator", "security_officer"))):
    raise HTTPException(status_code=503, detail="AWS KMS decryption provider is not configured")


@kms_router.get("/keys/{key_id}/audit")
async def kms_audit(key_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles("administrator", "security_officer", "auditor"))):
    rows = await db.audit_events.find({"entity_type": "kms_key", "entity_id": key_id}, {"_id": 0}).sort("sequence", -1).limit(100).to_list(length=100)
    return success(request, serialize_value(rows))
