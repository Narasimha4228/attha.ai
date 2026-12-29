# Attha.ai — Complete Project Documentation

**Attha.ai** is a B2B collaborative manufacturing-outsourcing marketplace and industrial services platform connecting buyers, manufacturers/MSME workshops, facilitation centres, engineering/quality/PMC/financial consultants, inspectors, finance partners, auditors, security officers, and administrators.

---

## 1. Live Production Deployment

| Component | Platform | URL | Status |
| --- | --- | --- | --- |
| **Web Frontend** | Vercel | https://attha-ai.vercel.app | Live (`READY`, public) |
| **Backend API** | Railway | https://attha-api-production.up.railway.app | Live (`SUCCESS`, `status: "ok"`) |
| **Health Check** | Railway / Vercel proxy | https://attha-ai.vercel.app/api/v1/health | `database: "connected"`, `29` domain entries |
| **OpenAPI 3.1 Docs (Dev)** | Railway | https://attha-api-production.up.railway.app/docs | `328` paths · `379` operations |
| **Source Repository** | GitHub | https://github.com/Narasimha4228/attha.ai | Auto-deploys `main` to Vercel & Railway |

> **Same-origin cookie proxy:** Vercel rewrites `/api/:path*` → `https://attha-api-production.up.railway.app/api/:path*` via [vercel.json](../vercel.json), allowing `HttpOnly`, `Secure`, `SameSite=Lax` auth cookies to operate on the same origin as the frontend.

---

## 2. System Architecture

```mermaid
flowchart LR
  User["Browser / User"] --> Vercel["Vercel (React 18 + Vite SPA)"]
  Vercel -->|"/api/:path* rewrite"| Railway["Railway (FastAPI + Uvicorn Container)"]
  Railway --> Auth["JWT + HttpOnly Cookies + RBAC"]
  Railway --> Modules["25 Modular API Domains (/api/v1)"]
  Modules --> Mongo["MongoDB Atlas (async PyMongo)"]
  Modules --> Audit["Hash-Chained Audit Log (audit_events)"]
  Modules --> Providers["External Providers (503 until configured)"]
```

### Technology Stack

| Layer | Technology |
| --- | --- |
| **Frontend** | React 18, TypeScript 5.7, Vite 6, custom CSS |
| **Backend** | Python 3.12, FastAPI, Pydantic v2, Uvicorn |
| **Database** | MongoDB Atlas with `pymongo` `AsyncMongoClient` (`tz_aware=True`) |
| **Auth & Security** | `bcrypt` password hashing, HS256 JWT access cookie, opaque rotating refresh sessions, `slowapi` rate limiting |
| **API Standard** | REST under `/api/v1`, auto-generated OpenAPI `3.1.0`, standardized JSON envelopes |
| **Currency & Time** | INR stored as **integer paise** (`amount_paise`); timestamps in **ISO-8601 UTC (`Z`)** |
| **Deployment** | Docker (`Dockerfile`) on Railway + static build with rewrites on Vercel |

---

## 3. End-to-End Manufacturing Outsourcing Lifecycle

```mermaid
flowchart TD
  A["01-03 Registration & Verification"] --> B["05 Buyer Requirement Brief"]
  B --> C["06 Weighted AI Matchmaking"]
  C --> D["07 RFQ & Confidential Quotations"]
  D --> E["08 Reverse Auction & Bidding"]
  E --> F["09 Vendor Evaluation & Selection"]
  F --> G["10 Contract & Purchase Order"]
  G --> H["11 Project, Tasks & Deliveries"]
  H --> I["12 Milestone Evidence & Tech Completion"]
  I --> J["13 Independent Multi-Party Approvals"]
  H --> K["14 Quality Inspection & Non-Conformances"]
  J --> L["17 Financial Authorization & Payment Order"]
  L --> M["18-19 Commission, Settlement & Double-Entry Ledger"]
  M --> N["20 Refunds, Disputes & Vendor Ratings"]
```

---

## 4. Complete API Catalogue (328 Paths · 379 Operations)

All endpoints follow `/api/v1` and return a standard envelope:

**Success:**
```json
{
  "success": true,
  "data": {},
  "meta": { "requestId": "req_...", "timestamp": "2026-12-25T06:53:50Z" }
}
```

