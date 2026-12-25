"""Modules 17–20: Payments/UPI, Beneficiaries, Commissions, Settlements, Double-Entry Ledger, Refunds & Disputes.

All monetary values are strictly integer paise (INR).
External UPI/bank execution endpoints return 503 until a licensed payment aggregator is configured.
Payment authorization enforces independent completed milestone approvals.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pymongo import ReturnDocument

from backend.core.constants import ADMIN_ROLES, FINANCE_ROLES
from backend.core.helpers import append_audit_event, check_owner_or_role, is_admin, new_id, paginate_collection, serialize_doc, serialize_docs, serialize_value, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.middleware.permissions import require_roles
from backend.utils.responses import success

payments_router = APIRouter()
beneficiaries_router = APIRouter()
commissions_router = APIRouter()
settlements_router = APIRouter()
ledger_router = APIRouter()
refunds_router = APIRouter()
disputes_router = APIRouter()


class PaymentOrderCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    project_id: str = Field(min_length=2, max_length=100)
    milestone_id: str | None = Field(default=None, max_length=100)
    beneficiary_id: str | None = Field(default=None, max_length=100)
    amount_paise: int = Field(gt=0)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    idempotency_key: str | None = Field(default=None, max_length=120)
    description: str = Field(default="", max_length=1000)


class BeneficiaryCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    vendor_id: str = Field(min_length=2, max_length=100)
    account_holder_name: str = Field(min_length=2, max_length=160)
    bank_name: str = Field(min_length=2, max_length=160)
    account_last4: str = Field(pattern=r"^\d{4}$")
    ifsc: str = Field(pattern=r"^[A-Z]{4}0[A-Z0-9]{6}$")
    upi_vpa: str | None = Field(default=None, max_length=120)


class BeneficiaryUpdate(BaseModel):
    account_holder_name: str | None = Field(default=None, max_length=160)
    upi_vpa: str | None = Field(default=None, max_length=120)


class CommissionRuleCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    rate_bps: int = Field(ge=0, le=5000, description="Basis points (100 bps = 1%)")
    flat_fee_paise: int = Field(default=0, ge=0)
    category: str = Field(default="default", max_length=80)


class CommissionRuleUpdate(BaseModel):
    name: str | None = None
    rate_bps: int | None = Field(default=None, ge=0, le=5000)
    flat_fee_paise: int | None = Field(default=None, ge=0)
    active: bool | None = None


class CommissionCalcPayload(BaseModel):
    amount_paise: int = Field(gt=0)
    rule_id: str | None = None
    payment_order_id: str | None = None


class CommissionAdjustmentPayload(BaseModel):
    payment_order_id: str | None = None
    amount_paise: int
    reason: str = Field(min_length=5, max_length=1000)


class SettlementCreate(BaseModel):
    payment_order_id: str = Field(min_length=2, max_length=100)
    beneficiary_id: str = Field(min_length=2, max_length=100)
    gross_amount_paise: int = Field(gt=0)
    commission_paise: int = Field(default=0, ge=0)
    notes: str = Field(default="", max_length=1000)


class JournalLine(BaseModel):
    account_code: str = Field(min_length=2, max_length=20)
    debit_paise: int = Field(default=0, ge=0)
    credit_paise: int = Field(default=0, ge=0)
    memo: str = Field(default="", max_length=300)


class JournalCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    description: str = Field(min_length=4, max_length=500)
    reference_type: str = Field(default="manual", max_length=60)
    reference_id: str | None = Field(default=None, max_length=100)
    lines: list[JournalLine] = Field(min_length=2, max_length=50)

    @model_validator(mode="after")
    def verify_balanced(self):
        debit = sum(line.debit_paise for line in self.lines)
        credit = sum(line.credit_paise for line in self.lines)
        if debit <= 0 or debit != credit:
            raise ValueError(f"Journal must be balanced and non-zero (debit={debit}, credit={credit})")
        return self


class RefundCreate(BaseModel):
    payment_order_id: str = Field(min_length=2, max_length=100)
    amount_paise: int = Field(gt=0)
    reason: str = Field(min_length=5, max_length=2000)


class DisputeCreate(BaseModel):
    reference_type: str = Field(min_length=2, max_length=60)
    reference_id: str = Field(min_length=2, max_length=100)
    title: str = Field(min_length=4, max_length=160)
    description: str = Field(min_length=10, max_length=4000)
    claim_amount_paise: int = Field(default=0, ge=0)


class DisputeNotePayload(BaseModel):
    text: str = Field(min_length=2, max_length=2000)


class DisputeAssignPayload(BaseModel):
    investigator_user_id: str = Field(min_length=2, max_length=100)


class DisputeResolvePayload(BaseModel):
    resolution: str = Field(min_length=5, max_length=4000)
    outcome: Literal["buyer_favor", "vendor_favor", "split", "dismissed"]


# --- Payments ---
@payments_router.post("/orders", status_code=status.HTTP_201_CREATED)
async def create_payment_order(payload: PaymentOrderCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("buyer", *FINANCE_ROLES))):
    if payload.idempotency_key:
        existing = await db.payment_orders.find_one({"idempotency_key": payload.idempotency_key})
        if existing:
            return success(request, {"payment_order": serialize_doc(existing), "idempotent_replay": True})
    now = utc_now()
    pid = new_id("PAY")
    doc = {
        **payload.model_dump(),
        "payment_order_id": pid,
        "owner_id": str(user["_id"]),
        "status": "draft",
        "financially_authorized": False,
        "provider_status": "not_configured",
        "created_at": now,
        "updated_at": now,
    }
    await db.payment_orders.insert_one(doc)
    await append_audit_event(db, action="payment.order.created", actor=user, entity_type="payment_order", entity_id=pid, details={"amount_paise": payload.amount_paise})
    return success(request, {"payment_order": serialize_doc(doc)})


@payments_router.get("/orders")
async def list_payment_orders(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(get_current_user)):
    query = {} if (is_admin(user) or user.get("account_type") in {*FINANCE_ROLES, "auditor"}) else {"owner_id": str(user["_id"])}
    rows, total = await paginate_collection(db.payment_orders, query, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@payments_router.get("/history")
async def payment_history(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(get_current_user)):
    query = {} if (is_admin(user) or user.get("account_type") in {*FINANCE_ROLES, "auditor"}) else {"owner_id": str(user["_id"])}
    rows, total = await paginate_collection(db.payment_orders, query, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@payments_router.get("/orders/{payment_id}")
async def get_payment_order(payment_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.payment_orders.find_one({"payment_order_id": payment_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Payment order not found")
    check_owner_or_role(doc, user, allowed_roles=(*FINANCE_ROLES, "auditor"))
    return success(request, {"payment_order": serialize_doc(doc)})


@payments_router.post("/orders/{payment_id}/authorize")
async def authorize_payment_order(payment_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES))):
    doc = await db.payment_orders.find_one({"payment_order_id": payment_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Payment order not found")
    if doc.get("milestone_id"):
        # CRITICAL RULE: Payment authorization requires completed independent milestone approvals.
        approvals = await db.milestone_approvals.find({"milestone_id": doc["milestone_id"]}).to_list(length=50)
        if not approvals or any(a.get("status") != "approved" for a in approvals):
            raise HTTPException(
                status_code=409,
                detail="All required milestone approvals must be completed independently before financial authorization",
            )
    now = utc_now()
    updated = await db.payment_orders.find_one_and_update(
        {"payment_order_id": payment_id},
        {"$set": {"status": "authorized", "financially_authorized": True, "authorized_by": user["user_id"], "authorized_at": now, "updated_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    await append_audit_event(db, action="payment.order.authorized", actor=user, entity_type="payment_order", entity_id=payment_id)
    return success(request, {"payment_order": serialize_doc(updated), "provider_notice": "Payment execution requires a configured UPI/payment aggregator."})


@payments_router.post("/upi/intent")
async def create_upi_intent(user=Depends(require_roles("buyer", *FINANCE_ROLES))):
    raise HTTPException(status_code=503, detail="UPI payment aggregator provider is not configured")


@payments_router.post("/upi/qr")
async def create_upi_qr(user=Depends(require_roles("buyer", *FINANCE_ROLES))):
    raise HTTPException(status_code=503, detail="Dynamic UPI QR provider is not configured")


@payments_router.post("/webhooks/{provider}")
async def payment_webhook(provider: str):
    raise HTTPException(status_code=503, detail=f"Webhook signature verification for '{provider}' is not configured")


@payments_router.get("/{payment_id}/status")
async def payment_status(payment_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.payment_orders.find_one({"payment_order_id": payment_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Payment order not found")
    check_owner_or_role(doc, user, allowed_roles=(*FINANCE_ROLES, "auditor"))
    return success(request, {"payment_order_id": payment_id, "status": doc.get("status"), "financially_authorized": doc.get("financially_authorized", False), "provider_status": doc.get("provider_status", "not_configured")})


@payments_router.post("/{payment_id}/verify")
async def verify_payment(payment_id: str, user=Depends(require_roles(*FINANCE_ROLES))):
    raise HTTPException(status_code=503, detail="Payment provider verification API is not configured")


@payments_router.get("/{payment_id}/receipt")
async def payment_receipt(payment_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.payment_orders.find_one({"payment_order_id": payment_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Payment order not found")
    check_owner_or_role(doc, user, allowed_roles=(*FINANCE_ROLES, "auditor"))
    return success(request, {"receipt": serialize_doc(doc), "settlement_confirmed": False})


@payments_router.post("/{payment_id}/cancel")
async def cancel_payment(payment_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.payment_orders.find_one({"payment_order_id": payment_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Payment order not found")
    check_owner_or_role(doc, user, allowed_roles=FINANCE_ROLES)
    if doc.get("status") not in {"draft", "authorized"}:
        raise HTTPException(status_code=409, detail="Only draft or unexecuted payment orders can be cancelled")
    updated = await db.payment_orders.find_one_and_update({"payment_order_id": payment_id}, {"$set": {"status": "cancelled", "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    return success(request, {"payment_order": serialize_doc(updated)})


# --- Beneficiaries ---
@beneficiaries_router.post("", status_code=status.HTTP_201_CREATED)
async def register_beneficiary(payload: BeneficiaryCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("vendor", "manufacturer", *FINANCE_ROLES))):
    now = utc_now()
    bid = new_id("BEN")
    doc = {**payload.model_dump(), "beneficiary_id": bid, "owner_id": str(user["_id"]), "verification_status": "pending", "active": False, "created_at": now, "updated_at": now}
    await db.beneficiaries.insert_one(doc)
    await append_audit_event(db, action="beneficiary.registered", actor=user, entity_type="beneficiary", entity_id=bid)
    return success(request, {"beneficiary": serialize_doc(doc)})


@beneficiaries_router.get("")
async def list_beneficiaries(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(get_current_user)):
    query = {} if (is_admin(user) or user.get("account_type") in {*FINANCE_ROLES, "auditor"}) else {"owner_id": str(user["_id"])}
    rows, total = await paginate_collection(db.beneficiaries, query, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@beneficiaries_router.get("/{beneficiary_id}")
async def get_beneficiary(beneficiary_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.beneficiaries.find_one({"beneficiary_id": beneficiary_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Beneficiary not found")
    check_owner_or_role(doc, user, allowed_roles=(*FINANCE_ROLES, "auditor"))
    return success(request, {"beneficiary": serialize_doc(doc)})


@beneficiaries_router.post("/{beneficiary_id}/verify")
async def verify_beneficiary(beneficiary_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES))):
    updated = await db.beneficiaries.find_one_and_update({"beneficiary_id": beneficiary_id}, {"$set": {"verification_status": "verified", "verified_by": user["user_id"], "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    if updated is None:
        raise HTTPException(status_code=404, detail="Beneficiary not found")
    return success(request, {"beneficiary": serialize_doc(updated)})


@beneficiaries_router.patch("/{beneficiary_id}")
async def update_beneficiary(beneficiary_id: str, payload: BeneficiaryUpdate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.beneficiaries.find_one({"beneficiary_id": beneficiary_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Beneficiary not found")
    check_owner_or_role(doc, user, allowed_roles=FINANCE_ROLES)
    changes = payload.model_dump(exclude_none=True)
    changes["updated_at"] = utc_now()
    updated = await db.beneficiaries.find_one_and_update({"beneficiary_id": beneficiary_id}, {"$set": changes}, return_document=ReturnDocument.AFTER)
    return success(request, {"beneficiary": serialize_doc(updated)})


@beneficiaries_router.post("/{beneficiary_id}/activate")
async def activate_beneficiary(beneficiary_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES))):
    doc = await db.beneficiaries.find_one({"beneficiary_id": beneficiary_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Beneficiary not found")
    if doc.get("verification_status") != "verified":
        raise HTTPException(status_code=409, detail="Beneficiary must be verified before activation")
    updated = await db.beneficiaries.find_one_and_update({"beneficiary_id": beneficiary_id}, {"$set": {"active": True, "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    return success(request, {"beneficiary": serialize_doc(updated)})


@beneficiaries_router.post("/{beneficiary_id}/deactivate")
async def deactivate_beneficiary(beneficiary_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES))):
    updated = await db.beneficiaries.find_one_and_update({"beneficiary_id": beneficiary_id}, {"$set": {"active": False, "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    if updated is None:
        raise HTTPException(status_code=404, detail="Beneficiary not found")
    return success(request, {"beneficiary": serialize_doc(updated)})


# --- Commissions ---
@commissions_router.post("/rules", status_code=status.HTTP_201_CREATED)
async def create_commission_rule(payload: CommissionRuleCreate, request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES))):
    now = utc_now()
    doc = {**payload.model_dump(), "rule_id": new_id("CMR"), "active": True, "created_by": user["user_id"], "created_at": now, "updated_at": now}
    await db.commission_rules.insert_one(doc)
    return success(request, {"rule": serialize_doc(doc)})


@commissions_router.get("/rules")
async def list_commission_rules(request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES, "auditor"))):
    rows = await db.commission_rules.find({}, {"_id": 0}).sort("created_at", -1).limit(100).to_list(length=100)
    return success(request, serialize_docs(rows))


@commissions_router.patch("/rules/{rule_id}")
async def update_commission_rule(rule_id: str, payload: CommissionRuleUpdate, request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES))):
    changes = payload.model_dump(exclude_none=True)
    changes["updated_at"] = utc_now()
    updated = await db.commission_rules.find_one_and_update({"rule_id": rule_id}, {"$set": changes}, return_document=ReturnDocument.AFTER)
    if updated is None:
        raise HTTPException(status_code=404, detail="Commission rule not found")
    return success(request, {"rule": serialize_doc(updated)})


@commissions_router.post("/calculate")
async def calculate_commission(payload: CommissionCalcPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    rule = None
    if payload.rule_id:
        rule = await db.commission_rules.find_one({"rule_id": payload.rule_id})
    if rule is None:
        rule = await db.commission_rules.find_one({"active": True})
    rate_bps = int(rule["rate_bps"]) if rule else 250  # 2.5% default
    flat_paise = int(rule["flat_fee_paise"]) if rule else 0
    commission_paise = (payload.amount_paise * rate_bps) // 10000 + flat_paise
    return success(request, {
        "gross_amount_paise": payload.amount_paise,
        "rate_bps": rate_bps,
        "flat_fee_paise": flat_paise,
        "commission_paise": commission_paise,
        "net_vendor_paise": max(0, payload.amount_paise - commission_paise),
    })


@commissions_router.post("/accruals", status_code=status.HTTP_201_CREATED)
async def create_accrual(payload: CommissionCalcPayload, request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES))):
    calc = await calculate_commission(payload, request, db, user)
    data = calc["data"]
    acc_id = new_id("ACC")
    doc = {**data, "accrual_id": acc_id, "payment_order_id": payload.payment_order_id, "kind": "accrual", "created_by": user["user_id"], "created_at": utc_now()}
    await db.commission_accruals.insert_one(doc)
    await db.commission_ledger.insert_one({**doc})
    return success(request, {"accrual": serialize_doc(doc)})


@commissions_router.get("/accruals")
async def list_accruals(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES, "auditor"))):
    rows, total = await paginate_collection(db.commission_accruals, {}, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@commissions_router.get("/reports")
async def commission_reports(request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES, "auditor"))):
    rows = await db.commission_accruals.find({}, {"commission_paise": 1}).to_list(length=1000)
    total_paise = sum(int(r.get("commission_paise", 0)) for r in rows)
    return success(request, {"entries_count": len(rows), "total_commission_paise": total_paise})


@commissions_router.post("/adjustments", status_code=status.HTTP_201_CREATED)
async def create_adjustment(payload: CommissionAdjustmentPayload, request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES))):
    acc_id = new_id("CAD")
    doc = {"accrual_id": acc_id, "payment_order_id": payload.payment_order_id, "commission_paise": payload.amount_paise, "reason": payload.reason, "kind": "adjustment", "created_by": user["user_id"], "created_at": utc_now()}
    await db.commission_accruals.insert_one(doc)
    await append_audit_event(db, action="commission.adjusted", actor=user, entity_type="commission", entity_id=acc_id, details={"amount_paise": payload.amount_paise})
    return success(request, {"adjustment": serialize_doc(doc)})


# --- Settlements ---
@settlements_router.post("", status_code=status.HTTP_201_CREATED)
async def create_settlement(payload: SettlementCreate, request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES))):
    now = utc_now()
    sid = new_id("STL")
    net_paise = max(0, payload.gross_amount_paise - payload.commission_paise)
    doc = {**payload.model_dump(), "settlement_id": sid, "net_amount_paise": net_paise, "status": "pending_approval", "reconciled": False, "created_by": user["user_id"], "created_at": now, "updated_at": now}
    await db.settlement_records.insert_one(doc)
    await append_audit_event(db, action="settlement.created", actor=user, entity_type="settlement", entity_id=sid)
    return success(request, {"settlement": serialize_doc(doc)})


@settlements_router.get("")
async def list_settlements(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES, "auditor"))):
    rows, total = await paginate_collection(db.settlement_records, {}, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@settlements_router.get("/reports")
async def settlement_reports(request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES, "auditor"))):
    rows = await db.settlement_records.find({}, {"net_amount_paise": 1, "status": 1}).to_list(length=1000)
    return success(request, {"count": len(rows), "total_net_paise": sum(int(r.get("net_amount_paise", 0)) for r in rows)})


@settlements_router.get("/{settlement_id}")
async def get_settlement(settlement_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES, "auditor"))):
    doc = await db.settlement_records.find_one({"settlement_id": settlement_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Settlement not found")
    return success(request, {"settlement": serialize_doc(doc)})


@settlements_router.post("/{settlement_id}/approve")
async def approve_settlement(settlement_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles("finance_officer", "administrator"))):
    updated = await db.settlement_records.find_one_and_update({"settlement_id": settlement_id}, {"$set": {"status": "approved", "approved_by": user["user_id"], "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    if updated is None:
        raise HTTPException(status_code=404, detail="Settlement not found")
    await append_audit_event(db, action="settlement.approved", actor=user, entity_type="settlement", entity_id=settlement_id)
    return success(request, {"settlement": serialize_doc(updated)})


@settlements_router.get("/{settlement_id}/status")
async def settlement_status(settlement_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES, "auditor"))):
    doc = await db.settlement_records.find_one({"settlement_id": settlement_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Settlement not found")
    return success(request, {"settlement_id": settlement_id, "status": doc.get("status"), "reconciled": doc.get("reconciled", False)})


@settlements_router.post("/{settlement_id}/reconcile")
async def reconcile_settlement(settlement_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles("finance_officer", "administrator"))):
    updated = await db.settlement_records.find_one_and_update({"settlement_id": settlement_id}, {"$set": {"reconciled": True, "status": "reconciled", "reconciled_by": user["user_id"], "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    if updated is None:
        raise HTTPException(status_code=404, detail="Settlement not found")
    return success(request, {"settlement": serialize_doc(updated)})


# --- Double-Entry Append-Only Ledger ---
@ledger_router.post("/journals", status_code=status.HTTP_201_CREATED)
async def create_journal(payload: JournalCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("finance_officer", "administrator"))):
    now = utc_now()
    jid = new_id("JRN")
    total_paise = sum(line.debit_paise for line in payload.lines)
    doc = {
        "journal_id": jid,
        "description": payload.description,
        "reference_type": payload.reference_type,
        "reference_id": payload.reference_id,
        "lines": [line.model_dump() for line in payload.lines],
        "total_debit_paise": total_paise,
        "total_credit_paise": total_paise,
        "currency": "INR",
        "immutable": True,
        "created_by": user["user_id"],
        "created_at": now,
    }
    await db.journal_entries.insert_one(doc)
    await append_audit_event(db, action="ledger.journal.posted", actor=user, entity_type="journal", entity_id=jid, details={"total_paise": total_paise})
    return success(request, {"journal": serialize_doc(doc)})


@ledger_router.get("/journals")
async def list_journals(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES, "auditor"))):
    rows, total = await paginate_collection(db.journal_entries, {}, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@ledger_router.get("/journals/{journal_id}")
async def get_journal(journal_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES, "auditor"))):
    doc = await db.journal_entries.find_one({"journal_id": journal_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Journal entry not found")
    return success(request, {"journal": serialize_doc(doc)})


@ledger_router.get("/accounts")
async def list_accounts(request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES, "auditor"))):
    rows = await db.ledger_accounts.find({"active": True}, {"_id": 0}).sort("account_code", 1).to_list(length=200)
    return success(request, serialize_docs(rows))


@ledger_router.get("/accounts/{account_code}/balance")
async def account_balance(account_code: str, request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES, "auditor"))):
    journals = await db.journal_entries.find({"lines.account_code": account_code}, {"lines": 1}).to_list(length=5000)
    debit = 0
    credit = 0
    for j in journals:
        for line in j.get("lines", []):
            if line.get("account_code") == account_code:
                debit += int(line.get("debit_paise", 0))
                credit += int(line.get("credit_paise", 0))
    return success(request, {"account_code": account_code, "debit_paise": debit, "credit_paise": credit, "balance_paise": debit - credit})


@ledger_router.get("/transactions/{tx_id}")
async def get_transaction(tx_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES, "auditor"))):
    doc = await db.journal_entries.find_one({"journal_id": tx_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Ledger transaction not found")
    return success(request, {"transaction": serialize_doc(doc)})


@ledger_router.get("/trial-balance")
async def trial_balance(request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES, "auditor"))):
    journals = await db.journal_entries.find({}, {"lines": 1}).to_list(length=5000)
    totals: dict[str, dict[str, int]] = {}
    for j in journals:
        for line in j.get("lines", []):
            code = line.get("account_code", "UNKNOWN")
            bucket = totals.setdefault(code, {"debit_paise": 0, "credit_paise": 0})
            bucket["debit_paise"] += int(line.get("debit_paise", 0))
            bucket["credit_paise"] += int(line.get("credit_paise", 0))
    total_debit = sum(b["debit_paise"] for b in totals.values())
    total_credit = sum(b["credit_paise"] for b in totals.values())
    rows = [{"account_code": code, **vals, "net_paise": vals["debit_paise"] - vals["credit_paise"]} for code, vals in sorted(totals.items())]
    return success(request, {"accounts": rows, "total_debit_paise": total_debit, "total_credit_paise": total_credit, "balanced": total_debit == total_credit})


@ledger_router.get("/statements")
async def financial_statements(request: Request, db=Depends(get_db), user=Depends(require_roles(*FINANCE_ROLES, "auditor"))):
    tb = await trial_balance(request, db, user)
    return success(request, {"statement_type": "trial_balance_summary", "generated_at": utc_now().isoformat().replace("+00:00", "Z"), "summary": tb["data"]})


# --- Refunds ---
@refunds_router.post("", status_code=status.HTTP_201_CREATED)
async def create_refund(payload: RefundCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    now = utc_now()
    rid = new_id("RFD")
    doc = {**payload.model_dump(), "refund_id": rid, "owner_id": str(user["_id"]), "status": "requested", "created_at": now, "updated_at": now}
    await db.refund_requests.insert_one(doc)
    await append_audit_event(db, action="refund.requested", actor=user, entity_type="refund", entity_id=rid)
    return success(request, {"refund": serialize_doc(doc)})


@refunds_router.get("")
async def list_refunds(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(get_current_user)):
    query = {} if (is_admin(user) or user.get("account_type") in {*FINANCE_ROLES, "auditor"}) else {"owner_id": str(user["_id"])}
    rows, total = await paginate_collection(db.refund_requests, query, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@refunds_router.get("/{refund_id}")
async def get_refund(refund_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.refund_requests.find_one({"refund_id": refund_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Refund request not found")
    check_owner_or_role(doc, user, allowed_roles=(*FINANCE_ROLES, "auditor"))
    return success(request, {"refund": serialize_doc(doc)})


@refunds_router.post("/{refund_id}/approve")
async def approve_refund(refund_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles("finance_officer", "administrator"))):
    updated = await db.refund_requests.find_one_and_update({"refund_id": refund_id}, {"$set": {"status": "approved", "approved_by": user["user_id"], "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    if updated is None:
        raise HTTPException(status_code=404, detail="Refund request not found")
    return success(request, {"refund": serialize_doc(updated)})


@refunds_router.post("/{refund_id}/reject")
async def reject_refund(refund_id: str, request: Request, db=Depends(get_db), user=Depends(require_roles("finance_officer", "administrator"))):
    updated = await db.refund_requests.find_one_and_update({"refund_id": refund_id}, {"$set": {"status": "rejected", "rejected_by": user["user_id"], "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    if updated is None:
        raise HTTPException(status_code=404, detail="Refund request not found")
    return success(request, {"refund": serialize_doc(updated)})


@refunds_router.post("/{refund_id}/execute")
async def execute_refund(refund_id: str, user=Depends(require_roles("finance_officer", "administrator"))):
    raise HTTPException(status_code=503, detail="Payment aggregator refund execution provider is not configured")


@refunds_router.get("/{refund_id}/status")
async def refund_status(refund_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.refund_requests.find_one({"refund_id": refund_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Refund request not found")
    return success(request, {"refund_id": refund_id, "status": doc.get("status")})


# --- Disputes ---
@disputes_router.post("", status_code=status.HTTP_201_CREATED)
async def open_dispute(payload: DisputeCreate, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    now = utc_now()
    did = new_id("DSP")
    doc = {**payload.model_dump(), "dispute_id": did, "owner_id": str(user["_id"]), "status": "open", "evidence": [], "comments": [], "investigator_user_id": None, "created_at": now, "updated_at": now}
    await db.disputes.insert_one(doc)
    await append_audit_event(db, action="dispute.opened", actor=user, entity_type="dispute", entity_id=did)
    return success(request, {"dispute": serialize_doc(doc)})


@disputes_router.get("")
async def list_disputes(request: Request, page: int = Query(default=1, ge=1), limit: int = Query(default=20, ge=1, le=100), db=Depends(get_db), user=Depends(get_current_user)):
    query = {} if (is_admin(user) or user.get("account_type") in {"auditor", "finance_officer"}) else {"owner_id": str(user["_id"])}
    rows, total = await paginate_collection(db.disputes, query, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@disputes_router.get("/{dispute_id}")
async def get_dispute(dispute_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.disputes.find_one({"dispute_id": dispute_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Dispute not found")
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "auditor", "finance_officer"))
    return success(request, {"dispute": serialize_doc(doc)})


@disputes_router.post("/{dispute_id}/evidence")
async def add_dispute_evidence(dispute_id: str, payload: DisputeNotePayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.disputes.find_one({"dispute_id": dispute_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Dispute not found")
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "auditor"))
    entry = {"evidence_id": new_id("DEV", 8), "text": payload.text, "by": user["user_id"], "at": utc_now()}
    await db.disputes.update_one({"dispute_id": dispute_id}, {"$push": {"evidence": entry}, "$set": {"updated_at": utc_now()}})
    return success(request, {"evidence": serialize_value(entry)})


@disputes_router.post("/{dispute_id}/comments")
async def add_dispute_comment(dispute_id: str, payload: DisputeNotePayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.disputes.find_one({"dispute_id": dispute_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Dispute not found")
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "auditor"))
    entry = {"comment_id": new_id("CMT", 8), "text": payload.text, "by": user["user_id"], "at": utc_now()}
    await db.disputes.update_one({"dispute_id": dispute_id}, {"$push": {"comments": entry}, "$set": {"updated_at": utc_now()}})
    return success(request, {"comment": serialize_value(entry)})


@disputes_router.post("/{dispute_id}/assign")
async def assign_dispute(dispute_id: str, payload: DisputeAssignPayload, request: Request, db=Depends(get_db), user=Depends(require_roles("administrator"))):
    updated = await db.disputes.find_one_and_update({"dispute_id": dispute_id}, {"$set": {"investigator_user_id": payload.investigator_user_id, "status": "investigating", "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    if updated is None:
        raise HTTPException(status_code=404, detail="Dispute not found")
    return success(request, {"dispute": serialize_doc(updated)})


@disputes_router.post("/{dispute_id}/resolve")
async def resolve_dispute(dispute_id: str, payload: DisputeResolvePayload, request: Request, db=Depends(get_db), user=Depends(require_roles("administrator", "auditor"))):
    updated = await db.disputes.find_one_and_update({"dispute_id": dispute_id}, {"$set": {"status": "resolved", "resolution": payload.resolution, "outcome": payload.outcome, "resolved_by": user["user_id"], "resolved_at": utc_now(), "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    if updated is None:
        raise HTTPException(status_code=404, detail="Dispute not found")
    await append_audit_event(db, action="dispute.resolved", actor=user, entity_type="dispute", entity_id=dispute_id, details={"outcome": payload.outcome})
    return success(request, {"dispute": serialize_doc(updated)})


@disputes_router.post("/{dispute_id}/appeal")
async def appeal_dispute(dispute_id: str, payload: DisputeNotePayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.disputes.find_one({"dispute_id": dispute_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Dispute not found")
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    updated = await db.disputes.find_one_and_update({"dispute_id": dispute_id}, {"$set": {"status": "appealed", "appeal_reason": payload.text, "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    return success(request, {"dispute": serialize_doc(updated)})
