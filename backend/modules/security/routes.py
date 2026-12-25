"""Module 24: Security & Audit (/api/v1/security) with real hash-chain verification."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from pymongo import ReturnDocument

from backend.core.helpers import append_audit_event, new_id, paginate_collection, serialize_doc, serialize_docs, serialize_value, sha256_json, utc_now
from backend.database import get_db
from backend.middleware.permissions import require_roles
from backend.utils.responses import success

router = APIRouter()
SEC_ROLES = ("administrator", "security_officer", "auditor")


class RiskAssessmentPayload(BaseModel):
    entity_type: str = Field(min_length=2, max_length=60)
    entity_id: str = Field(min_length=2, max_length=100)
    risk_score: int = Field(ge=0, le=100)
    notes: str = Field(default="", max_length=2000)


class RevokeSessionsPayload(BaseModel):
    user_id: str = Field(min_length=2, max_length=100)
    reason: str = Field(default="security_response", max_length=500)


@router.get("/events")
async def security_events(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=30, ge=1, le=100), db=Depends(get_db), user=Depends(require_roles(*SEC_ROLES))):
    rows, total = await paginate_collection(db.audit_events, {}, page=page, limit=limit, sort_field="sequence")
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.get("/alerts")
async def security_alerts(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(require_roles(*SEC_ROLES))):
    rows, total = await paginate_collection(db.security_alerts, {}, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.post("/alerts/{alert_id}/acknowledge")
async def ack_alert(alert_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles("administrator", "security_officer"))):
    updated = await db.security_alerts.find_one_and_update({"alert_id": alert_id}, {"$set": {"acknowledged": True, "acknowledged_by": user["user_id"], "acknowledged_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    if updated is None:
        raise HTTPException(status_code=404, detail="Security alert not found")
    return success(request, {"alert": serialize_doc(updated)})


@router.post("/access/review")
async def access_review(request: Request, db=Depends(get_db), user=Depends(require_roles("administrator", "security_officer"))):
    admins = await db.users.count_documents({"$or": [{"account_type": "administrator"}, {"roles": "administrator"}]})
    active_sessions = await db.sessions.count_documents({"revokedAt": None})
    suspended = await db.users.count_documents({"account_status": "suspended"})
    report = {"reviewed_by": user["user_id"], "administrators_count": admins, "active_sessions_count": active_sessions, "suspended_users_count": suspended, "reviewed_at": utc_now().isoformat().replace("+00:00", "Z")}
    await append_audit_event(db, action="security.access_review.completed", actor=user, entity_type="security", entity_id="access_review", details=report)
    return success(request, report)


@router.get("/access/logs")
async def access_logs(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=30, ge=1, le=100), db=Depends(get_db), user=Depends(require_roles(*SEC_ROLES))):
    rows, total = await paginate_collection(db.audit_events, {"action": {"$regex": "^(auth|vault\\.access|user)"}}, page=page, limit=limit, sort_field="sequence")
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.post("/risk/assessments", status_code=status.HTTP_201_CREATED)
async def create_risk_assessment(payload: RiskAssessmentPayload, request: Request, db=Depends(get_db), user=Depends(require_roles("administrator", "security_officer"))):
    aid = new_id("RSK")
    level = "high" if payload.risk_score >= 70 else "medium" if payload.risk_score >= 40 else "low"
    doc = {**payload.model_dump(), "assessment_id": aid, "risk_level": level, "assessed_by": user["user_id"], "created_at": utc_now()}
    await db.risk_assessments.insert_one(doc)
    return success(request, {"assessment": serialize_doc(doc)})


@router.get("/risk/transactions")
async def risk_transactions(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(require_roles(*SEC_ROLES))):
    rows, total = await paginate_collection(db.risk_assessments, {}, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.post("/sessions/revoke")
async def revoke_compromised_sessions(payload: RevokeSessionsPayload, request: Request, db=Depends(get_db), user=Depends(require_roles("administrator", "security_officer"))):
    target = await db.users.find_one({"user_id": payload.user_id}, {"_id": 1})
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    res = await db.sessions.update_many({"userId": target["_id"], "revokedAt": None}, {"$set": {"revokedAt": utc_now()}})
    await append_audit_event(db, action="security.sessions.revoked", actor=user, entity_type="user", entity_id=payload.user_id, details={"count": res.modified_count, "reason": payload.reason})
    return success(request, {"user_id": payload.user_id, "revoked_count": res.modified_count})


@router.get("/audit/events")
async def audit_events(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=50, ge=1, le=200), db=Depends(get_db), user=Depends(require_roles(*SEC_ROLES))):
    rows, total = await paginate_collection(db.audit_events, {}, page=page, limit=limit, sort_field="sequence")
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.get("/audit/reports")
async def audit_reports(request: Request, db=Depends(get_db), user=Depends(require_roles(*SEC_ROLES))):
    total = await db.audit_events.count_documents({})
    latest = await db.audit_events.find_one({}, {"_id": 0}, sort=[("sequence", -1)])
    return success(request, {"total_events": total, "latest_event": serialize_doc(latest)})


@router.post("/audit/verify")
async def verify_audit_chain(request: Request, db=Depends(get_db), user=Depends(require_roles(*SEC_ROLES))):
    events = await db.audit_events.find({}, {"_id": 0}).sort("sequence", 1).to_list(length=5000)
    expected_prev = "GENESIS"
    broken_at = None
    for evt in events:
        if evt.get("previous_hash") != expected_prev:
            broken_at = evt.get("event_id")
            break
        body = {
            "event_id": evt["event_id"],
            "sequence": evt["sequence"],
            "action": evt["action"],
            "actor_id": evt["actor_id"],
            "actor_user_id": evt.get("actor_user_id"),
            "actor_role": evt.get("actor_role"),
            "entity_type": evt["entity_type"],
            "entity_id": evt["entity_id"],
            "details": serialize_value(evt.get("details", {})),
            "previous_hash": evt["previous_hash"],
            "created_at": serialize_value(evt["created_at"]),
        }
        recomputed = sha256_json(body)
        if recomputed != evt.get("event_hash"):
            broken_at = evt.get("event_id")
            break
        expected_prev = evt["event_hash"]
    return success(request, {"integrity_valid": broken_at is None, "events_checked": len(events), "broken_at_event_id": broken_at, "head_hash": expected_prev})
