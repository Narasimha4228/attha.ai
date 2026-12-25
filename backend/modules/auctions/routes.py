"""Module 08: Reverse Auction & Bidding (/api/v1/auctions)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from pymongo import ReturnDocument

from backend.core.constants import ADMIN_ROLES, VENDOR_ROLES
from backend.core.helpers import append_audit_event, check_owner_or_role, is_admin, new_id, paginate_collection, serialize_doc, serialize_docs, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.middleware.permissions import require_roles
from backend.utils.responses import success

router = APIRouter()


class AuctionCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=4000)
    requirement_id: str = Field(min_length=2, max_length=100)
    bid_deadline: datetime
    ceiling_amount_paise: int | None = Field(default=None, gt=0)
    minimum_decrement_paise: int = Field(default=100, ge=0)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    auction_type: str = Field(default="reverse_sealed", max_length=40)


class InviteBiddersPayload(BaseModel):
    vendor_ids: list[str] = Field(min_length=1, max_length=100)


class BidCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    amount_paise: int = Field(gt=0)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    technical_response: str = Field(default="", max_length=4000)
    vendor_id: str | None = Field(default=None, max_length=80)


class ExtendPayload(BaseModel):
    new_deadline: datetime
    reason: str = Field(default="", max_length=1000)


class AwardPayload(BaseModel):
    bid_id: str = Field(min_length=2, max_length=100)
    justification: str = Field(default="", max_length=2000)


async def _get_auction(db, auction_id: str) -> dict[str, Any]:
    doc = await db.auctions.find_one({"auction_id": auction_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Auction not found")
    return doc


async def _log_auction_event(db, auction_id: str, event: str, user: dict[str, Any], details: dict[str, Any] | None = None):
    await db.auction_events.insert_one({
        "event_id": new_id("AEV"),
        "auction_id": auction_id,
        "event": event,
        "actor_user_id": user["user_id"],
        "details": details or {},
        "created_at": utc_now(),
    })


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_auction(payload: AuctionCreate, request: Request, db=Depends(get_db), user=Depends(require_roles("buyer", "administrator"))):
    now = utc_now()
    auction_id = new_id("AUC")
    doc = {
        **payload.model_dump(),
        "auction_id": auction_id,
        "owner_id": str(user["_id"]),
        "owner_user_id": user["user_id"],
        "status": "draft",
        "invited_vendor_ids": [],
        "awarded_bid_id": None,
        "created_at": now,
        "updated_at": now,
    }
    await db.auctions.insert_one(doc)
    await _log_auction_event(db, auction_id, "created", user)
    await append_audit_event(db, action="auction.created", actor=user, entity_type="auction", entity_id=auction_id)
    return success(request, {"auction": serialize_doc(doc)})


@router.get("")
async def list_auctions(
    request: Request,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    auction_status: str | None = Query(default=None, alias="status"),
    db=Depends(get_db),
    user=Depends(get_current_user),
):
    query: dict[str, Any] = {}
    if auction_status:
        query["status"] = auction_status
    if not is_admin(user) and user.get("account_type") != "auditor":
        if user.get("account_type") in VENDOR_ROLES:
            query["status"] = {"$in": ["open", "closed", "awarded"]}
        else:
            query["owner_id"] = str(user["_id"])
    rows, total = await paginate_collection(db.auctions, query, page=page, limit=limit)
    return success(request, rows, {"total": total, "page": page, "limit": limit})


@router.get("/{auction_id}")
async def get_auction(auction_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_auction(db, auction_id)
    if not is_admin(user) and doc.get("owner_id") != str(user["_id"]) and user.get("account_type") not in {*VENDOR_ROLES, "auditor"}:
        raise HTTPException(status_code=403, detail="Not authorized to view this auction")
    return success(request, {"auction": serialize_doc(doc)})


@router.post("/{auction_id}/invite")
async def invite_bidders(auction_id: str, payload: InviteBiddersPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_auction(db, auction_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    await db.auctions.update_one({"auction_id": auction_id}, {"$addToSet": {"invited_vendor_ids": {"$each": payload.vendor_ids}}, "$set": {"updated_at": utc_now()}})
    await _log_auction_event(db, auction_id, "bidders_invited", user, {"count": len(payload.vendor_ids)})
    return success(request, {"auction_id": auction_id, "invited_vendor_ids": payload.vendor_ids})


@router.post("/{auction_id}/start")
async def start_auction(auction_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_auction(db, auction_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    if doc.get("status") != "draft":
        raise HTTPException(status_code=409, detail="Only draft auctions can be started")
    updated = await db.auctions.find_one_and_update({"auction_id": auction_id}, {"$set": {"status": "open", "started_at": utc_now(), "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    await _log_auction_event(db, auction_id, "started", user)
    await append_audit_event(db, action="auction.started", actor=user, entity_type="auction", entity_id=auction_id)
    return success(request, {"auction": serialize_doc(updated)})


@router.post("/{auction_id}/bids", status_code=status.HTTP_201_CREATED)
async def submit_bid(auction_id: str, payload: BidCreate, request: Request, db=Depends(get_db), user=Depends(require_roles(*VENDOR_ROLES))):
    doc = await _get_auction(db, auction_id)
    if doc.get("status") != "open":
        raise HTTPException(status_code=409, detail="This auction is not open for bids")
    if doc.get("owner_id") == str(user["_id"]):
        raise HTTPException(status_code=403, detail="Auction owner cannot bid on their own auction")
    deadline = doc.get("bid_deadline")
    if deadline and deadline < utc_now():
        raise HTTPException(status_code=409, detail="Auction bidding deadline has passed")
    if doc.get("ceiling_amount_paise") and payload.amount_paise > doc["ceiling_amount_paise"]:
        raise HTTPException(status_code=422, detail="Bid exceeds auction ceiling amount")
    now = utc_now()
    bid_id = new_id("BID")
    bid = {
        "bid_id": bid_id,
        "auction_id": auction_id,
        "owner_id": str(user["_id"]),
        "bidder_user_id": user["user_id"],
        "vendor_id": payload.vendor_id or user.get("company_id") or user["user_id"],
        "amount_paise": payload.amount_paise,
        "currency": payload.currency,
        "technical_response": payload.technical_response,
        "revision": 1,
        "revisions": [],
        "created_at": now,
        "updated_at": now,
    }
    await db.bids.insert_one(bid)
    await _log_auction_event(db, auction_id, "bid_submitted", user, {"bid_id": bid_id})
    return success(request, {"bid": serialize_doc(bid)})


@router.get("/{auction_id}/bids")
async def list_bids(auction_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_auction(db, auction_id)
    is_owner_or_priv = is_admin(user) or user.get("account_type") == "auditor" or doc.get("owner_id") == str(user["_id"])
    query: dict[str, Any] = {"auction_id": auction_id}
    if not is_owner_or_priv:
        # Strict bidder confidentiality: vendors see ONLY their own bids.
        query["owner_id"] = str(user["_id"])
    rows = await db.bids.find(query, {"_id": 0}).sort("amount_paise", 1).to_list(length=200)
    return success(request, serialize_docs(rows))


@router.post("/{auction_id}/bids/{bid_id}/revise")
async def revise_bid(auction_id: str, bid_id: str, payload: BidCreate, request: Request, db=Depends(get_db), user=Depends(require_roles(*VENDOR_ROLES))):
    doc = await _get_auction(db, auction_id)
    if doc.get("status") != "open":
        raise HTTPException(status_code=409, detail="Auction is not open for bid revisions")
    bid = await db.bids.find_one({"auction_id": auction_id, "bid_id": bid_id})
    if bid is None:
        raise HTTPException(status_code=404, detail="Bid not found")
    check_owner_or_role(bid, user, allowed_roles=ADMIN_ROLES)
    if payload.amount_paise >= bid["amount_paise"]:
        raise HTTPException(status_code=422, detail="Reverse auction revision must be lower than your previous bid")
    now = utc_now()
    prev = {"amount_paise": bid["amount_paise"], "revision": bid.get("revision", 1), "revised_at": now}
    updated = await db.bids.find_one_and_update(
        {"bid_id": bid_id},
        {
            "$set": {"amount_paise": payload.amount_paise, "technical_response": payload.technical_response or bid.get("technical_response", ""), "updated_at": now},
            "$inc": {"revision": 1},
            "$push": {"revisions": prev},
        },
        return_document=ReturnDocument.AFTER,
    )
    await _log_auction_event(db, auction_id, "bid_revised", user, {"bid_id": bid_id})
    return success(request, {"bid": serialize_doc(updated)})


@router.get("/{auction_id}/ranking")
async def bid_ranking(auction_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_auction(db, auction_id)
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "auditor"))
    bids = await db.bids.find({"auction_id": auction_id}, {"_id": 0}).sort("amount_paise", 1).to_list(length=200)
    ranking = [{"rank": idx + 1, "bid_id": b["bid_id"], "vendor_id": b["vendor_id"], "amount_paise": b["amount_paise"], "currency": b.get("currency", "INR"), "revision": b.get("revision", 1)} for idx, b in enumerate(bids)]
    return success(request, ranking)


@router.post("/{auction_id}/extend")
async def extend_auction(auction_id: str, payload: ExtendPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_auction(db, auction_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    updated = await db.auctions.find_one_and_update({"auction_id": auction_id}, {"$set": {"bid_deadline": payload.new_deadline, "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    await _log_auction_event(db, auction_id, "extended", user, {"reason": payload.reason, "new_deadline": payload.new_deadline.isoformat()})
    return success(request, {"auction": serialize_doc(updated)})


@router.post("/{auction_id}/close")
async def close_auction(auction_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_auction(db, auction_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    updated = await db.auctions.find_one_and_update({"auction_id": auction_id}, {"$set": {"status": "closed", "closed_at": utc_now(), "updated_at": utc_now()}}, return_document=ReturnDocument.AFTER)
    await _log_auction_event(db, auction_id, "closed", user)
    await append_audit_event(db, action="auction.closed", actor=user, entity_type="auction", entity_id=auction_id)
    return success(request, {"auction": serialize_doc(updated)})


@router.post("/{auction_id}/award")
async def award_auction(auction_id: str, payload: AwardPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_auction(db, auction_id)
    check_owner_or_role(doc, user, allowed_roles=ADMIN_ROLES)
    bid = await db.bids.find_one({"auction_id": auction_id, "bid_id": payload.bid_id})
    if bid is None:
        raise HTTPException(status_code=404, detail="Selected bid not found in this auction")
    now = utc_now()
    updated = await db.auctions.find_one_and_update(
        {"auction_id": auction_id},
        {"$set": {"status": "awarded", "awarded_bid_id": payload.bid_id, "awarded_vendor_id": bid["vendor_id"], "award_justification": payload.justification, "awarded_at": now, "updated_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    await _log_auction_event(db, auction_id, "awarded", user, {"bid_id": payload.bid_id, "vendor_id": bid["vendor_id"]})
    await append_audit_event(db, action="auction.awarded", actor=user, entity_type="auction", entity_id=auction_id, details={"bid_id": payload.bid_id, "vendor_id": bid["vendor_id"]})
    return success(request, {"auction": serialize_doc(updated)})


@router.get("/{auction_id}/audit")
async def auction_audit(auction_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await _get_auction(db, auction_id)
    check_owner_or_role(doc, user, allowed_roles=(*ADMIN_ROLES, "auditor"))
    rows = await db.auction_events.find({"auction_id": auction_id}, {"_id": 0}).sort("created_at", -1).limit(200).to_list(length=200)
    return success(request, serialize_docs(rows))
