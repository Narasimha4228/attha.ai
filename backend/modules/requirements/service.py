from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from fastapi import HTTPException
from pymongo import ReturnDocument

from backend.core.helpers import append_audit_event, is_admin, new_id, serialize_value
from backend.modules.requirements.schemas import RequirementCreate, RequirementUpdate


def _format_requirement(record: dict[str, Any]) -> dict[str, Any]:
    target = record.get("targetDate")
    created = record.get("created_at")
    updated = record.get("updated_at")
    return {
        "id": str(record["_id"]),
        "requirement_id": record.get("requirement_id") or str(record["_id"]),
        "title": record["title"],
        "industry": record["industry"],
        "process": record["process"],
        "quantity": record["quantity"],
        "description": record["description"],
        "material": record.get("material"),
        "location_state": record.get("location_state"),
        "budget_paise": record.get("budget_paise"),
        "required_certifications": record.get("required_certifications", []),
        "required_machinery": record.get("required_machinery", []),
        "targetDate": serialize_value(target) if target else None,
        "documents": serialize_value(record.get("documents", [])),
        "bom_items": serialize_value(record.get("bom_items", [])),
        "specifications": serialize_value(record.get("specifications", [])),
        "status": record.get("status", "draft"),
        "validation_errors": record.get("validation_errors", []),
        "createdAt": serialize_value(created) if created else None,
        "updatedAt": serialize_value(updated) if updated else None,
    }


def _lookup_query(req_id: str) -> dict[str, Any]:
    if ObjectId.is_valid(req_id):
        return {"$or": [{"requirement_id": req_id}, {"_id": ObjectId(req_id)}]}
    return {"requirement_id": req_id}


async def find_requirement_authorized(db, req_id: str, user: dict[str, Any], *, allow_published_read: bool = False) -> dict[str, Any]:
    record = await db.requirements.find_one(_lookup_query(req_id))
    if record is None:
        raise HTTPException(status_code=404, detail="Requirement not found")
    if is_admin(user) or str(record.get("owner_id")) == str(user["_id"]):
        return record
    if allow_published_read and record.get("status") == "published":
        return record
    raise HTTPException(status_code=403, detail="You do not have access to this requirement")


async def list_for_user(db, user: dict[str, Any]) -> list[dict[str, Any]]:
    query: dict[str, Any] = {} if is_admin(user) else {"$or": [{"owner_id": user["_id"]}, {"owner_id": str(user["_id"])}]}
    records = await db.requirements.find(query).sort("created_at", -1).limit(100).to_list(length=100)
    return [_format_requirement(record) for record in records]


async def create_for_user(db, payload: RequirementCreate, user: dict[str, Any]) -> dict[str, Any]:
    if user.get("account_type") not in {"buyer", "facilitation_centre", "administrator"}:
        raise HTTPException(status_code=403, detail="Only buyer accounts can create requirements")
    now = datetime.now(UTC)
    req_code = new_id("REQ")
    record = payload.model_dump(exclude_none=True)
    record.update({
        "requirement_id": req_code,
        "owner_id": user["_id"],
        "status": "draft",
        "documents": [],
        "bom_items": [],
        "specifications": [],
        "history": [{"event": "created", "actor_id": str(user["_id"]), "status": "draft", "at": now}],
        "created_at": now,
        "updated_at": now,
    })
    result = await db.requirements.insert_one(record)
    record["_id"] = result.inserted_id
    await append_audit_event(db, action="requirement.created", actor=user, entity_type="requirement", entity_id=req_code)
    return _format_requirement(record)


async def get_one(db, req_id: str, user: dict[str, Any]) -> dict[str, Any]:
    record = await find_requirement_authorized(db, req_id, user, allow_published_read=True)
    return _format_requirement(record)


async def update_draft(db, req_id: str, payload: RequirementUpdate, user: dict[str, Any]) -> dict[str, Any]:
    record = await find_requirement_authorized(db, req_id, user)
    if record.get("status") not in {"draft", "validated"}:
        raise HTTPException(status_code=409, detail="Only draft or validated requirements can be edited")
    changes = payload.model_dump(exclude_none=True)
    if not changes:
        return _format_requirement(record)
    now = datetime.now(UTC)
    changes["updated_at"] = now
    updated = await db.requirements.find_one_and_update(
        {"_id": record["_id"]},
        {
            "$set": changes,
            "$push": {"history": {"event": "updated", "fields": list(changes.keys()), "actor_id": str(user["_id"]), "at": now}},
        },
        return_document=ReturnDocument.AFTER,
    )
    return _format_requirement(updated)


async def validate_requirement(db, req_id: str, user: dict[str, Any]) -> dict[str, Any]:
    record = await find_requirement_authorized(db, req_id, user)
    errors: list[str] = []
    if not record.get("title") or len(record.get("title", "")) < 4:
        errors.append("Title must be at least 4 characters")
    if not record.get("process"):
        errors.append("Manufacturing process is required")
    if not record.get("quantity") or int(record.get("quantity", 0)) <= 0:
        errors.append("Positive quantity is required")
    if not record.get("description") or len(record.get("description", "")) < 20:
        errors.append("Description must be at least 20 characters")
    now = datetime.now(UTC)
    new_status = "validated" if not errors and record.get("status") == "draft" else record.get("status")
    updated = await db.requirements.find_one_and_update(
        {"_id": record["_id"]},
        {
            "$set": {"validation_errors": errors, "status": new_status, "updated_at": now},
            "$push": {"history": {"event": "validated", "valid": len(errors) == 0, "actor_id": str(user["_id"]), "at": now}},
        },
        return_document=ReturnDocument.AFTER,
    )
    return {"valid": len(errors) == 0, "errors": errors, "requirement": _format_requirement(updated)}


async def transition_status(db, req_id: str, target_status: str, user: dict[str, Any]) -> dict[str, Any]:
    record = await find_requirement_authorized(db, req_id, user)
    current = record.get("status", "draft")
    if target_status == "published" and current not in {"draft", "validated"}:
        raise HTTPException(status_code=409, detail=f"Cannot publish requirement in status '{current}'")
    if target_status == "closed" and current == "closed":
        raise HTTPException(status_code=409, detail="Requirement is already closed")
    now = datetime.now(UTC)
    updated = await db.requirements.find_one_and_update(
        {"_id": record["_id"]},
        {
            "$set": {"status": target_status, "updated_at": now},
            "$push": {"history": {"event": target_status, "actor_id": str(user["_id"]), "at": now}},
        },
        return_document=ReturnDocument.AFTER,
    )
    await append_audit_event(db, action=f"requirement.{target_status}", actor=user, entity_type="requirement", entity_id=record.get("requirement_id") or str(record["_id"]))
    return _format_requirement(updated)
