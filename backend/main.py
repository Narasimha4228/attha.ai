import logging
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded

from backend.config import settings
from backend.core.constants import PLATFORM_DOMAINS
from backend.database import close_database, connect_database
from backend.modules.admin.routes import router as admin_router
from backend.modules.ai.routes import router as ai_router
from backend.modules.analytics.routes import router as analytics_router
from backend.modules.auctions.routes import router as auctions_router
from backend.modules.auth.routes import router as auth_router
from backend.modules.blockchain.routes import router as blockchain_router
from backend.modules.classifications.routes import router as classifications_router
from backend.modules.companies.routes import router as company_router
from backend.modules.consultants.routes import assignments_router as consultant_assignments_router
from backend.modules.consultants.routes import consultants_router
from backend.modules.contracts.routes import contracts_router, orders_router
from backend.modules.digital_identity.routes import router as digital_identity_router
from backend.modules.evaluations.routes import router as evaluations_router
from backend.modules.extras.routes import router as extras_router
from backend.modules.facilitation_centres.routes import router as facilitation_centres_router
from backend.modules.finance.routes import (
    beneficiaries_router,
    commissions_router,
    disputes_router,
    ledger_router,
    payments_router,
    refunds_router,
    settlements_router,
)
from backend.modules.indents.routes import router as indents_router
from backend.modules.integrations.routes import router as integrations_router
from backend.modules.matching.routes import router as matching_router
from backend.modules.milestones.routes import approvals_router as milestone_approvals_router
from backend.modules.milestones.routes import milestones_router
from backend.modules.notifications.routes import router as notifications_router
from backend.modules.projects.routes import router as projects_router
from backend.modules.quality.routes import router as quality_router
from backend.modules.requirements.routes import router as requirement_router
from backend.modules.rfqs.routes import router as rfqs_router
from backend.modules.security.routes import router as security_router
from backend.modules.users.routes import router as user_router
from backend.modules.vaults.routes import kms_router, vaults_router
from backend.modules.vendors.routes import router as vendors_router
from backend.rate_limit import limiter
from backend.utils.responses import success

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("attha.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await connect_database(app)
    try:
        yield
    finally:
        await close_database(app)


app = FastAPI(
    title="Attha.ai Manufacturing Exchange API",
    version="1.0.0",
    description="Complete 25-module modular-monolith REST API for Attha.ai under /api/v1. External providers (UPI gateway, AWS S3/KMS, Bedrock, eSign, Fabric, Email/SMS OTP) return 503 until configured.",
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.web_origin],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Request-ID", "Idempotency-Key"],
)


@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or f"req_{secrets.token_hex(12)}"
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["x-request-id"] = request_id
    return response


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException):
    code = {
        400: "BAD_REQUEST",
        401: "UNAUTHENTICATED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        409: "CONFLICT",
        413: "PAYLOAD_TOO_LARGE",
        422: "VALIDATION_ERROR",
        429: "RATE_LIMITED",
        503: "SERVICE_UNAVAILABLE",
    }.get(exc.status_code, "REQUEST_ERROR")
    return JSONResponse(
        status_code=exc.status_code,
        content={"success": False, "error": {"code": code, "message": exc.detail, "details": []}, "meta": {"requestId": getattr(request.state, "request_id", None)}},
        headers=exc.headers,
    )


@app.exception_handler(RateLimitExceeded)
async def rate_limit_error_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(status_code=429, content={"success": False, "error": {"code": "RATE_LIMITED", "message": "Too many requests; try again later", "details": []}, "meta": {"requestId": getattr(request.state, "request_id", None)}})


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"success": False, "error": {"code": "VALIDATION_ERROR", "message": "Request details are invalid", "details": exc.errors(include_input=False)}, "meta": {"requestId": getattr(request.state, "request_id", None)}},
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception):
    logger.exception("Unhandled API error for request %s", getattr(request.state, "request_id", "unknown"))
    return JSONResponse(
        status_code=500,
        content={"success": False, "error": {"code": "INTERNAL_ERROR", "message": "An unexpected error occurred", "details": []}, "meta": {"requestId": getattr(request.state, "request_id", None)}},
    )


@app.get("/api/v1/health", tags=["25 - Administration"])
async def health(request: Request):
    database_connected = getattr(request.app.state, "db", None) is not None
    return success(request, {
        "status": "ok" if database_connected else "degraded",
        "service": "attha-api",
        "database": "connected" if database_connected else "not-connected",
        "modules_mounted": len(PLATFORM_DOMAINS),
    })


