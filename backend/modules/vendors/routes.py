"""Module 03: Manufacturer Registry (/api/v1/vendors)."""

from __future__ import annotations

import re
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints
from pymongo import ReturnDocument

from backend.core.constants import ADMIN_ROLES, VENDOR_ROLES
from backend.core.helpers import append_audit_event, check_owner_or_role, is_admin, new_id, paginate_collection, serialize_doc, serialize_docs, serialize_value, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.middleware.permissions import require_roles
from backend.utils.responses import success

router = APIRouter()
ShortStr = str


class VendorCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    company_name: str = Field(min_length=2, max_length=160)
    legal_name: str | None = Field(default=None, max_length=200)
    sector: str = Field(min_length=2, max_length=120)
    industry: str = Field(min_length=2, max_length=120)
    company_type: str = Field(default="Manufacturing", max_length=80)
    gst_number: str | None = Field(default=None, max_length=20)
    udyam_number: str | None = Field(default=None, max_length=30)
    email: EmailStr | None = None
    mobile: str | None = Field(default=None, max_length=16)
    state: str = Field(min_length=2, max_length=100)
    district: str = Field(default="", max_length=100)
    city: str = Field(default="", max_length=100)
    address: str = Field(default="", max_length=300)
    pincode: str = Field(default="", max_length=10)
    description: str = Field(default="", max_length=2000)
    manufacturing_processes: list[str] = Field(default_factory=list, max_length=50)
    machinery_capabilities: list[str] = Field(default_factory=list, max_length=50)
    materials: list[str] = Field(default_factory=list, max_length=50)
    production_capacity: int = Field(default=0, ge=0)
    capacity_unit: str = Field(default="units/month", max_length=40)
    years_experience: int = Field(default=0, ge=0, le=200)


class VendorUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    company_name: str | None = Field(default=None, min_length=2, max_length=160)
    legal_name: str | None = Field(default=None, max_length=200)
    sector: str | None = Field(default=None, max_length=120)
    industry: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=100)
    district: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=100)
    address: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=2000)
    production_capacity: int | None = Field(default=None, ge=0)
    years_experience: int | None = Field(default=None, ge=0, le=200)


class GenericItemPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=2, max_length=160)
    category: str = Field(default="", max_length=100)
    details: str = Field(default="", max_length=2000)
    quantity: int | None = Field(default=None, ge=0)
    capacity: str = Field(default="", max_length=120)
    metadata: dict[str, Any] = Field(default_factory=dict, max_length=40)


class MachineryPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=2, max_length=160)
    make: str = Field(default="", max_length=100)
    model: str = Field(default="", max_length=100)
    machine_type: str = Field(default="", max_length=100)
    quantity: int = Field(default=1, ge=1)
    capacity: str = Field(default="", max_length=120)
    status: str = Field(default="operational", max_length=40)


class MachineryUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str | None = Field(default=None, max_length=160)
    quantity: int | None = Field(default=None, ge=1)
    capacity: str | None = Field(default=None, max_length=120)
    status: str | None = Field(default=None, max_length=40)


class FinancialProfilePayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    fiscal_year: str = Field(min_length=4, max_length=20)
    annual_turnover_paise: int = Field(ge=0)
    net_worth_paise: int | None = Field(default=None, ge=0)
    credit_rating: str = Field(default="", max_length=40)
    bank_name: str = Field(default="", max_length=120)
    working_capital_paise: int | None = Field(default=None, ge=0)


class CapacityPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    monthly_capacity: int = Field(ge=0)
    available_percent: int = Field(ge=0, le=100)
    unit: str = Field(default="units/month", max_length=40)
    shift_count: int = Field(default=1, ge=1, le=3)


class VendorStatusPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    verification_status: Literal["verified", "pending_verification", "rejected", "suspended"]
    notes: str = Field(default="", max_length=1000)


