"""Module 23: Analytics & Performance (/api/v1/analytics) — real live MongoDB counts."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from backend.core.helpers import new_id, serialize_doc, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.utils.responses import success

router = APIRouter()


class ReportGeneratePayload(BaseModel):
    report_type: str = Field(min_length=2, max_length=80)
    title: str = Field(default="Platform Analytics Report", max_length=160)


@router.get("/dashboard/summary")
async def dashboard_summary(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {
        "requirements_count": await db.requirements.count_documents({}),
        "rfqs_count": await db.rfqs.count_documents({}),
        "vendors_count": await db.vendors.count_documents({}),
        "companies_count": await db.companies.count_documents({}),
        "verified_vendors_count": await db.vendors.count_documents({"verification_status": "verified"}),
        "verified_companies_count": await db.companies.count_documents({"verification_status": "verified"}),
        "auctions_open_count": await db.auctions.count_documents({"status": "open"}),
        "contracts_count": await db.contracts.count_documents({}),
        "orders_count": await db.purchase_orders.count_documents({}),
        "projects_count": await db.projects.count_documents({}),
        "milestones_count": await db.milestones.count_documents({}),
        "pending_approvals_count": await db.milestone_approvals.count_documents({"status": {"$in": ["pending", "partially_approved"]}}),
        "inspections_count": await db.inspections.count_documents({}),
        "payment_orders_count": await db.payment_orders.count_documents({}),
        "disputes_open_count": await db.disputes.count_documents({"status": {"$in": ["open", "investigating", "appealed"]}}),
        "unread_notifications_count": await db.notifications.count_documents({"recipient_id": {"$in": [str(user["_id"]), user["user_id"]]}, "read": False}),
    })


@router.get("/buyers/performance")
async def buyers_performance(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {
        "buyers_count": await db.users.count_documents({"account_type": "buyer"}),
        "requirements_created": await db.requirements.count_documents({}),
        "rfqs_issued": await db.rfqs.count_documents({}),
    })


@router.get("/vendors/performance")
async def vendors_performance(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {
        "vendors_total": await db.vendors.count_documents({}),
        "vendors_verified": await db.vendors.count_documents({"verification_status": "verified"}),
        "companies_verified": await db.companies.count_documents({"verification_status": "verified"}),
    })


@router.get("/projects/performance")
async def projects_performance(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {
        "total": await db.projects.count_documents({}),
        "completed": await db.projects.count_documents({"status": "completed"}),
        "milestones_total": await db.milestones.count_documents({}),
        "deliveries_total": await db.deliveries.count_documents({}),
    })


@router.get("/quality/metrics")
async def quality_metrics(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    total = await db.inspections.count_documents({})
    passed = await db.inspections.count_documents({"result": "passed"})
    failed = await db.inspections.count_documents({"result": "failed"})
    open_nc = await db.non_conformances.count_documents({"status": "open"})
    return success(request, {
        "inspections_total": total,
        "inspections_passed": passed,
        "inspections_failed": failed,
        "pass_rate_percent": round((passed / total) * 100, 1) if total else None,
        "open_non_conformances": open_nc,
    })


@router.get("/financial/metrics")
async def financial_metrics(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    orders = await db.payment_orders.find({}, {"amount_paise": 1, "status": 1}).to_list(length=2000)
    comm = await db.commission_accruals.find({}, {"commission_paise": 1}).to_list(length=2000)
    return success(request, {
        "payment_orders_count": len(orders),
        "total_order_volume_paise": sum(int(o.get("amount_paise", 0)) for o in orders),
        "authorized_count": sum(1 for o in orders if o.get("status") == "authorized"),
        "total_commission_paise": sum(int(c.get("commission_paise", 0)) for c in comm),
        "journals_count": await db.journal_entries.count_documents({}),
    })


@router.get("/auction/metrics")
async def auction_metrics(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {
        "auctions_total": await db.auctions.count_documents({}),
        "auctions_open": await db.auctions.count_documents({"status": "open"}),
        "auctions_awarded": await db.auctions.count_documents({"status": "awarded"}),
        "bids_total": await db.bids.count_documents({}),
    })


@router.get("/matching/accuracy")
async def matching_accuracy(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    total = await db.ai_feedback.count_documents({})
    useful = await db.ai_feedback.count_documents({"useful": True})
    return success(request, {
        "match_runs": await db.match_results.count_documents({}),
        "feedback_count": total,
        "acceptance_rate_percent": round((useful / total) * 100, 1) if total else None,
    })


@router.get("/consultants/performance")
async def consultants_performance(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {
        "consultants_total": await db.consultants.count_documents({}),
        "assignments_total": await db.consultant_assignments.count_documents({}),
        "reports_approved": await db.consultant_assignments.count_documents({"status": "approved"}),
    })


@router.get("/facilitation-centres/performance")
async def centres_performance(request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    return success(request, {
        "centres_total": await db.facilitation_centres.count_documents({}),
        "assistance_cases_total": await db.assistance_cases.count_documents({}),
        "cases_submitted": await db.assistance_cases.count_documents({"status": "submitted_for_approval"}),
    })


@router.post("/reports/generate", status_code=status.HTTP_201_CREATED)
async def generate_report(payload: ReportGeneratePayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    summary = await dashboard_summary(request, db, user)
    rid = new_id("RPT")
    doc = {"report_id": rid, "report_type": payload.report_type, "title": payload.title, "snapshot": summary["data"], "generated_by": user["user_id"], "created_at": utc_now()}
    await db.analytics_reports.insert_one(doc)
    return success(request, {"report": serialize_doc(doc)})


@router.get("/reports/{report_id}")
async def get_report(report_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.analytics_reports.find_one({"report_id": report_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="Report not found")
    return success(request, {"report": serialize_doc(doc)})