**Error:**
```json
{
  "success": false,
  "error": { "code": "FORBIDDEN", "message": "...", "details": [] },
  "meta": { "requestId": "req_..." }
}
```

| OpenAPI Tag | Base Path | Ops | Implementation Status |
| --- | --- | ---: | --- |
| `01 - Identity & Authentication` | `/api/v1/auth` | 15 | Implemented (`503` for OTP, MFA, email/SMS verify, password reset) |
| `02 - Users & Roles` | `/api/v1/users` | 14 | Implemented |
| `03 - Manufacturer Registry` | `/api/v1/vendors` | 18 | Implemented |
| `03b - Companies (Legacy Compatible)` | `/api/v1/companies` | 9 | Implemented |
| `04 - Industry Classification` | `/api/v1/classifications` | 9 | Implemented (seeded master data) |
| `05 - Requirements Management` | `/api/v1/requirements` | 12 | Implemented |
| `06 - AI Matchmaking` | `/api/v1/matching` | 7 | Implemented (deterministic 7-factor scorer) |
| `07 - RFQ Management` | `/api/v1/rfqs` | 8 | Implemented |
| `08 - Reverse Auction` | `/api/v1/auctions` | 13 | Implemented |
| `09 - Vendor Evaluation & Selection` | `/api/v1/evaluations` | 10 | Implemented |
| `10 - Contracts` | `/api/v1/contracts` | 9 | Implemented (`provider_required` for external eSign) |
| `10b - Purchase Orders` | `/api/v1/orders` | 8 | Implemented |
| `11 - Project Management` | `/api/v1/projects` | 11 | Implemented |
| `12 - Milestone Management` | `/api/v1/milestones` | 10 | Implemented |
| `13 - Approval Management` | `/api/v1/milestone-approvals` | 9 | Implemented |
| `14 - Quality & Inspection` | `/api/v1/quality` | 16 | Implemented |
| `15 - Consultants` | `/api/v1/consultants` | 10 | Implemented |
| `15b - Consultant Assignments` | `/api/v1/consultant-assignments` | 9 | Implemented |
| `16 - Document & Knowledge Vault` | `/api/v1/vaults` | 14 | Metadata implemented (`503` for S3 signed URLs) |
| `16b - Key Management Service` | `/api/v1/kms` | 6 | Metadata implemented (`503` for AWS KMS ops) |
| `17 - UPI & Payment Gateway` | `/api/v1/payments` | 12 | Auth gate implemented (`503` for UPI Intent/QR/verify/webhooks) |
| `17b - Beneficiaries` | `/api/v1/beneficiaries` | 7 | Implemented |
| `18 - Commission & Revenue` | `/api/v1/commissions` | 8 | Implemented (basis points, integer paise) |
| `19 - Settlements` | `/api/v1/settlements` | 7 | Implemented |
| `19b - Financial Ledger` | `/api/v1/ledger` | 8 | Implemented (double-entry balanced, append-only) |
| `20 - Refunds` | `/api/v1/refunds` | 7 | Workflow implemented (`503` for provider execution) |
| `20b - Disputes` | `/api/v1/disputes` | 8 | Implemented |
| `21 - Digital Signature & Stamping` | `/api/v1/digital-identity` | 12 | Hash stamps implemented (`503` for CA eSign & RFC-3161 TSA) |
| `22 - Notifications` | `/api/v1/notifications` | 9 | In-app implemented (Email/SMS/WhatsApp marked `provider_required`) |
| `22b - Facilitation Centres` | `/api/v1/facilitation-centres` | 11 | Implemented |
| `23 - Analytics & Performance` | `/api/v1/analytics` | 12 | Implemented (live MongoDB counts/sums) |
| `23b - External Integrations` | `/api/v1/integrations` | 10 | Registry implemented (`503` for live sync/test/rotation) |
| `24 - Security & Audit` | `/api/v1/security` | 11 | Implemented (incl. hash-chain integrity verifier) |
| `24b - AI & Amazon Bedrock` | `/api/v1/ai` | 12 | Models & job tracking implemented (`503` for Bedrock LLM) |
| `25 - Administration` | `/api/v1/admin` | 15 | Implemented (includes `/health` & `/platform/domains`) |
| `25b - Blockchain (Hyperledger Fabric)` | `/api/v1/blockchain` | 8 | Off-chain SHA-256 hash registry live (`503` for Fabric tx) |
| `Compatibility` | `/api/v1` | 5 | Safe certification upload & vendor ratings |

