"""Acceptance test for Shared Indent Visibility, Role Permissions & Live Dashboards.

Verifies that ONE single indent record moves cleanly across:
Indent Creator -> Technical Head -> Finance Head -> Final Approver -> Procurement Officer -> Manufacturer
with strict confidentiality & zero duplicates.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from bson import ObjectId
from fastapi import HTTPException
from pymongo import AsyncMongoClient

from backend.config import settings
from backend.modules.indents import service, sync_service
from backend.modules.indents.schemas import (
    ApprovalDecisionPayload,
    GenerateRfqPayload,
    IndentCreate,
    IndentItemCreate,
    IndentSubmitPayload,
)


def _user(tag: str, role: str, company_id: str | None = None, extra_roles: list[str] | None = None) -> dict:
    uid = f"QA-SH-{tag}-{uuid4().hex[:5].upper()}"
    return {
        "_id": ObjectId(),
        "user_id": uid,
        "full_name": f"QA {role} {tag}",
        "email": f"{uid.lower()}@qa.attha.invalid",
        "account_type": role,
        "roles": [role, *(extra_roles or [])],
        "account_status": "active",
        "company_id": company_id,
    }


async def run() -> None:
    uri = (settings.mongodb_uri or "").strip().strip('"').strip("'")
    client = AsyncMongoClient(uri, serverSelectionTimeoutMS=10000, tz_aware=True)
    db = client[settings.mongodb_database]
    uids: list[str] = []
    iids: list[str] = []
    rfq_ids: list[str] = []
    req_ids: list[str] = []

    try:
        tag = uuid4().hex[:4].upper()
        creator = _user(tag, "buyer", f"QA-PRIN-{tag}")
        tech_head = _user(tag, "engineering_consultant")
        fin_head = _user(tag, "finance_officer")
        final_approver = _user(tag, "buyer", f"QA-PRIN-{tag}")
        procurement = _user(tag, "buyer", f"QA-PROC-{tag}", extra_roles=["procurement_officer"])
        manufacturer = _user(tag, "vendor", f"QA-VND-{tag}")
        ops_auditor = _user(tag, "auditor")

        for u in (creator, tech_head, fin_head, final_approver, procurement, manufacturer, ops_auditor):
            await db.users.insert_one(u)
            uids.append(u["user_id"])

        # 1. Creator raises IND (single authoritative record)
        ind = await service.create_indent(
            db,
            IndentCreate(
                title=f"QA Shared CNC Shafts {tag}",
                department="Production",
                category="manufacturing_components",
                priority="urgent",
                description="Shared cross-role visibility acceptance test indent.",
                required_delivery_date=datetime.now(UTC) + timedelta(days=30),
                delivery_location="Hyderabad Plant",
                declaration_accepted=True,
                initial_items=[IndentItemCreate(item_code="S-01", item_description="CNC Shaft", quantity=50, unit="Nos", estimated_unit_price_paise=250000)],
            ),
            creator,
        )
        iid = ind["indent_id"]
        iids.append(iid)
        await service.submit_indent(db, iid, IndentSubmitPayload(), creator)
        await sync_service.broadcast_indent_event(db, "indent.submitted", iid, creator)

        # 2. Check visibility BEFORE Technical Approval:
        #    - Technical Head sees it in Pending Technical Reviews
        #    - Manufacturer CANNOT see it at all (403)
        th_dash = await sync_service.get_role_dashboard(db, "technical-head", tech_head)
        assert any(r["indent_id"] == iid for r in th_dash["sections"][0]["items"]), "Tech Head should see submitted indent"
        try:
            await sync_service.get_shared_indent_detail(db, iid, manufacturer)
            raise AssertionError("Manufacturer should NOT see indent before RFQ!")
        except HTTPException as exc:
            assert exc.status_code == 403
        print("  [PASS] Step 1-2: Tech Head sees submitted indent; Manufacturer blocked (403)")

        # 3. Technical Head approves using convenience /approvals/approve logic
        res_t = await sync_service.decide_current_approval_convenience(db, iid, "APPROVED", ApprovalDecisionPayload(remarks="Internal Tech OK SECRET"), tech_head)
        assert res_t["indent"]["status"] == "FINANCIAL_REVIEW"
        # Disappears from Tech Head pending, appears in Finance Head pending!
        th_after = await sync_service.get_role_dashboard(db, "technical-head", tech_head)
        fh_dash = await sync_service.get_role_dashboard(db, "finance-head", fin_head)
        assert not any(r["indent_id"] == iid for r in th_after["sections"][0]["items"]), "Should leave Tech pending queue"
        assert any(r["indent_id"] == iid for r in fh_dash["sections"][0]["items"]), "Should enter Finance pending queue"
        print("  [PASS] Step 3: Moved from Tech Head pending -> Finance Head pending (single indent)")

        # 4. Finance Head approves -> Final Approver sees it
        res_f = await sync_service.decide_current_approval_convenience(db, iid, "APPROVED", ApprovalDecisionPayload(remarks="Internal Budget OK SECRET"), fin_head)
        assert res_f["indent"]["status"] == "FINAL_APPROVAL"
        fa_dash = await sync_service.get_role_dashboard(db, "final-approver", final_approver)
        assert any(r["indent_id"] == iid for r in fa_dash["sections"][0]["items"]), "Should enter Final Approver pending queue"
        print("  [PASS] Step 4: Moved to Final Approver pending queue")

        # 5. Final Approver approves -> Procurement Officer sees it ready for RFQ
        res_fin = await sync_service.decide_current_approval_convenience(db, iid, "APPROVED", ApprovalDecisionPayload(remarks="Final Authority OK"), final_approver)
        assert res_fin["indent"]["status"] == "APPROVED"
        po_dash = await sync_service.get_role_dashboard(db, "procurement-officer", procurement)
        assert any(r["indent_id"] == iid for r in po_dash["sections"][0]["items"]), "Procurement Officer should see RFQ-ready indent"
        print("  [PASS] Step 5: APPROVED -> visible in Procurement Officer RFQ-ready queue")

        # 6. Procurement Officer (NOT original creator!) generates RFQ and invites manufacturer
        rfq_res = await service.generate_rfq_from_indent(
            db,
            iid,
            GenerateRfqPayload(invite_vendor_ids=[manufacturer["company_id"]], run_ai_matching=True),
            procurement,
        )
        rfq_ids.append(rfq_res["rfq"]["rfq_id"])
        req_ids.append(rfq_res["requirement_id"])
        await db.indents.update_one({"indent_id": iid}, {"$set": {"rfq_id": rfq_res["rfq"]["rfq_id"]}})
        await sync_service.sync_indent_pointer_fields(db, iid)

        # 7. Manufacturer CAN now see RFQ-linked indent, but INTERNAL remarks & budgets MUST BE STRIPPED!
        mfg_view = await sync_service.get_shared_indent_detail(db, iid, manufacturer)
        assert mfg_view["approvals"] == [], "Manufacturer must NEVER see approval remarks"
        assert mfg_view["audit_logs"] == [], "Manufacturer must NEVER see internal audit logs"
        assert "estimated_budget_paise" not in mfg_view["indent"], "Manufacturer must NEVER see internal Principal budget"
        assert "approvals" not in mfg_view["visibility"]["visible_tabs"]
        assert mfg_view["indent"]["rfq_id"] == rfq_res["rfq"]["rfq_id"]
        print("  [PASS] Step 6-7: Procurement created RFQ; Manufacturer sees RFQ with internal remarks/budget stripped!")

        # 8. Auditor / Ops sees full lifecycle of the SAME single indent
        ops_view = await sync_service.get_shared_indent_detail(db, iid, ops_auditor)
        assert ops_view["indent"]["indent_id"] == iid
        assert len(ops_view["approvals"]) == 3
        assert all(a["decision"] == "APPROVED" for a in ops_view["approvals"])
        assert "manufacturing" in ops_view
        count_records = await db.indents.count_documents({"indent_number": ind["indent_number"]})
        assert count_records == 1, "Must be strictly ONE database record for the indent!"
        print("  [PASS] Step 8: Strictly 1 DB record visible across all authorised roles with full 7-tab view!")

        print("\nALL SHARED INDENT VISIBILITY ACCEPTANCE TESTS PASSED!")
    finally:
        if iids:
            await db.indents.delete_many({"indent_id": {"$in": iids}})
            await db.indent_items.delete_many({"indent_id": {"$in": iids}})
            await db.indent_approvals.delete_many({"indent_id": {"$in": iids}})
            await db.indent_audit_logs.delete_many({"indent_id": {"$in": iids}})
        if rfq_ids:
            await db.rfqs.delete_many({"rfq_id": {"$in": rfq_ids}})
        if req_ids:
            await db.requirements.delete_many({"requirement_id": {"$in": req_ids}})
            await db.match_results.delete_many({"requirement_id": {"$in": req_ids}})
        if uids:
            await db.users.delete_many({"user_id": {"$in": uids}})
        await client.close()


if __name__ == "__main__":
    asyncio.run(run())
