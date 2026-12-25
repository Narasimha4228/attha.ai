"""Shared serialization, ID generation, pagination, RBAC and hash-chained audit helpers."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from bson import ObjectId
from fastapi import HTTPException

from backend.core.constants import ADMIN_ROLES


def utc_now() -> datetime:
    return datetime.now(UTC)


def new_id(prefix: str, length: int = 12) -> str:
    return f"AT-{prefix}-{uuid4().hex[:length].upper()}"


def user_id_str(user: dict[str, Any]) -> str:
    return str(user["_id"])


def user_roles(user: dict[str, Any]) -> set[str]:
    roles: set[str] = set()
    if user.get("account_type"):
        roles.add(str(user["account_type"]))
    for role in user.get("roles", []) or []:
        roles.add(str(role))
    return roles


def has_any_role(user: dict[str, Any], allowed: tuple[str, ...] | set[str] | frozenset[str]) -> bool:
    return bool(user_roles(user) & set(allowed))


def is_admin(user: dict[str, Any]) -> bool:
    return has_any_role(user, ADMIN_ROLES)


def serialize_value(value: Any) -> Any:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, list):
        return [serialize_value(item) for item in value]
    if isinstance(value, dict):
        return {k: serialize_value(v) for k, v in value.items() if k != "_id"}
    return value


def serialize_doc(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    if doc is None:
        return None
    out: dict[str, Any] = {}
    for key, value in doc.items():
        if key == "_id":
            continue
        out[key] = serialize_value(value)
    return out


def serialize_docs(docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [serialize_doc(doc) for doc in docs if doc is not None]


def check_owner_or_role(
    doc: dict[str, Any],
    user: dict[str, Any],
    *,
    owner_fields: tuple[str, ...] = ("owner_id",),
    allowed_roles: tuple[str, ...] | set[str] = ("administrator",),
    message: str = "You do not have permission to access this resource",
) -> None:
    uid = user_id_str(user)
    pub_uid = user.get("user_id")
    if has_any_role(user, allowed_roles):
        return
    for field in owner_fields:
        val = doc.get(field)
        if val is None:
            continue
        if isinstance(val, list):
            if uid in [str(v) for v in val] or (pub_uid and pub_uid in [str(v) for v in val]):
                return
        elif str(val) == uid or (pub_uid and str(val) == str(pub_uid)):
            return
    raise HTTPException(status_code=403, detail=message)


def sha256_json(payload: dict[str, Any]) -> str:
    canonical = json.dumps(serialize_value(payload), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def append_audit_event(
    db,
    *,
    action: str,
    actor: dict[str, Any] | None,
    entity_type: str,
    entity_id: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Append an immutable hash-chained audit event and mirror to legacy audit collection."""
    now = utc_now()
    latest = await db.audit_events.find_one({}, {"event_hash": 1, "sequence": 1}, sort=[("sequence", -1)])
    prev_hash = latest.get("event_hash", "GENESIS") if latest else "GENESIS"
    sequence = int(latest.get("sequence", 0)) + 1 if latest else 1
    event_id = new_id("EVT")
    body = {
        "event_id": event_id,
        "sequence": sequence,
        "action": action,
        "actor_id": user_id_str(actor) if actor else "system",
        "actor_user_id": actor.get("user_id") if actor else "system",
        "actor_role": actor.get("account_type") if actor else "system",
        "entity_type": entity_type,
        "entity_id": str(entity_id),
        "details": serialize_value(details or {}),
        "previous_hash": prev_hash,
        "created_at": serialize_value(now),
    }
    event_hash = sha256_json(body)
    doc = {**body, "event_hash": event_hash, "created_at": now}
    await db.audit_events.insert_one(doc)
    return serialize_doc(doc) or body


async def emit_notification(
    db,
    *,
    recipient_id: str,
    title: str,
    message: str,
    category: str = "system",
    entity_type: str | None = None,
    entity_id: str | None = None,
) -> None:
    await db.notifications.insert_one({
        "notification_id": new_id("NTF"),
        "recipient_id": str(recipient_id),
        "channel": "in_app",
        "category": category,
        "title": title,
        "message": message,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "read": False,
        "delivery_status": "delivered",
        "created_at": utc_now(),
    })


async def paginate_collection(
    collection,
    query: dict[str, Any],
    *,
    page: int = 1,
    limit: int = 20,
    sort_field: str = "created_at",
    sort_dir: int = -1,
) -> tuple[list[dict[str, Any]], int]:
    page = max(1, page)
    limit = max(1, min(100, limit))
    total = await collection.count_documents(query)
    cursor = collection.find(query, {"_id": 0}).sort(sort_field, sort_dir).skip((page - 1) * limit).limit(limit)
    rows = await cursor.to_list(length=limit)
    return serialize_docs(rows), total