---

## 5. Roles & Access Control

The backend defines 14 roles in `backend/core/constants.py`:

- **Publicly registrable:** `buyer`, `vendor`, `manufacturer` (legacy alias), `facilitation_centre`, `engineering_consultant`, `quality_inspector`, `project_management_consultant`, `financial_consultant`, `consultant`, `finance_partner`.
- **Admin-provisioned only (blocked from public signup with `403`):** `administrator`, `finance_officer`, `auditor`, `security_officer`.

Authorization combines:
1. **Role checks** (`require_roles(...)`) inspecting both primary `account_type` and secondary `roles`.
2. **Object-level ownership/membership checks** (`check_owner_or_role(...)`) preventing cross-tenant access (IDOR) across projects, requirements, RFQs, auctions, bids, contracts, orders, vaults, disputes, and vendors.

---

## 6. Critical Business & Security Invariants

1. **Payment separation:** Technical milestone completion (`POST /milestones/{id}/complete`) does **not** approve a milestone or authorize payment. `POST /payments/orders/{id}/authorize` rejects authorization with `409` unless **all** required `milestone_approvals` records are independently `approved`.
2. **Integer currency:** All monetary fields (`*_paise`) are stored and calculated in **integer paise** to prevent floating-point rounding errors.
3. **Append-only double-entry ledger:** `POST /api/v1/ledger/journals` enforces balanced non-zero debits and credits (`sum(debit_paise) == sum(credit_paise)`). Posted entries are immutable.
4. **Bidder & quote confidentiality:** Vendors see only their own submitted RFQ quotations and auction bids. Auction owners cannot bid on their own auctions; reverse auction revisions must strictly decrease bid amount.
5. **Facilitation centre boundary:** Operators can create assistance cases and upload supporting documents, but cannot approve milestones or sign on behalf of participants.
6. **Explainable advisory matchmaking:** Weighted factor scoring (`25%` technical capability, `20%` machinery, `15%` quality certification, `15%` experience, `10%` financial capability, `10%` location, `5%` capacity) recommends vendors — it never auto-awards contracts.
7. **Tamper-evident audit chain:** `append_audit_event()` chains every event with SHA-256 `previous_hash` → `event_hash`, verifiable via `POST /api/v1/security/audit/verify`.
8. **Safe file uploads:** `/api/v1/certifications` streams uploads in chunks (10 MB cap), validates file magic bytes (`%PDF`, JPEG, PNG), and never exposes internal storage paths.
9. **Honest external provider boundaries:** Unconfigured third-party services (UPI aggregator, AWS S3/KMS, eSign, TSA, Bedrock, Hyperledger Fabric, Email/SMS/OTP/MFA) return explicit `503 SERVICE_UNAVAILABLE` rather than fabricating success.
10. **No raw key material:** `/api/v1/kms` stores metadata only and never returns encryption keys.

---

## 7. Database Design (MongoDB Atlas)

Key collections:

- **Identity & Access:** `users`, `sessions`, `delegations`
- **Registry & Master Data:** `companies`, `vendors`, `facilities`, `machinery`, `capabilities`, `certifications`, `cls_sectors`, `cls_industries`, `cls_processes`, `cls_materials`, `cls_products`, `cls_machinery`, `cls_skills`, `cls_certifications`
- **Sourcing & Procurement:** `requirements`, `bom_items`, `specifications`, `rfqs`, `match_results`, `ai_feedback`, `auctions`, `bids`, `auction_events`, `evaluations`, `contracts`, `purchase_orders`
- **Execution & Quality:** `projects`, `tasks`, `deliveries`, `milestones`, `milestone_approvals`, `approval_events`, `inspection_plans`, `inspections`, `non_conformances`, `ratings`
- **Consultants & Vault:** `consultants`, `consultant_assignments`, `consultant_invoices`, `entity_vaults`, `transaction_vaults`, `vault_objects`, `kms_keys`
- **Finance & Accounting:** `payment_orders`, `beneficiaries`, `commission_rules`, `commission_accruals`, `commission_ledger`, `settlement_records`, `ledger_accounts`, `journal_entries`, `refund_requests`, `disputes`
- **Enterprise & Audit:** `digital_certificates`, `signature_requests`, `digital_stamps`, `notifications`, `notification_templates`, `analytics_reports`, `security_alerts`, `risk_assessments`, `audit_events`, `configurations`, `facilitation_centres`, `assistance_cases`, `integrations`, `webhooks`, `ai_jobs`, `fabric_transactions`, `document_hashes`

