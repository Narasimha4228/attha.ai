from datetime import UTC, datetime

from fastapi import HTTPException, Request
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from backend.core.helpers import append_audit_event, is_admin
from backend.modules.companies import service
from backend.modules.companies.schemas import CompanyCreate, CompanyMemberInput, CompanySearchQuery, CompanyUpdate
from backend.utils.responses import private_company, public_company, success


async def create_company(payload: CompanyCreate, request: Request, db, user):
    if user.get("account_type") not in {"manufacturer", "vendor"}:
        raise HTTPException(status_code=403, detail="Only vendor accounts can register a company")
    now = datetime.now(UTC)
    if user.get("company_id"):
        existing = await db.companies.find_one({"company_id": user["company_id"]})
        if existing and service.is_company_member(existing, user):
            changes = service.company_document(payload, existing["company_id"], user["_id"], now)
            changes.pop("company_id", None)
            changes.pop("owner_user_id", None)
            changes.pop("authorized_user_ids", None)
            changes.pop("registered_at", None)
            updated = await db.companies.find_one_and_update(
                {"_id": existing["_id"]},
                {"$set": changes},
                return_document=ReturnDocument.AFTER,
            )
            return success(request, {"company": private_company(updated)})
        raise HTTPException(status_code=409, detail="This account is already associated with a company")
    company_id = await service.next_company_id(db)
    record = service.company_document(payload, company_id, user["_id"], now)
    try:
        result = await db.companies.insert_one(record)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Company registration details are already in use") from None
    await db.users.update_one({"_id": user["_id"]}, {"$set": {"company_id": company_id, "updated_at": now}})
    record["_id"] = result.inserted_id
    await append_audit_event(db, action="company.created", actor=user, entity_type="company", entity_id=company_id)
    return success(request, {"company": private_company(record)})


async def list_companies(request: Request, db, query: CompanySearchQuery, user=None):
    if query.verification_status and query.verification_status != "verified":
        if user is None:
            raise HTTPException(status_code=403, detail="Sign in to request unverified company statuses")
        # Non-admin users may only see their own unverified/rejected company.
        if not is_admin(user):
            filters = service.build_search_filter(query)
            filters["authorized_user_ids"] = user["_id"]
            total = await db.companies.count_documents(filters)
            rows = await db.companies.find(filters, service.PUBLIC_FIELDS).skip((query.page - 1) * query.limit).limit(query.limit).to_list(length=query.limit)
            return success(request, [public_company(c) for c in rows], {"total": total, "page": query.page, "limit": query.limit})
    companies, total = await service.search_companies(db, query)
    return success(request, [public_company(company) for company in companies], {"total": total, "page": query.page, "limit": query.limit})


async def get_company(company_id: str, request: Request, db, user=None):
    company = await db.companies.find_one({"company_id": company_id})
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    if company.get("verification_status") == "verified":
        return success(request, {"company": public_company(company)})
    if user is None or (not service.is_company_member(company, user) and not is_admin(user)):
        raise HTTPException(status_code=404, detail="Company not found")
    return success(request, {"company": private_company(company)})


async def my_company(request: Request, db, user):
    company_id = user.get("company_id")
    if not company_id:
        raise HTTPException(status_code=404, detail="Your account is not associated with a company")
    company = await db.companies.find_one({"company_id": company_id})
    if company is None or not service.is_company_member(company, user):
        raise HTTPException(status_code=404, detail="Company not found")
    return success(request, {"company": private_company(company)})


async def update_company(company_id: str, payload: CompanyUpdate, request: Request, db, user):
    company = await db.companies.find_one({"company_id": company_id})
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    if not service.is_company_member(company, user) and not is_admin(user):
        raise HTTPException(status_code=403, detail="You are not an authorized user of this company")
    changes = payload.model_dump(mode="json", exclude_unset=True)
    changes = {key: value for key, value in changes.items() if value is not None}
    if not changes:
        return success(request, {"company": private_company(company)})
    changes["updated_at"] = datetime.now(UTC)
    updated = await db.companies.find_one_and_update(
        {"_id": company["_id"]},
        {"$set": changes},
        return_document=ReturnDocument.AFTER,
    )
    return success(request, {"company": private_company(updated)})


async def submit_registration(company_id: str, request: Request, db, user):
    company = await db.companies.find_one({"company_id": company_id})
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    if not service.is_company_member(company, user):
        raise HTTPException(status_code=403, detail="You are not an authorized user of this company")
    profile = company.get("registration_profile") or {}
    checks = {
        "legal_name": profile.get("legal_name") or company.get("registered_name") or company.get("company_name"),
        "state": profile.get("state") or company.get("state"),
        "district": profile.get("district") or company.get("district"),
        "city": profile.get("city") or company.get("city"),
        "pincode": profile.get("pincode") or company.get("pincode"),
        "registered_address": profile.get("registered_address") or company.get("address"),
    }
    missing = [key for key, val in checks.items() if not str(val or "").strip()]
    if missing:
        raise HTTPException(status_code=422, detail=f"Complete required registration fields: {', '.join(missing)}")
    now = datetime.now(UTC)
    updated = await db.companies.find_one_and_update(
        {"_id": company["_id"]},
        {"$set": {
            "registration_status": "submitted",
            "verification_status": "pending_verification",
            "submitted_at": now,
            "updated_at": now,
        }},
        return_document=ReturnDocument.AFTER,
    )
    await append_audit_event(db, action="company.registration.submitted", actor=user, entity_type="company", entity_id=company_id)
    return success(request, {"company": private_company(updated)})


async def add_member(company_id: str, payload: CompanyMemberInput, request: Request, db, user):
    company = await db.companies.find_one({"company_id": company_id})
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found")
    if not service.is_company_member(company, user):
        raise HTTPException(status_code=403, detail="You are not an authorized user of this company")
    member = await db.users.find_one({"email": str(payload.email).lower(), "account_type": {"$in": ["manufacturer", "vendor"]}})
    if member is None:
        raise HTTPException(status_code=404, detail="Manufacturer user not found")
    if member.get("company_id") not in (None, company_id):
        raise HTTPException(status_code=409, detail="User already belongs to another company")
    await db.users.update_one({"_id": member["_id"]}, {"$set": {"company_id": company_id}})
    await db.companies.update_one({"_id": company["_id"]}, {"$addToSet": {"authorized_user_ids": member["_id"]}, "$set": {"updated_at": datetime.now(UTC)}})
    await append_audit_event(db, action="company.member.added", actor=user, entity_type="company", entity_id=company_id, details={"member_user_id": member["user_id"]})
    return success(request, {"company_id": company_id, "user_id": member["user_id"], "added": True})
