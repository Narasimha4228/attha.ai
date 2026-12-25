import re
from datetime import datetime
from typing import Any
from uuid import uuid4

from bson import ObjectId
from fastapi import HTTPException
from pymongo import ASCENDING, DESCENDING
from pymongo.errors import DuplicateKeyError

from backend.modules.auth.schemas import RegisterRequest
from backend.modules.companies.schemas import CompanyCreate, CompanySearchQuery


PUBLIC_FIELDS = {
    "_id": 0,
    "company_id": 1,
    "company_name": 1,
    "company_type": 1,
    "industry": 1,
    "sector": 1,
    "state": 1,
    "district": 1,
    "city": 1,
    "verification_status": 1,
    "manufacturing_processes": 1,
    "machinery_capabilities": 1,
    "production_capacity": 1,
    "registered_at": 1,
}


async def next_company_id(db) -> str:
    for _ in range(5):
        company_id = f"AT-COMP-{uuid4().hex[:10].upper()}"
        if await db.companies.find_one({"company_id": company_id}, {"_id": 1}) is None:
            return company_id
    raise HTTPException(status_code=503, detail="Could not allocate a company ID; retry the request")


async def create_registration_company(db, payload: RegisterRequest, user_object_id: ObjectId, now: datetime) -> str:
    company_id = await next_company_id(db)
    company = {
        "company_id": company_id,
        "company_name": payload.company_name,
        "registered_name": payload.company_name,
        "company_type": "Manufacturing",
        "industry": None,
        "sector": None,
        "gst_number": payload.gst_number,
        "email": str(payload.email).lower(),
        "mobile": payload.mobile,
        "state": payload.state,
        "district": payload.district,
        "address": payload.address,
        "verification_status": "pending_verification",
        "owner_user_id": user_object_id,
        "authorized_user_ids": [user_object_id],
        "registered_at": now,
        "updated_at": now,
    }
    try:
        await db.companies.insert_one(company)
    except DuplicateKeyError:
        # The company ID is random; this path primarily covers a configured GST uniqueness index.
        raise HTTPException(status_code=409, detail="Company registration details are already in use") from None
    return company_id


def company_document(payload: CompanyCreate, company_id: str, user_id: ObjectId, now: datetime) -> dict[str, Any]:
    record = payload.model_dump(mode="json", exclude_none=True)
    record.update({
        "company_id": company_id,
        "registered_name": record.get("registered_name") or record["company_name"],
        "website": str(payload.website) if payload.website else None,
        "verification_status": "pending_verification",
        "owner_user_id": user_id,
        "authorized_user_ids": [user_id],
        "registered_at": now,
        "updated_at": now,
    })
    return record


def is_company_member(company: dict[str, Any], user: dict[str, Any]) -> bool:
    return user.get("_id") in company.get("authorized_user_ids", [])


def build_search_filter(query: CompanySearchQuery) -> dict[str, Any]:
    filters: dict[str, Any] = {"verification_status": query.verification_status or "verified"}
    for key in ("industry", "sector", "company_type", "state", "district", "city"):
        value = getattr(query, key)
        if value:
            filters[key] = {"$regex": re.escape(value.strip()), "$options": "i"}
    if query.name:
        filters["company_name"] = {"$regex": re.escape(query.name.strip()), "$options": "i"}
    if query.manufacturing_process:
        filters["manufacturing_processes"] = {"$regex": re.escape(query.manufacturing_process.strip()), "$options": "i"}
    if query.machinery_capability:
        filters["machinery_capabilities"] = {"$regex": re.escape(query.machinery_capability.strip()), "$options": "i"}
    capacity: dict[str, float] = {}
    if query.min_capacity is not None:
        capacity["$gte"] = query.min_capacity
    if query.max_capacity is not None:
        capacity["$lte"] = query.max_capacity
    if capacity:
        filters["production_capacity"] = capacity
    return filters


async def search_companies(db, query: CompanySearchQuery) -> tuple[list[dict[str, Any]], int]:
    filters = build_search_filter(query)
    sort_direction = ASCENDING if query.sort_order == "asc" else DESCENDING
    total = await db.companies.count_documents(filters)
    cursor = (
        db.companies.find(filters, PUBLIC_FIELDS)
        .sort(query.sort_by, sort_direction)
        .skip((query.page - 1) * query.limit)
        .limit(query.limit)
    )
    return await cursor.to_list(length=query.limit), total
