from fastapi import APIRouter, Depends, HTTPException, Request, status
from pymongo import ReturnDocument

from backend.core.helpers import append_audit_event, new_id, serialize_docs, serialize_value, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.modules.requirements import service
from backend.modules.requirements.schemas import (
    BomPayload,
    CreateRfqFromRequirement,
    RequirementCreate,
    RequirementDocumentInput,
    RequirementUpdate,
    SpecificationInput,
)
from backend.utils.responses import success

router = APIRouter()


@router.get("")
async def list_requirements(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.list_for_user(db, user))


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_requirement(payload: RequirementCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.create_for_user(db, payload, user))


@router.get("/{req_id}")
async def get_requirement(req_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.get_one(db, req_id, user))


@router.patch("/{req_id}")
async def update_requirement(req_id: str, payload: RequirementUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.update_draft(db, req_id, payload, user))


@router.post("/{req_id}/documents", status_code=status.HTTP_201_CREATED)
async def add_document(req_id: str, payload: RequirementDocumentInput, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    record = await service.find_requirement_authorized(db, req_id, user)
    now = utc_now()
    entry = {**payload.model_dump(), "document_id": new_id("DOC"), "uploaded_by": str(user["_id"]), "uploaded_at": now}
    await db.requirements.update_one(
        {"_id": record["_id"]},
        {"$push": {"documents": entry, "history": {"event": "document_added", "document_id": entry["document_id"], "at": now}}, "$set": {"updated_at": now}},
    )
    return success(request, {"document": serialize_value(entry)})


@router.post("/{req_id}/bom", status_code=status.HTTP_201_CREATED)
async def add_bom(req_id: str, payload: BomPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    record = await service.find_requirement_authorized(db, req_id, user)
    now = utc_now()
    items = [{**item.model_dump(), "bom_item_id": new_id("BOM"), "created_at": now} for item in payload.items]
    await db.requirements.update_one(
        {"_id": record["_id"]},
        {"$push": {"bom_items": {"$each": items}, "history": {"event": "bom_uploaded", "count": len(items), "at": now}}, "$set": {"updated_at": now}},
    )
    await db.bom_items.insert_many([{**it, "requirement_id": record.get("requirement_id") or str(record["_id"])} for it in items])
    return success(request, {"items": serialize_value(items)})


@router.post("/{req_id}/specifications", status_code=status.HTTP_201_CREATED)
async def add_specification(req_id: str, payload: SpecificationInput, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    record = await service.find_requirement_authorized(db, req_id, user)
    now = utc_now()
    spec = {**payload.model_dump(), "spec_id": new_id("SPC"), "created_at": now}
    await db.requirements.update_one(
        {"_id": record["_id"]},
        {"$push": {"specifications": spec, "history": {"event": "specification_added", "spec_id": spec["spec_id"], "at": now}}, "$set": {"updated_at": now}},
    )
    await db.specifications.insert_one({**spec, "requirement_id": record.get("requirement_id") or str(record["_id"])})
    return success(request, {"specification": serialize_value(spec)})


@router.post("/{req_id}/validate")
async def validate_requirement(req_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.validate_requirement(db, req_id, user))


@router.post("/{req_id}/publish")
async def publish_requirement(req_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.transition_status(db, req_id, "published", user))


@router.post("/{req_id}/close")
async def close_requirement(req_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, await service.transition_status(db, req_id, "closed", user))


@router.get("/{req_id}/history")
async def requirement_history(req_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    record = await service.find_requirement_authorized(db, req_id, user)
    return success(request, serialize_value(record.get("history", [])))


@router.post("/{req_id}/rfq", status_code=status.HTTP_201_CREATED)
async def create_rfq_from_requirement(req_id: str, payload: CreateRfqFromRequirement, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    record = await service.find_requirement_authorized(db, req_id, user)
    if record.get("status") == "closed":
        raise HTTPException(status_code=409, detail="Cannot create an RFQ for a closed requirement")
    now = utc_now()
    rfq_id = new_id("RFQ")
    rfq_doc = {
        "rfq_id": rfq_id,
        "requirement_id": record.get("requirement_id") or str(record["_id"]),
        "owner_id": str(user["_id"]),
        "title": payload.title or f"RFQ: {record['title']}",
        "instructions": payload.instructions,
        "due_date": payload.due_date,
        "status": "open",
        "invitations": [{"vendor_id": vid, "invited_at": now, "status": "invited"} for vid in payload.vendor_ids],
        "responses": [],
        "amendments": [],
        "created_at": now,
        "updated_at": now,
    }
    await db.rfqs.insert_one(rfq_doc)
    await db.requirements.find_one_and_update(
        {"_id": record["_id"]},
        {"$set": {"status": "rfq_issued", "updated_at": now}, "$push": {"history": {"event": "rfq_created", "rfq_id": rfq_id, "at": now}}},
        return_document=ReturnDocument.AFTER,
    )
    await append_audit_event(db, action="rfq.created", actor=user, entity_type="rfq", entity_id=rfq_id, details={"requirement_id": rfq_doc["requirement_id"]})
    return success(request, {"rfq": serialize_docs([rfq_doc])[0]})