async def _get_vendor(db, vendor_id: str) -> dict[str, Any]:
    doc = await db.vendors.find_one({"vendor_id": vendor_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Manufacturer not found")
    return doc


def _public_vendor(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "vendor_id": doc["vendor_id"],
        "company_name": doc.get("company_name"),
        "company_type": doc.get("company_type"),
        "sector": doc.get("sector"),
        "industry": doc.get("industry"),
        "state": doc.get("state"),
        "district": doc.get("district"),
        "city": doc.get("city"),
        "verification_status": doc.get("verification_status", "pending_verification"),
        "manufacturing_processes": doc.get("manufacturing_processes", []),
        "machinery_capabilities": doc.get("machinery_capabilities", []),
        "materials": doc.get("materials", []),
        "production_capacity": doc.get("production_capacity", 0),
        "capacity_unit": doc.get("capacity_unit", "units/month"),
        "years_experience": doc.get("years_experience", 0),
        "certifications_count": len(doc.get("certifications", [])),
        "created_at": serialize_value(doc.get("created_at")),
    }


@router.post("", status_code=status.HTTP_201_CREATED)
async def register_vendor(payload: VendorCreate, request: Request, db=Depends(get_db), user=Depends(require_roles(*VENDOR_ROLES, "facilitation_centre", "administrator"))):
    now = utc_now()
    vendor_id = new_id("VND")
    doc = payload.model_dump()
    doc.update({
        "vendor_id": vendor_id,
        "owner_id": str(user["_id"]),
        "authorized_user_ids": [str(user["_id"])],
        "verification_status": "pending_verification",
        "locations": [],
        "facilities": [],
        "machinery": [],
        "capabilities": [],
        "certifications": [],
        "experience": [],
        "financial_profiles": [],
        "capacity": {"monthly_capacity": payload.production_capacity, "available_percent": 100, "unit": payload.capacity_unit},
        "created_at": now,
        "updated_at": now,
    })
    await db.vendors.insert_one(doc)
    await append_audit_event(db, action="vendor.registered", actor=user, entity_type="vendor", entity_id=vendor_id)
    return success(request, {"vendor": serialize_doc(doc)})


@router.get("")
async def search_vendors(
    request: Request,
    q: str | None = Query(default=None),
    sector: str | None = Query(default=None),
    industry: str | None = Query(default=None),
    state: str | None = Query(default=None),
    process: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    query: dict[str, Any] = {}
    if verification_status:
        if verification_status != "verified" and not is_admin(user):
            query["authorized_user_ids"] = str(user["_id"])
        query["verification_status"] = verification_status
    elif not is_admin(user):
        query["$or"] = [{"verification_status": "verified"}, {"authorized_user_ids": str(user["_id"])}]
    if q:
        query["company_name"] = {"$regex": re.escape(q.strip()), "$options": "i"}
    if sector:
        query["sector"] = {"$regex": re.escape(sector.strip()), "$options": "i"}
    if industry:
        query["industry"] = {"$regex": re.escape(industry.strip()), "$options": "i"}
    if state:
        query["state"] = {"$regex": re.escape(state.strip()), "$options": "i"}
    if process:
        query["manufacturing_processes"] = {"$regex": re.escape(process.strip()), "$options": "i"}
    rows, total = await paginate_collection(db.vendors, query, page=page, limit=limit)
    results = [serialize_doc(r) if (is_admin(user) or str(user["_id"]) in r.get("authorized_user_ids", [])) else _public_vendor(r) for r in rows]
    return success(request, results, {"total": total, "page": page, "limit": limit})


@router.get("/{vendor_id}")
async def get_vendor(vendor_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_vendor(db, vendor_id)
    if is_admin(user) or str(user["_id"]) in doc.get("authorized_user_ids", []):
        return success(request, {"vendor": serialize_doc(doc)})
    if doc.get("verification_status") != "verified":
        raise HTTPException(status_code=404, detail="Manufacturer not found")
    return success(request, {"vendor": _public_vendor(doc)})


@router.patch("/{vendor_id}")
async def update_vendor(vendor_id: str, payload: VendorUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_vendor(db, vendor_id)
    check_owner_or_role(doc, user, owner_fields=("owner_id", "authorized_user_ids"), allowed_roles=ADMIN_ROLES)
    changes = payload.model_dump(exclude_none=True)
    changes["updated_at"] = utc_now()
    updated = await db.vendors.find_one_and_update({"vendor_id": vendor_id}, {"$set": changes}, return_document=ReturnDocument.AFTER)
    return success(request, {"vendor": serialize_doc(updated)})


async def _append_vendor_item(db, vendor_id: str, field: str, prefix: str, item: dict[str, Any], user: dict[str, Any]):
    doc = await _get_vendor(db, vendor_id)
    check_owner_or_role(doc, user, owner_fields=("owner_id", "authorized_user_ids"), allowed_roles=ADMIN_ROLES)
    now = utc_now()
    entry = {**item, "id": new_id(prefix, 8), "created_at": now}
    await db.vendors.update_one({"vendor_id": vendor_id}, {"$push": {field: entry}, "$set": {"updated_at": now}})
    return serialize_value(entry)


@router.post("/{vendor_id}/locations", status_code=status.HTTP_201_CREATED)
async def add_location(vendor_id: str, payload: GenericItemPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {"location": await _append_vendor_item(db, vendor_id, "locations", "LOC", payload.model_dump(), user)})


@router.post("/{vendor_id}/facilities", status_code=status.HTTP_201_CREATED)
async def add_facility(vendor_id: str, payload: GenericItemPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    entry = await _append_vendor_item(db, vendor_id, "facilities", "FAC", payload.model_dump(), user)
    await db.facilities.insert_one({**entry, "vendor_id": vendor_id})
    return success(request, {"facility": entry})


@router.post("/{vendor_id}/machinery", status_code=status.HTTP_201_CREATED)
async def add_machinery(vendor_id: str, payload: MachineryPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_vendor(db, vendor_id)
    check_owner_or_role(doc, user, owner_fields=("owner_id", "authorized_user_ids"), allowed_roles=ADMIN_ROLES)
    now = utc_now()
    machine_id = new_id("MCH", 8)
    entry = {**payload.model_dump(), "machine_id": machine_id, "created_at": now}
    await db.vendors.update_one(
        {"vendor_id": vendor_id},
        {"$push": {"machinery": entry}, "$addToSet": {"machinery_capabilities": payload.name}, "$set": {"updated_at": now}},
    )
    await db.machinery.insert_one({**entry, "vendor_id": vendor_id})
    return success(request, {"machinery": serialize_value(entry)})


@router.patch("/{vendor_id}/machinery/{machine_id}")
async def update_machinery(vendor_id: str, machine_id: str, payload: MachineryUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_vendor(db, vendor_id)
    check_owner_or_role(doc, user, owner_fields=("owner_id", "authorized_user_ids"), allowed_roles=ADMIN_ROLES)
    updates = {f"machinery.$.{k}": v for k, v in payload.model_dump(exclude_none=True).items()}
    if not updates:
        raise HTTPException(status_code=422, detail="No machinery fields supplied")
    res = await db.vendors.update_one({"vendor_id": vendor_id, "machinery.machine_id": machine_id}, {"$set": {**updates, "updated_at": utc_now()}})
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="Machinery item not found")
    return success(request, {"vendor_id": vendor_id, "machine_id": machine_id, "updated": True})


@router.post("/{vendor_id}/capabilities", status_code=status.HTTP_201_CREATED)
async def add_capability(vendor_id: str, payload: GenericItemPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    entry = await _append_vendor_item(db, vendor_id, "capabilities", "CAP", payload.model_dump(), user)
    await db.capabilities.insert_one({**entry, "vendor_id": vendor_id, "owner_id": str(user["_id"])})
    return success(request, {"capability": entry})


@router.post("/{vendor_id}/processes", status_code=status.HTTP_201_CREATED)
async def add_process(vendor_id: str, payload: GenericItemPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_vendor(db, vendor_id)
    check_owner_or_role(doc, user, owner_fields=("owner_id", "authorized_user_ids"), allowed_roles=ADMIN_ROLES)
    await db.vendors.update_one({"vendor_id": vendor_id}, {"$addToSet": {"manufacturing_processes": payload.name}, "$set": {"updated_at": utc_now()}})
    return success(request, {"vendor_id": vendor_id, "process": payload.name})


@router.post("/{vendor_id}/materials", status_code=status.HTTP_201_CREATED)
async def add_material(vendor_id: str, payload: GenericItemPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_vendor(db, vendor_id)
    check_owner_or_role(doc, user, owner_fields=("owner_id", "authorized_user_ids"), allowed_roles=ADMIN_ROLES)
    await db.vendors.update_one({"vendor_id": vendor_id}, {"$addToSet": {"materials": payload.name}, "$set": {"updated_at": utc_now()}})
    return success(request, {"vendor_id": vendor_id, "material": payload.name})


@router.post("/{vendor_id}/certifications", status_code=status.HTTP_201_CREATED)
async def add_certification(vendor_id: str, payload: GenericItemPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    entry = await _append_vendor_item(db, vendor_id, "certifications", "CRT", {**payload.model_dump(), "verification_status": "pending_verification"}, user)
    return success(request, {"certification": entry})


@router.post("/{vendor_id}/experience", status_code=status.HTTP_201_CREATED)
async def add_experience(vendor_id: str, payload: GenericItemPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    entry = await _append_vendor_item(db, vendor_id, "experience", "EXP", payload.model_dump(), user)
    return success(request, {"experience": entry})


@router.post("/{vendor_id}/financial-profile", status_code=status.HTTP_201_CREATED)
async def add_financial_profile(vendor_id: str, payload: FinancialProfilePayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    entry = await _append_vendor_item(db, vendor_id, "financial_profiles", "FIN", payload.model_dump(), user)
    return success(request, {"financial_profile": entry})


@router.post("/{vendor_id}/capacity")
async def update_capacity(vendor_id: str, payload: CapacityPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_vendor(db, vendor_id)
    check_owner_or_role(doc, user, owner_fields=("owner_id", "authorized_user_ids"), allowed_roles=ADMIN_ROLES)
    await db.vendors.update_one(
        {"vendor_id": vendor_id},
        {"$set": {"capacity": payload.model_dump(), "production_capacity": payload.monthly_capacity, "capacity_unit": payload.unit, "updated_at": utc_now()}},
    )
    return success(request, {"vendor_id": vendor_id, "capacity": payload.model_dump()})


@router.get("/{vendor_id}/performance")
async def vendor_performance(vendor_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    await _get_vendor(db, vendor_id)
    ratings = await db.ratings.find({"manufacturer_id": vendor_id}, {"_id": 0}).to_list(length=200)
    orders_total = await db.purchase_orders.count_documents({"vendor_id": vendor_id})
    inspections_total = await db.inspections.count_documents({"vendor_id": vendor_id})
    inspections_passed = await db.inspections.count_documents({"vendor_id": vendor_id, "result": "passed"})
    avg_rating = round(sum(r.get("score", 0) for r in ratings) / len(ratings), 2) if ratings else None
    return success(request, {
        "vendor_id": vendor_id,
        "ratings_count": len(ratings),
        "average_rating": avg_rating,
        "orders_count": orders_total,
        "inspections_total": inspections_total,
        "inspections_passed": inspections_passed,
        "pass_rate_percent": round((inspections_passed / inspections_total) * 100, 1) if inspections_total else None,
        "recent_ratings": serialize_docs(ratings[:10]),
    })


@router.post("/{vendor_id}/verification")
async def request_verification(vendor_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_vendor(db, vendor_id)
    check_owner_or_role(doc, user, owner_fields=("owner_id", "authorized_user_ids"), allowed_roles=ADMIN_ROLES)
    now = utc_now()
    await db.vendors.update_one(
        {"vendor_id": vendor_id},
        {"$set": {"verification_status": "pending_verification", "verification_requested_at": now, "updated_at": now}},
    )
    await append_audit_event(db, action="vendor.verification.requested", actor=user, entity_type="vendor", entity_id=vendor_id)
    return success(request, {"vendor_id": vendor_id, "verification_status": "pending_verification"})


@router.patch("/{vendor_id}/status")
async def update_vendor_status(
    vendor_id: str,
    payload: VendorStatusPayload,
    request: Request,
    db=Depends(get_db),
    admin=Depends(require_roles("administrator")),
):
    now = utc_now()
    updated = await db.vendors.find_one_and_update(
        {"vendor_id": vendor_id},
        {"$set": {"verification_status": payload.verification_status, "verification_notes": payload.notes, "verified_by": admin["user_id"], "verified_at": now, "updated_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Manufacturer not found")
    await append_audit_event(db, action="vendor.status.updated", actor=admin, entity_type="vendor", entity_id=vendor_id, details={"status": payload.verification_status})
    return success(request, {"vendor": serialize_doc(updated)})
