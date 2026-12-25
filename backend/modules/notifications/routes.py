"""Module 22: Notifications (/api/v1/notifications)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from pymongo import ReturnDocument

from backend.core.helpers import new_id, paginate_collection, serialize_doc, serialize_docs, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.middleware.permissions import require_roles
from backend.utils.responses import success

router = APIRouter()


class SendNotificationPayload(BaseModel):
    recipient_id: str = Field(min_length=2, max_length=100)
    title: str = Field(min_length=2, max_length=160)
    message: str = Field(min_length=2, max_length=2000)
    channel: Literal["in_app", "email", "sms", "push", "whatsapp"] = "in_app"
    category: str = Field(default="general", max_length=60)


class BulkNotificationPayload(BaseModel):
    recipient_ids: list[str] = Field(min_length=1, max_length=200)
    title: str = Field(min_length=2, max_length=160)
    message: str = Field(min_length=2, max_length=2000)
    channel: Literal["in_app", "email", "sms", "push", "whatsapp"] = "in_app"


class PreferencesPayload(BaseModel):
    email: bool = True
    sms: bool = False
    push: bool = False
    whatsapp: bool = False
    in_app: bool = True


class TemplatePayload(BaseModel):
    code: str = Field(min_length=2, max_length=80)
    channel: Literal["in_app", "email", "sms", "push", "whatsapp"] = "in_app"
    subject: str = Field(min_length=2, max_length=160)
    body: str = Field(min_length=2, max_length=4000)


@router.post("/send", status_code=status.HTTP_201_CREATED)
async def send_notification(payload: SendNotificationPayload, request: Request, db=Depends(get_db), user=Depends(require_roles("administrator", "buyer", "project_management_consultant"))):
    delivery = "delivered" if payload.channel == "in_app" else "provider_required"
    doc = {
        **payload.model_dump(),
        "notification_id": new_id("NTF"),
        "sent_by": user["user_id"],
        "read": False,
        "delivery_status": delivery,
        "created_at": utc_now(),
    }
    await db.notifications.insert_one(doc)
    return success(request, {"notification": serialize_doc(doc)})


@router.get("")
async def list_notifications(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(get_current_user)):
    query = {"$or": [{"recipient_id": str(user["_id"])}, {"recipient_id": user["user_id"]}]}
    rows, total = await paginate_collection(db.notifications, query, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.get("/preferences")
async def get_preferences(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    prefs = user.get("notification_preferences") or {"email": True, "sms": False, "push": False, "whatsapp": False, "in_app": True}
    return success(request, prefs)


@router.patch("/preferences")
async def update_preferences(payload: PreferencesPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    await db.users.update_one({"_id": user["_id"]}, {"$set": {"notification_preferences": payload.model_dump(), "updated_at": utc_now()}})
    return success(request, payload.model_dump())


@router.post("/templates", status_code=status.HTTP_201_CREATED)
async def create_template(payload: TemplatePayload, request: Request, db=Depends(get_db), user=Depends(require_roles("administrator"))):
    doc = {**payload.model_dump(), "template_id": new_id("TPL"), "created_at": utc_now()}
    await db.notification_templates.insert_one(doc)
    return success(request, {"template": serialize_doc(doc)})


@router.get("/templates")
async def list_templates(request: Request, db=Depends(get_db), user=Depends(require_roles("administrator"))):
    rows = await db.notification_templates.find({}, {"_id": 0}).sort("created_at", -1).limit(100).to_list(length=100)
    return success(request, serialize_docs(rows))


@router.post("/bulk", status_code=status.HTTP_201_CREATED)
async def send_bulk(payload: BulkNotificationPayload, request: Request, db=Depends(get_db), user=Depends(require_roles("administrator"))):
    now = utc_now()
    delivery = "delivered" if payload.channel == "in_app" else "provider_required"
    docs = [
        {"notification_id": new_id("NTF"), "recipient_id": rid, "title": payload.title, "message": payload.message, "channel": payload.channel, "read": False, "delivery_status": delivery, "created_at": now}
        for rid in payload.recipient_ids
    ]
    await db.notifications.insert_many(docs)
    return success(request, {"sent_count": len(docs), "delivery_status": delivery})


@router.get("/{notification_id}")
async def get_notification(notification_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.notifications.find_one({"notification_id": notification_id})
    if doc is None or doc.get("recipient_id") not in {str(user["_id"]), user["user_id"]}:
        raise HTTPException(status_code=404, detail="Notification not found")
    return success(request, {"notification": serialize_doc(doc)})


@router.patch("/{notification_id}/read")
async def mark_read(notification_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    updated = await db.notifications.find_one_and_update(
        {"notification_id": notification_id, "recipient_id": {"$in": [str(user["_id"]), user["user_id"]]}},
        {"$set": {"read": True, "read_at": utc_now()}},
        return_document=ReturnDocument.AFTER,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    return success(request, {"notification": serialize_doc(updated)})
