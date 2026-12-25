"""Module 06: AI Matchmaking (/api/v1/matching) — explainable weighted scoring."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from pymongo import ReturnDocument

from backend.core.constants import ADMIN_ROLES
from backend.core.helpers import append_audit_event, check_owner_or_role, is_admin, new_id, serialize_doc, serialize_docs, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.modules.requirements.service import find_requirement_authorized
from backend.utils.responses import success

router = APIRouter()

DEFAULT_WEIGHTS = {
    "technical_capability": 25,
    "machinery_infrastructure": 20,
    "quality_certification": 15,
    "previous_experience": 15,
    "financial_capability": 10,
    "location_logistics": 10,
    "available_capacity": 5,
}


class MatchWeightsPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    weights: dict[str, int] | None = None
    limit: int = Field(default=10, ge=1, le=50)


class MatchFeedbackPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    useful: bool
    comments: str = Field(default="", max_length=1000)


class ShortlistPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vendor_ids: list[str] = Field(min_length=1, max_length=50)


def _score_vendor(req: dict[str, Any], vendor: dict[str, Any], weights: dict[str, int]) -> dict[str, Any]:
    req_proc = str(req.get("process", "")).lower()
    req_ind = str(req.get("industry", "")).lower()
    req_state = str(req.get("location_state") or "").lower()
    req_certs = {c.lower() for c in req.get("required_certifications", [])}
    req_mach = {m.lower() for m in req.get("required_machinery", [])}
    req_qty = int(req.get("quantity") or 0)

    v_procs = [p.lower() for p in vendor.get("manufacturing_processes", [])]
    v_mach = [m.lower() for m in vendor.get("machinery_capabilities", [])]
    v_certs = [str(c.get("name", c) if isinstance(c, dict) else c).lower() for c in vendor.get("certifications", [])]
    v_state = str(vendor.get("state", "")).lower()
    v_cap = int(vendor.get("production_capacity") or 0)
    v_exp = int(vendor.get("years_experience") or 0)

    tech = 100 if any(req_proc in p or p in req_proc for p in v_procs) and req_proc else (65 if str(vendor.get("industry", "")).lower() == req_ind and req_ind else 30)
    mach = 100 if (req_mach and any(m in vm for m in req_mach for vm in v_mach)) else (70 if v_mach else 35)
    cert = 100 if (req_certs and req_certs.issubset(set(v_certs))) else (75 if v_certs else 30)
    exp = min(100, 40 + v_exp * 5) if v_exp > 0 else 40
    fin = 85 if vendor.get("financial_profiles") else 50
    loc = 100 if (req_state and req_state == v_state) else 60
    cap = 100 if (req_qty > 0 and v_cap >= req_qty) else (70 if v_cap > 0 else 40)

    factors = {
        "technical_capability": tech,
        "machinery_infrastructure": mach,
        "quality_certification": cert,
        "previous_experience": exp,
        "financial_capability": fin,
        "location_logistics": loc,
        "available_capacity": cap,
    }
    total_w = sum(weights.values()) or 100
    score = round(sum(factors[k] * weights.get(k, 0) for k in factors) / total_w, 1)
    return {
        "vendor_id": vendor.get("vendor_id") or vendor.get("company_id"),
        "company_name": vendor.get("company_name"),
        "state": vendor.get("state"),
        "verification_status": vendor.get("verification_status", "pending_verification"),
        "score": score,
        "factors": factors,
        "explanation": f"Process match ({tech}/100), machinery ({mach}/100), certifications ({cert}/100). Advisory only — buyer selection required.",
    }


async def _gather_candidates(db) -> list[dict[str, Any]]:
    vendors = await db.vendors.find({"verification_status": "verified"}, {"_id": 0}).limit(200).to_list(length=200)
    companies = await db.companies.find({"verification_status": "verified"}, {"_id": 0}).limit(200).to_list(length=200)
    seen = {v["vendor_id"] for v in vendors}
    for c in companies:
        cid = c.get("company_id")
        if cid and cid not in seen:
            vendors.append({**c, "vendor_id": cid})
    return vendors


@router.post("/requirements/{req_id}/match")
async def run_match(req_id: str, request: Request, payload: MatchWeightsPayload | None = None, db=Depends(get_db), user=Depends(get_current_user)):
    req = await find_requirement_authorized(db, req_id, user)
    weights = (payload.weights if payload and payload.weights else DEFAULT_WEIGHTS)
    limit = payload.limit if payload else 10
    candidates = await _gather_candidates(db)
    ranked = sorted([_score_vendor(req, v, weights) for v in candidates], key=lambda x: x["score"], reverse=True)[:limit]
    now = utc_now()
    result_id = new_id("MTH")
    doc = {
        "result_id": result_id,
        "requirement_id": req.get("requirement_id") or str(req["_id"]),
        "owner_id": str(user["_id"]),
        "weights": weights,
        "matches": ranked,
        "shortlisted_vendor_ids": [],
        "feedback": [],
        "engine": "deterministic_weighted_v1",
        "advisory_only": True,
        "created_at": now,
        "updated_at": now,
    }
    await db.match_results.insert_one(doc)
    await append_audit_event(db, action="matching.executed", actor=user, entity_type="match_result", entity_id=result_id, details={"requirement_id": doc["requirement_id"], "count": len(ranked)})
    return success(request, {"result": serialize_doc(doc)})


@router.get("/requirements/{req_id}/results")
async def requirement_match_results(req_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    req = await find_requirement_authorized(db, req_id, user)
    rid = req.get("requirement_id") or str(req["_id"])
    rows = await db.match_results.find({"requirement_id": rid}, {"_id": 0}).sort("created_at", -1).limit(50).to_list(length=50)
    return success(request, serialize_docs(rows))


@router.get("/results/{result_id}")
async def get_match_result(result_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.match_results.find_one({"result_id": result_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Match result not found")
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    return success(request, {"result": serialize_doc(doc)})


@router.post("/results/{result_id}/recalculate")
async def recalculate_match(result_id: str, request: Request, payload: MatchWeightsPayload | None = None, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.match_results.find_one({"result_id": result_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Match result not found")
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    req = await find_requirement_authorized(db, doc["requirement_id"], user)
    weights = payload.weights if payload and payload.weights else doc.get("weights", DEFAULT_WEIGHTS)
    candidates = await _gather_candidates(db)
    ranked = sorted([_score_vendor(req, v, weights) for v in candidates], key=lambda x: x["score"], reverse=True)[: (payload.limit if payload else 10)]
    updated = await db.match_results.find_one_and_update(
        {"result_id": result_id},
        {"$set": {"weights": weights, "matches": ranked, "updated_at": utc_now()}},
        return_document=ReturnDocument.AFTER,
    )
    return success(request, {"result": serialize_doc(updated)})


@router.post("/results/{result_id}/feedback", status_code=status.HTTP_201_CREATED)
async def match_feedback(result_id: str, payload: MatchFeedbackPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.match_results.find_one({"result_id": result_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Match result not found")
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    entry = {"user_id": user["user_id"], "useful": payload.useful, "comments": payload.comments, "created_at": utc_now()}
    await db.match_results.update_one({"result_id": result_id}, {"$push": {"feedback": entry}})
    await db.ai_feedback.insert_one({**entry, "result_id": result_id})
    return success(request, {"result_id": result_id, "recorded": True})


@router.post("/requirements/{req_id}/explain")
async def explain_matches(req_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    req = await find_requirement_authorized(db, req_id, user)
    rid = req.get("requirement_id") or str(req["_id"])
    latest = await db.match_results.find_one({"requirement_id": rid}, sort=[("created_at", -1)])
    if latest is None:
        raise HTTPException(status_code=404, detail="Run matchmaking first before requesting an explanation")
    return success(request, {
        "requirement_id": rid,
        "weights": latest.get("weights", DEFAULT_WEIGHTS),
        "methodology": "Deterministic weighted multi-factor scoring. Amazon Bedrock narrative explanations are not configured.",
        "top_matches": serialize_docs(latest.get("matches", [])[:5]),
    })


@router.post("/requirements/{req_id}/shortlist")
async def shortlist_vendors(req_id: str, payload: ShortlistPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    req = await find_requirement_authorized(db, req_id, user)
    rid = req.get("requirement_id") or str(req["_id"])
    await db.match_results.update_many({"requirement_id": rid}, {"$set": {"shortlisted_vendor_ids": payload.vendor_ids, "updated_at": utc_now()}})
    await db.requirements.update_one({"_id": req["_id"]}, {"$set": {"shortlisted_vendor_ids": payload.vendor_ids, "updated_at": utc_now()}})
    await append_audit_event(db, action="matching.shortlisted", actor=user, entity_type="requirement", entity_id=rid, details={"vendor_ids": payload.vendor_ids})
    return success(request, {"requirement_id": rid, "shortlisted_vendor_ids": payload.vendor_ids})