### Index Strategy
- All domain unique ID indexes use `partialFilterExpression: { "<id_field>": { "$type": "string" } }` so legacy documents missing newer fields never cause `DuplicateKeyError`.
- Existing conflicting indexes lacking `partialFilterExpression` are automatically migrated at startup in `backend/database.py`.
- `sessions.expiresAt` uses a MongoDB TTL index (`expireAfterSeconds: 0`) for automatic expiry.
- Default classifications and 8 chart-of-accounts entries (`1000`–`5000`) are seeded idempotently with `$setOnInsert`.

---

## 8. Frontend Architecture

The React/TypeScript UI hides all raw API paths, Swagger links, JSON dumps, and developer status codes from end users.

| File | Responsibility |
| --- | --- |
| `frontend/src/App.tsx` | Auth session bootstrap (with startup retries), login/register handoff, sign-out |
| `frontend/src/AuthPages.tsx` | Login, registration (all public roles + password strength meter), forgot password & OTP UI |
| `frontend/src/api.ts` | Typed HTTP client (`GET`/`POST`/`PATCH`/`DELETE`/`upload`), auto token refresh on `401`, INR paise & date formatters |
| `frontend/src/types.ts` | Shared TypeScript types for roles, users, domains, module schemas, forms, and actions |
| `frontend/src/modulesConfig.ts` | Declarative schema for all workspace modules, create forms, upload tabs, and inline row actions |
| `frontend/src/ManufacturerWorkspace.tsx` | Main shell: topbar, search filter, phase-grouped navigation, view router |
| `frontend/src/components/OverviewDashboard.tsx` | Live MongoDB KPI cards, system online status, outsourcing lifecycle strip, platform area grid |
| `frontend/src/components/RegistrationWizard.tsx` | Multi-step vendor & consultant onboarding wizard with verification submission |
| `frontend/src/components/ModuleWorkspace.tsx` | Reusable live CRUD engine, search bar, inline typed action modals, file uploads, clean key-value details grid |
| `frontend/src/components/MatchmakingPanel.tsx` | Dedicated AI Matchmaking view with 7 weight sliders, factor score bars, shortlisting & feedback |
| `frontend/src/components/LedgerPanel.tsx` | Dedicated Double-Entry Ledger view with trial balance, balanced journal posting, accounts & settlements |
| `frontend/src/styles.css`, `auth.css`, `workspace.css` | Application, authentication, and modular workspace styles |
| `frontend/wait-for-api.mjs` | Waits for local API port `8001` before starting Vite during `npm run dev` |

---

## 9. Repository Layout

```text
Attha.ai/
├── backend/
│   ├── config.py                  # Pydantic environment settings
│   ├── database.py                # Async PyMongo connection, indexes & seeding
│   ├── main.py                    # FastAPI app, CORS, request IDs, error handlers & routers
│   ├── rate_limit.py              # slowapi rate limiter
│   ├── requirements.txt           # Python dependencies
│   ├── run-api.mjs                # Starts Uvicorn using workspace .venv
│   ├── core/                      # Constants, RBAC roles, audit chain & pagination helpers
│   ├── middleware/                # Auth & role dependencies
│   ├── utils/                     # Password hashing, JWT/cookie helpers, response envelopes
│   ├── modules/                   # 23 domain packages implementing all 25 functional modules
│   └── tests/live_smoke.py        # End-to-end QA smoke test script
├── frontend/
│   ├── src/                       # React/TypeScript SPA
│   └── wait-for-api.mjs           # Dev startup coordinator
├── docs/
│   ├── PROJECT_DOCUMENTATION.md   # This document
│   └── auth-registration-company-dashboard.md
├── Dockerfile                     # Production container for Railway
├── railway.json                   # Railway Docker build & healthcheck config
├── vercel.json                    # Vercel build & same-origin /api rewrite config
├── vite.config.ts                 # Local dev proxy & graceful 503 handler
├── package.json
├── .env.example                   # Safe template (no real credentials)
└── .gitignore
```

