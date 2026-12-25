from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pymongo import ReturnDocument

from backend.core.helpers import append_audit_event
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.middleware.permissions import require_roles
from backend.modules.companies import controller
from backend.modules.companies.schemas import (
    CompanyCreate,
    CompanyMemberInput,
    CompanySearchQuery,
    CompanyUpdate,
    CompanyVerificationUpdate,
)
from backend.utils.responses import private_company, success
from backend.utils.security import get_current_user as authenticate

router = APIRouter()


async def get_optional_user(request: Request, db=Depends(get_db)):
    token = request.cookies.get("attha_access") or request.headers.get("Authorization")
    if not token:
        return None
    return await authenticate(request, db)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_company(payload: CompanyCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return await controller.create_company(payload, request, db, user)


@router.get("/my-company")
async def my_company(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return await controller.my_company(request, db, user)


@router.get("/search")
async def search_companies(
    request: Request,
    query: Annotated[CompanySearchQuery, Query()],
    db=Depends(get_db),
    user=Depends(get_optional_user),
):
    return await controller.list_companies(request, db, query, user)


@router.get("")
async def list_companies(
    request: Request,
    query: Annotated[CompanySearchQuery, Query()],
    db=Depends(get_db),
    user=Depends(get_optional_user),
):
    return await controller.list_companies(request, db, query, user)


@router.post("/{company_id}/members", status_code=status.HTTP_201_CREATED)
async def add_company_member(company_id: str, payload: CompanyMemberInput, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return await controller.add_member(company_id, payload, request, db, user)


@router.get("/{company_id}")
async def get_company(company_id: str, request: Request, db=Depends(get_db), user=Depends(get_optional_user)):
    return await controller.get_company(company_id, request, db, user)


@router.patch("/{company_id}")
async def update_company(company_id: str, payload: CompanyUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return await controller.update_company(company_id, payload, request, db, user)


@router.post("/{company_id}/submit-registration")
async def submit_registration(company_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return await controller.submit_registration(company_id, request, db, user)


@router.patch("/{company_id}/verification")
async def verify_company(
    company_id: str,
    payload: CompanyVerificationUpdate,
    request: Request,
    db=Depends(get_db),
    admin=Depends(require_roles("administrator")),
):
    now = datetime.now(UTC)
    updated = await db.companies.find_one_and_update(
        {"company_id": company_id},
        {"$set": {
            "verification_status": payload.verification_status,
            "verified_by": str(admin["_id"]),
            "verified_at": now,
            "updated_at": now,
        }},
        return_document=ReturnDocument.AFTER,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Company not found")
    await append_audit_event(db, action="company.verification.changed", actor=admin, entity_type="company", entity_id=company_id, details={"status": payload.verification_status})
    return success(request, {"company": private_company(updated)})
