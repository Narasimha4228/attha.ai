"""External Integration APIs (/api/v1/integrations)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from backend.core.helpers import append_audit_event, new_id, serialize_doc, serialize_docs, utc_now
from backend.database import get_db
from backend.middleware.permissions import require_roles
from backend.utils.responses import success

router = APIRouter()


class ProviderCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    category: str = Field(min_length=2, max_length=60)
    base_url: str = Field(default="", max_length=300)


class WebhookRegister(BaseModel):
    event: str = Field(min_length=2, max_length=100)
    target_url: str = Field(min_length=8, max_length=300)


@router.get("/providers")
async def list_providers(request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator", "security_officer"))):
    rows = await db.integrations.find({}, {"_id": 0}).sort("created_at", -1).limit(100).to_list(length=100)
    return success(request, serialize_docs(rows))


@router.post("/providers", status_code=status.HTTP_201_CREATED)
async def register_provider(payload: ProviderCreate, request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    pid = new_id("INT")
    doc = {**payload.model_dump(), "provider_id": pid, "status": "not_configured", "logs": [], "created_at": utc_now(), "updated_at": utc_now()}
    await db.integrations.insert_one(doc)
    await append_audit_event(db, action="integration.registered", actor=admin, entity_type="integration", entity_id=pid)
    return success(request, {"provider": serialize_doc(doc)})


@router.get("/providers/{provider_id}")
async def get_provider(provider_id: str, request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator", "security_officer"))):
    doc = await db.integrations.find_one({"provider_id": provider_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Integration provider not found")
    return success(request, {"provider": serialize_doc(doc)})


@router.post("/providers/{provider_id}/test")
async def test_provider(provider_id: str, admin=Depends(require_roles("administrator"))):
    raise HTTPException(status_code=503, detail="Live external provider credentials are not configured")


@router.post("/providers/{provider_id}/credentials/rotate")
async def rotate_credentials(provider_id: str, admin=Depends(require_roles("administrator", "security_officer"))):
    raise HTTPException(status_code=503, detail="AWS Secrets Manager credential rotation is not configured")


@router.get("/providers/{provider_id}/logs")
async def provider_logs(provider_id: str, request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator", "security_officer"))):
    doc = await db.integrations.find_one({"provider_id": provider_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Integration provider not found")
    return success(request, doc.get("logs", []))


@router.post("/accounting/sync")
async def accounting_sync(admin=Depends(require_roles("administrator", "finance_officer"))):
    raise HTTPException(status_code=503, detail="Accounting integration provider is not configured")


@router.post("/erp/sync")
async def erp_sync(admin=Depends(require_roles("administrator"))):
    raise HTTPException(status_code=503, detail="Odoo/ERP integration provider is not configured")


@router.post("/webhooks/register", status_code=status.HTTP_201_CREATED)
async def register_webhook(payload: WebhookRegister, request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    wid = new_id("WHK")
    doc = {**payload.model_dump(), "webhook_id": wid, "active": True, "created_at": utc_now()}
    await db.webhooks.insert_one(doc)
    return success(request, {"webhook": serialize_doc(doc)})


@router.delete("/webhooks/{webhook_id}")
async def remove_webhook(webhook_id: str, request: Request, db=Depends(get_db), admin=Depends(require_roles("administrator"))):
    res = await db.webhooks.delete_one({"webhook_id": webhook_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Webhook not found")
    return success(request, {"webhook_id": webhook_id, "deleted": True})