---

## 10. Local Development

### Prerequisites
- Node.js 20+
- Python 3.12+ (virtual environment in `.venv` with `backend/requirements.txt` installed)
- MongoDB local instance or MongoDB Atlas cluster

### Setup & Run
```powershell
# 1. Configure environment variables
Copy-Item .env.example .env
# Edit .env with your MONGODB_URI and a random JWT_SECRET (>=32 chars)

# 2. Install frontend packages
npm install

# 3. Start API (port 8001) + Web (port 5173)
npm run dev
```

- Local Web UI: `http://localhost:5173`
- Local API: `http://127.0.0.1:8001`
- Local Swagger Docs: `http://127.0.0.1:8001/docs`
- Local Health: `http://127.0.0.1:8001/api/v1/health`

### Build & Checks
```powershell
npm run build                                         # TypeScript check + Vite production build
.venv\Scripts\python.exe -m compileall -q backend     # Python syntax check
.venv\Scripts\python.exe -m backend.tests.live_smoke  # Live QA smoke test (non-production DB only)
```

---

## 11. Environment Variables

| Variable | Example | Purpose |
| --- | --- | --- |
| `MONGODB_URI` | `mongodb+srv://...` | MongoDB connection string (note: Railway also aliases `MONGODB_URI=${{MONGODB_URL}}`) |
| `MONGODB_DATABASE` | `attha` | Database name |
| `JWT_SECRET` | *(48-byte random string)* | Secret for HS256 JWT access tokens (≥32 chars required) |
| `JWT_ISSUER` | `attha.ai` | Expected JWT `iss` claim |
| `ACCESS_TOKEN_MINUTES` | `15` | Access cookie lifetime |
| `REFRESH_TOKEN_DAYS` | `30` | Refresh cookie lifetime when "Remember me" is enabled |
| `BCRYPT_ROUNDS` | `12` | bcrypt work factor |
| `LOGIN_RATE_LIMIT` | `5/minute` | `slowapi` login rate limit |
| `WEB_ORIGIN` | `https://attha-ai.vercel.app` | Allowed CORS origin |
| `COOKIE_SECURE` | `true` (prod) / `false` (local) | Sets `Secure` flag on `HttpOnly` auth cookies |
| `PORT` | `8001` | Uvicorn listening port |

> **Security reminder:** Never commit `.env` or real connection strings. Generate `JWT_SECRET` with:
> `python -c "import secrets; print(secrets.token_urlsafe(48))"`

---

## 12. Future Production Enhancements

1. **External providers:** Wire licensed UPI payment aggregator + signed webhooks, AWS S3 private storage with short-lived pre-signed URLs, AWS KMS encryption, authorized eSign + RFC-3161 timestamping, Email/SMS/WhatsApp/OTP/MFA delivery, Amazon Bedrock AI extraction jobs, and Hyperledger Fabric anchoring.
2. **Security hardening:** Rotate MongoDB Atlas credentials if previously exposed in `.env.example`, move `slowapi` rate limiting to Redis for horizontal scaling, add CSRF tokens for any cross-origin deployments, and enforce email/mobile verification gates before privileged actions.
3. **Automated testing:** Expand beyond `live_smoke.py` to a `pytest` + `httpx` suite covering cross-tenant authorization (IDOR), approval-to-payment gating, double-entry ledger balance invariants, and reverse auction confidentiality.
4. **Operational cleanup:** Push the latest local defensive quote-stripping fix in `backend/database.py` to `main`, remove unused `zod` dependency from `package.json`, and replace `IMPLEMENTATION_ANALYSIS.md`'s earlier Node/Express proposal with a reference to this document.