@app.get("/api/v1/platform/domains", tags=["25 - Administration"])
async def platform_domains(request: Request):
    return success(request, PLATFORM_DOMAINS)


# 01-05 Foundation & Requirements
app.include_router(auth_router, prefix="/api/v1/auth", tags=["01 - Identity & Authentication"])
app.include_router(user_router, prefix="/api/v1/users", tags=["02 - Users & Roles"])
app.include_router(vendors_router, prefix="/api/v1/vendors", tags=["03 - Manufacturer Registry"])
app.include_router(company_router, prefix="/api/v1/companies", tags=["03b - Companies (Legacy Compatible)"])
app.include_router(classifications_router, prefix="/api/v1/classifications", tags=["04 - Industry Classification"])
app.include_router(indents_router, prefix="/api/v1", tags=["05a - Principal Indent Management"])
app.include_router(requirement_router, prefix="/api/v1/requirements", tags=["05 - Requirements Management"])

# 06-10 Marketplace & Procurement
app.include_router(matching_router, prefix="/api/v1/matching", tags=["06 - AI Matchmaking"])
app.include_router(rfqs_router, prefix="/api/v1/rfqs", tags=["07 - RFQ Management"])
app.include_router(auctions_router, prefix="/api/v1/auctions", tags=["08 - Reverse Auction"])
app.include_router(evaluations_router, prefix="/api/v1/evaluations", tags=["09 - Vendor Evaluation & Selection"])
app.include_router(contracts_router, prefix="/api/v1/contracts", tags=["10 - Contracts"])
app.include_router(orders_router, prefix="/api/v1/orders", tags=["10b - Purchase Orders"])

# 11-16 Execution, Quality, Consultants & Vault
app.include_router(projects_router, prefix="/api/v1/projects", tags=["11 - Project Management"])
app.include_router(milestones_router, prefix="/api/v1/milestones", tags=["12 - Milestone Management"])
app.include_router(milestone_approvals_router, prefix="/api/v1/milestone-approvals", tags=["13 - Approval Management"])
app.include_router(quality_router, prefix="/api/v1/quality", tags=["14 - Quality & Inspection"])
app.include_router(consultants_router, prefix="/api/v1/consultants", tags=["15 - Consultants"])
app.include_router(consultant_assignments_router, prefix="/api/v1/consultant-assignments", tags=["15b - Consultant Assignments"])
app.include_router(vaults_router, prefix="/api/v1/vaults", tags=["16 - Document & Knowledge Vault"])
app.include_router(kms_router, prefix="/api/v1/kms", tags=["16b - Key Management Service"])

# 17-20 Finance, Ledger, Refunds & Disputes
app.include_router(payments_router, prefix="/api/v1/payments", tags=["17 - UPI & Payment Gateway"])
app.include_router(beneficiaries_router, prefix="/api/v1/beneficiaries", tags=["17b - Beneficiaries"])
app.include_router(commissions_router, prefix="/api/v1/commissions", tags=["18 - Commission & Revenue"])
app.include_router(settlements_router, prefix="/api/v1/settlements", tags=["19 - Settlements"])
app.include_router(ledger_router, prefix="/api/v1/ledger", tags=["19b - Financial Ledger"])
app.include_router(refunds_router, prefix="/api/v1/refunds", tags=["20 - Refunds"])
app.include_router(disputes_router, prefix="/api/v1/disputes", tags=["20b - Disputes"])

# 21-25 Enterprise, Compliance, AI & Blockchain
app.include_router(digital_identity_router, prefix="/api/v1/digital-identity", tags=["21 - Digital Signature & Stamping"])
app.include_router(notifications_router, prefix="/api/v1/notifications", tags=["22 - Notifications"])
app.include_router(analytics_router, prefix="/api/v1/analytics", tags=["23 - Analytics & Performance"])
app.include_router(security_router, prefix="/api/v1/security", tags=["24 - Security & Audit"])
app.include_router(admin_router, prefix="/api/v1/admin", tags=["25 - Administration"])
app.include_router(facilitation_centres_router, prefix="/api/v1/facilitation-centres", tags=["22b - Facilitation Centres"])
app.include_router(integrations_router, prefix="/api/v1/integrations", tags=["23b - External Integrations"])
app.include_router(ai_router, prefix="/api/v1/ai", tags=["24b - AI & Amazon Bedrock"])
app.include_router(blockchain_router, prefix="/api/v1/blockchain", tags=["25b - Blockchain (Hyperledger Fabric)"])

# Safe compatibility endpoints for certifications upload & vendor ratings
app.include_router(extras_router, prefix="/api/v1", tags=["Compatibility"])
