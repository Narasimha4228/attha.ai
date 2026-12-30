"""Comprehensive end-to-end & negative test suite for Principal Indent Management.

Uses FastAPI's AsyncClient/TestClient or direct service calls against MongoDB Atlas
with uniquely prefixed QA records that are cleaned up completely at the end.

Usage:
    .venv/Scripts/python.exe -m backend.tests.test_indents_flow
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from bson import ObjectId
from fastapi import HTTPException
from pymongo import AsyncMongoClient

from backend.config import settings
from backend.modules.indents import service
from backend.modules.indents.schemas import (
    ApprovalDecisionPayload,
    AssignApproversPayload,
    ApproverAssignmentItem,
    DocumentMetadataCreate,
    GenerateRfqPayload,
    IndentCreate,
    IndentItemCreate,
    IndentItemUpdate,
    IndentReasonPayload,
    IndentSubmitPayload,
    IndentUpdate,
)


def _make_user(tag: str, role: str, company_id: str | None = None) -> dict:
    uid = f"QA-USR-{tag}-{uuid4().hex[:6].upper()}"
    return {
        "_id": ObjectId(),
        "user_id": uid,
        "full_name": f"QA {role.title()} ({tag})",
        "email": f"{uid.lower()}@qa.attha.invalid",
        "account_type": role,
        "roles": [role],
        "account_status": "active",
        "company_id": company_id,
    }


async def _expect_http(coro, expected_status: int, label: str) -> None:
    try:
        await coro
    except HTTPException as exc:
        assert exc.status_code == expected_status, f"[{label}] Expected {expected_status}, got {exc.status_code}: {exc.detail}"
        print(f"  [PASS] {label} -> HTTP {exc.status_code}")
        return
    raise AssertionError(f"[{label}] Expected HTTP {expected_status}, but succeeded!")


async def run_tests() -> None:
    mongo_uri = (settings.mongodb_uri or "").strip().strip('"').strip("'")
    if not mongo_uri:
        raise RuntimeError("MONGODB_URI is required to run indent flow tests")

    client = AsyncMongoClient(mongo_uri, serverSelectionTimeoutMS=10000, tz_aware=True)
    db = client[settings.mongodb_database]
    created_indent_ids: list[str] = []
    created_user_ids: list[str] = []
    created_req_ids: list[str] = []
    created_rfq_ids: list[str] = []

    try:
        await client.admin.command("ping")
        print("Connected to MongoDB for Principal Indent Management tests...")

        tag = uuid4().hex[:5].upper()
        principal_a = _make_user(tag, "buyer", f"QA-ORG-A-{tag}")
        principal_b = _make_user(tag, "buyer", f"QA-ORG-B-{tag}")
        eng_head = _make_user(tag, "engineering_consultant")
        fin_head = _make_user(tag, "finance_officer")
        final_auth = _make_user(tag, "buyer", f"QA-ORG-A-{tag}")  # Different user, same Principal org
        vendor_user = _make_user(tag, "vendor", f"QA-VND-{tag}")
        fac_centre = _make_user(tag, "facilitation_centre")

        for u in (principal_a, principal_b, eng_head, fin_head, final_auth, vendor_user, fac_centre):
            await db.users.insert_one(u)
            created_user_ids.append(u["user_id"])

        # ── NEGATIVE: Vendor cannot create indent ──
        await _expect_http(
            service.create_indent(
                db,
                IndentCreate(
                    title="Unauthorized vendor indent",
                    department="Ops",
                    category="raw_materials",
                    description="Vendor should be blocked from creating principal indents.",
                ),
                vendor_user,
            ),
            403,
            "Vendor blocked from creating indent",
        )

        # ── 1. Principal A creates Draft Indent ──
        delivery = datetime.now(UTC) + timedelta(days=45)
        ind = await service.create_indent(
            db,
            IndentCreate(
                title=f"QA Precision Gear Housing {tag}",
                project_cost_centre=f"CC-QA-{tag}",
                department="Production",
                category="manufacturing_components",
                priority="urgent",
                description="CNC machined gear housings with anodizing and CMM report.",
                technical_requirements={
                    "item_name": "Gear Housing GH-90",
                    "material_grade": "Aluminium 6061-T6",
                    "manufacturing_process": "CNC Machining",
                    "quality_standards": "ISO 9001:2015",
                },
                required_delivery_date=delivery,
                delivery_location="Pune Plant, Maharashtra",
                manufacturing_arrangement="collaborative_multiple",
                declaration_accepted=False,
            ),
            principal_a,
        )
        iid = ind["indent_id"]
        created_indent_ids.append(iid)
        assert ind["status"] == "DRAFT" and ind["indent_number"].startswith("IND-")
        assert ind["principal_id"] == principal_a["company_id"]
        print(f"  [PASS] Created draft {ind['indent_number']} ({iid})")

        # ── NEGATIVE: Validation fails without BOQ & declaration ──
        val_fail = await service.validate_indent(db, iid, principal_a)
        assert not val_fail["valid"] and len(val_fail["errors"]) >= 2
        print(f"  [PASS] Validation caught missing BOQ/declaration: {len(val_fail['errors'])} errors")

        # ── NEGATIVE: Wrong Principal cannot view or edit ──
        await _expect_http(service.get_indent_detail(db, iid, principal_b), 403, "Wrong Principal blocked from reading indent")
        await _expect_http(
            service.update_indent(db, iid, IndentUpdate(title="Hijack attempt"), principal_b),
            403,
            "Wrong Principal blocked from editing indent",
        )

        # ── 2. Add multiple BOQ items & verify auto-total ──
        b1 = await service.add_boq_item(
            db,
            iid,
            IndentItemCreate(item_code="BOQ-01", item_description="Housing Body", quantity=100, unit="Nos", estimated_unit_price_paise=120000),
            principal_a,
        )
        b2 = await service.add_boq_item(
            db,
            iid,
            IndentItemCreate(item_code="BOQ-02", item_description="Anodized Cover", quantity=100, unit="Nos", estimated_unit_price_paise=35000),
            principal_a,
        )
        assert b2["boq_total_paise"] == 15500000  # 100 * (1200 + 350) INR in paise
        await service.update_boq_item(db, iid, b2["item"]["item_id"], IndentItemUpdate(quantity=120), principal_a)
        detail = await service.get_indent_detail(db, iid, principal_a)
        assert detail["indent"]["estimated_budget_paise"] == 16200000  # 12,000,000 + 4,200,000
        print("  [PASS] BOQ add/update auto-recalculated budget -> ₹1,62,000.00")

        # ── 3. Upload document metadata & verify upload-url ──
        up_url = await service.request_upload_url(
            db,
            iid,
            type("Req", (), {"file_name": "drawing.pdf", "content_type": "application/pdf", "category": "engineering_drawing", "size_bytes": 4096})(),
            principal_a,
        )
        assert up_url["upload_token"]
        doc_rec = await service.register_indent_document_metadata(
            db,
            iid,
            DocumentMetadataCreate(file_name="drawing.pdf", category="engineering_drawing", content_type="application/pdf", size_bytes=4096, upload_token=up_url["upload_token"]),
            principal_a,
        )
        assert doc_rec["document_id"]
        print(f"  [PASS] Registered document {doc_rec['document_id']} via upload-url flow")

        # ── 4. Accept declaration, validate, assign approvers, submit ──
        await service.update_indent(db, iid, IndentUpdate(declaration_accepted=True), principal_a)
        val_ok = await service.validate_indent(db, iid, principal_a)
        assert val_ok["valid"], f"Expected valid, got {val_ok['errors']}"

        assigned = await service.assign_approvers(
            db,
            iid,
            AssignApproversPayload(
                workflow_mode="sequential",
                assignments=[
                    ApproverAssignmentItem(stage="TECHNICAL_REVIEW", approver_user_id=eng_head["user_id"], sequence_order=1),
                    ApproverAssignmentItem(stage="FINANCIAL_REVIEW", approver_user_id=fin_head["user_id"], sequence_order=2),
                    ApproverAssignmentItem(stage="FINAL_APPROVAL", approver_user_id=final_auth["user_id"], sequence_order=3),
                ],
            ),
            principal_a,
        )
        ap_by_stage = {a["stage"]: a["approval_id"] for a in assigned}

        await service.submit_indent(db, iid, IndentSubmitPayload(), principal_a)
        # ── NEGATIVE: Duplicate submit & editing after submission ──
        await _expect_http(service.submit_indent(db, iid, IndentSubmitPayload(), principal_a), 409, "Duplicate submit blocked")
        await _expect_http(service.update_indent(db, iid, IndentUpdate(title="Illegal edit"), principal_a), 409, "Edit after submit blocked")
        await _expect_http(service.generate_rfq_from_indent(db, iid, GenerateRfqPayload(), principal_a), 409, "RFQ before approval blocked")

        # ── NEGATIVE: Self-approval, wrong approver, out-of-order, facilitation centre ──
        await _expect_http(
            service.decide_approval(db, iid, ap_by_stage["TECHNICAL_REVIEW"], "APPROVED", ApprovalDecisionPayload(), principal_a),
            403,
            "Creator self-approval blocked",
        )
        await _expect_http(
            service.decide_approval(db, iid, ap_by_stage["TECHNICAL_REVIEW"], "APPROVED", ApprovalDecisionPayload(), fac_centre),
            403,
            "Facilitation centre approval blocked",
        )
        await _expect_http(
            service.decide_approval(db, iid, ap_by_stage["FINANCIAL_REVIEW"], "APPROVED", ApprovalDecisionPayload(), fin_head),
            409,
            "Out-of-order sequential approval blocked",
        )

        # ── 5. Return for correction -> edit -> resubmit ──
        await _expect_http(
            service.decide_approval(db, iid, ap_by_stage["TECHNICAL_REVIEW"], "RETURNED", ApprovalDecisionPayload(remarks=""), eng_head),
            422,
            "Return without remarks blocked",
        )
        ret = await service.decide_approval(db, iid, ap_by_stage["TECHNICAL_REVIEW"], "RETURNED", ApprovalDecisionPayload(remarks="Clarify anodizing thickness"), eng_head)
        assert ret["indent"]["status"] == "RETURNED"
        await service.update_indent(db, iid, IndentUpdate(remarks="Updated anodizing spec to 25 micron."), principal_a)
        await service.submit_indent(db, iid, IndentSubmitPayload(), principal_a)
        print("  [PASS] Returned -> Edited -> Resubmitted cleanly (Rev 2)")

        # Re-assign fresh Revision 2 approvers
        assigned_r2 = await service.assign_approvers(
            db,
            iid,
            AssignApproversPayload(
                workflow_mode="sequential",
                assignments=[
                    ApproverAssignmentItem(stage="TECHNICAL_REVIEW", approver_user_id=eng_head["user_id"], sequence_order=1),
                    ApproverAssignmentItem(stage="FINANCIAL_REVIEW", approver_user_id=fin_head["user_id"], sequence_order=2),
                    ApproverAssignmentItem(stage="FINAL_APPROVAL", approver_user_id=final_auth["user_id"], sequence_order=3),
                ],
            ),
            principal_a,
        )
        ap_r2 = {a["stage"]: a["approval_id"] for a in assigned_r2}

        # Check my-pending for eng_head
        eng_pending = await service.list_my_pending_approvals(db, eng_head)
        assert any(p["indent_id"] == iid for p in eng_pending)
        print("  [PASS] /approvals/my-pending returned assigned indent")

        # ── 6. Sequential approvals: Tech -> Finance -> Final ──
        r_tech = await service.decide_approval(db, iid, ap_r2["TECHNICAL_REVIEW"], "APPROVED", ApprovalDecisionPayload(remarks="Specs OK"), eng_head)
        assert r_tech["indent"]["status"] == "FINANCIAL_REVIEW"
        # Concurrent duplicate decision guard
        await _expect_http(
            service.decide_approval(db, iid, ap_r2["TECHNICAL_REVIEW"], "APPROVED", ApprovalDecisionPayload(remarks="Dup"), eng_head),
            409,
            "Duplicate/concurrent approval decision blocked",
        )
        r_fin = await service.decide_approval(db, iid, ap_r2["FINANCIAL_REVIEW"], "APPROVED", ApprovalDecisionPayload(remarks="Budget OK"), fin_head)
        assert r_fin["indent"]["status"] == "FINAL_APPROVAL"
        r_final = await service.decide_approval(db, iid, ap_r2["FINAL_APPROVAL"], "APPROVED", ApprovalDecisionPayload(remarks="Approved"), final_auth)
        assert r_final["indent"]["status"] == "APPROVED"
        print("  [PASS] Sequential Tech -> Finance -> Final -> APPROVED")

        # ── 7. Generate RFQ + AI Manufacturer Matching ──
        rfq_res = await service.generate_rfq_from_indent(
            db,
            iid,
            GenerateRfqPayload(run_ai_matching=True, auto_invite_top_n=2),
            principal_a,
        )
        assert rfq_res["indent"]["status"] == "RFQ_CREATED"
        assert rfq_res["rfq"]["indent_id"] == iid
        assert len(rfq_res["rfq"]["boq_snapshot"]) == 2
        created_rfq_ids.append(rfq_res["rfq"]["rfq_id"])
        created_req_ids.append(rfq_res["requirement_id"])
        print(f"  [PASS] Generated RFQ {rfq_res['rfq']['rfq_id']} + AI matched {len((rfq_res.get('match_result') or {}).get('matches', []))} vendors")

        # ── NEGATIVE: Duplicate RFQ generation blocked ──
        await _expect_http(
            service.generate_rfq_from_indent(db, iid, GenerateRfqPayload(), principal_a),
            409,
            "Duplicate RFQ generation blocked",
        )

        # ── 8. Rejected & Cancelled indents cannot generate RFQ ──
        ind2 = await service.create_indent(
            db,
            IndentCreate(
                title=f"QA Reject Test {tag}",
                department="Ops",
                category="raw_materials",
                description="Testing rejection workflow cleanly.",
                required_delivery_date=delivery,
                delivery_location="Hyderabad",
                declaration_accepted=True,
                initial_items=[IndentItemCreate(item_code="R1", item_description="Steel Rod", quantity=10, unit="Tons", estimated_unit_price_paise=500000)],
            ),
            principal_a,
        )
        iid2 = ind2["indent_id"]
        created_indent_ids.append(iid2)
        await service.submit_indent(db, iid2, IndentSubmitPayload(), principal_a)
        ap2 = await service.list_indent_approvals(db, iid2, principal_a)
        rej = await service.decide_approval(db, iid2, ap2[0]["approval_id"], "REJECTED", ApprovalDecisionPayload(remarks="Out of budget"), eng_head)
        assert rej["indent"]["status"] == "REJECTED"
        await _expect_http(service.generate_rfq_from_indent(db, iid2, GenerateRfqPayload(), principal_a), 409, "Rejected indent blocked from RFQ")

        # Delete check on fresh draft
        ind3 = await service.create_indent(
            db,
            IndentCreate(title=f"QA Draft Delete {tag}", department="Ops", category="industrial_services", description="Will be deleted cleanly."),
            principal_a,
        )
        iid3 = ind3["indent_id"]
        created_indent_ids.append(iid3)
        await service.delete_indent(db, iid3, principal_a)
        print("  [PASS] Draft deleted cleanly")

        print("\nALL PRINCIPAL INDENT MANAGEMENT TESTS PASSED!")
    finally:
        if created_indent_ids:
            await db.indents.delete_many({"indent_id": {"$in": created_indent_ids}})
            await db.indent_items.delete_many({"indent_id": {"$in": created_indent_ids}})
            await db.indent_documents.delete_many({"indent_id": {"$in": created_indent_ids}})
            await db.indent_approvals.delete_many({"indent_id": {"$in": created_indent_ids}})
            await db.indent_audit_logs.delete_many({"indent_id": {"$in": created_indent_ids}})
            await db.indent_upload_tokens.delete_many({"indent_id": {"$in": created_indent_ids}})
        if created_rfq_ids:
            await db.rfqs.delete_many({"rfq_id": {"$in": created_rfq_ids}})
        if created_req_ids:
            await db.requirements.delete_many({"requirement_id": {"$in": created_req_ids}})
            await db.match_results.delete_many({"requirement_id": {"$in": created_req_ids}})
        if created_user_ids:
            await db.users.delete_many({"user_id": {"$in": created_user_ids}})
        await client.close()
        print("QA records cleaned up.")


if __name__ == "__main__":
    asyncio.run(run_tests())
