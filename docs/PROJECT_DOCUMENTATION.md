# Attha.ai — Complete Project Guide ("What is What")

**Attha.ai** is a B2B collaborative manufacturing-outsourcing marketplace and industrial services platform. It connects **buyers** who need parts or assemblies manufactured with **verified manufacturers/MSME workshops**, **engineering/quality/PMC/financial consultants**, **quality inspectors**, **facilitation centres**, **finance partners**, **auditors**, **security officers**, and **administrators** — managing the entire lifecycle from requirement posting to matchmaking, bidding, contracts, production, quality inspection, milestone approvals, escrow-style payouts, and double-entry accounting.

---

## 1. Live Production URLs & Status

| Component | Platform | URL | Current Status |
| --- | --- | --- | --- |
| **Web Frontend** | Vercel | https://attha-ai.vercel.app | Live (`READY`, public, responsive desktop/tablet/mobile) |
| **Backend API** | Railway | https://attha-api-production.up.railway.app | Live (`SUCCESS`, `status: "ok"`) |
| **API Health Check** | Vercel → Railway | https://attha-ai.vercel.app/api/v1/health | `database: "connected"`, `modules_mounted: 29` |
| **OpenAPI / Swagger UI** | Railway | https://attha-api-production.up.railway.app/docs | `328` paths · `379` operations (OpenAPI `3.1.0`) |
| **Source Code** | GitHub | https://github.com/Narasimha4228/attha.ai | Branch `main` (auto-deploys backend to Railway) |
| **Database** | MongoDB Atlas | Database: `attha` | Seeded with **106** interconnected sample manufacturing records |

> **Why `/api` goes through Vercel:** [vercel.json](../vercel.json) rewrites `/api/:path*` → `https://attha-api-production.up.railway.app/api/:path*`. That keeps browser requests **same-origin**, so `HttpOnly`, `Secure`, `SameSite=Lax` login cookies work reliably across desktop and mobile browsers without cross-site cookie blocking.
>
> **Deploy note:** Railway auto-deploys from `main`. Vercel builds for `attha-ai` are currently triggered manually via deployment (unless Git integration is linked in Vercel Project Settings).

---

## 2. How the System Fits Together

```mermaid
flowchart LR
  User["User (Desktop / Tablet / Mobile)"] --> Vercel["Vercel (React 18 + Vite SPA)"]
  Vercel -->|"/api/:path* rewrite"| Railway["Railway (FastAPI + Uvicorn Docker Container)"]
  Railway --> Auth["JWT Access Cookie + Refresh Sessions + RBAC"]
  Railway --> Modules["25+ Modular API Domains (/api/v1)"]
  Modules --> Mongo["MongoDB Atlas (async PyMongo)"]
  Modules --> Audit["Hash-Chained Audit Log (audit_events)"]
  Modules --> SMTP["SMTP Email (Password Reset, 503 if unset)"]
  Modules --> Ext["External Providers (503 until configured)"]
```

### Technology Stack

| Layer | Technology | What it does |
| --- | --- | --- |
| **Frontend** | React 18, TypeScript 5.7, Vite 6, custom CSS | Single-page web app with responsive desktop/tablet/mobile layouts, auth screens, popup toasts, and 25+ module workspaces |
| **Backend** | Python 3.12, FastAPI, Pydantic v2, Uvicorn | REST API under `/api/v1`, request validation, OpenAPI 3.1 docs, standardized response envelopes |
| **Database** | MongoDB Atlas (`pymongo` `AsyncMongoClient`, `tz_aware=True`) | Stores users, companies, vendors, requirements, bids, projects, inspections, payments, balanced ledger entries, and audit logs |
| **Security & Auth** | `bcrypt`, HS256 JWT access cookies, opaque hashed refresh sessions, `slowapi` | Password hashing, short-lived access cookies, refresh rotation, rate limiting, role + ownership checks |
| **Data Conventions** | Integer paise (`*_paise`) & ISO-8601 UTC (`Z`) | Eliminates floating-point money rounding bugs and timezone mismatches |
| **Hosting** | Docker (`Dockerfile`) on Railway + static SPA on Vercel | Containerized backend API + global CDN frontend |

---

## 3. End-to-End Manufacturing Lifecycle

```mermaid
flowchart TD
  A["1. Register & Verify\n(Users, Vendors, Companies)"] --> B["2. Post Requirement\n(Specs, BOM, Drawings)"]
  B --> C["3. AI Matchmaking\n(7-Factor Weighted Scoring)"]
  C --> D["4. RFQ & Quotes\n(Confidential Vendor Bids)"]
  D --> E["5. Reverse Auction\n(Sealed Lowering Bids)"]
  E --> F["6. Vendor Evaluation\n(Tech + Finance + Quality)"]
  F --> G["7. Contract & Purchase Order\n(Agreements & POs)"]
  G --> H["8. Project Execution\n(Tasks & Batch Deliveries)"]
  H --> I["9. Quality Inspection\n(Plans, Checks & NCRs)"]
  H --> J["10. Milestone Evidence\n(Technical Completion)"]
  J --> K["11. Independent Approvals\n(Multi-Party Sign-off)"]
  K --> L["12. Payment Authorization\n(Gated on Approvals)"]
  L --> M["13. Commission, Settlement\n& Double-Entry Ledger"]
  M --> N["14. Refunds, Disputes\n& Vendor Ratings"]
```

---

## 4. Complete File-by-File Map ("What is What")

### Root Configuration & Deployment Files

| File | What it is |
| --- | --- |
| [Dockerfile](../Dockerfile) | Builds the Python 3.12 production container for Railway and starts Uvicorn on `$PORT` |
| [railway.json](../railway.json) | Railway deployment config (Docker build, restart policy, `/api/v1/health` healthcheck) |
| [vercel.json](../vercel.json) | Vercel build output config, SPA fallback routing, and `/api/:path*` proxy rewrite to Railway |
| [.dockerignore](../.dockerignore) / [.vercelignore](../.vercelignore) | Keeps build uploads clean by excluding `.venv`, `node_modules`, `.env`, caches |
| [package.json](../package.json) | Frontend npm scripts (`npm run dev`, `npm run build`, `npm run preview`) and dependencies |
| [vite.config.ts](../vite.config.ts) | Vite bundler config + local `/api` proxy to `http://127.0.0.1:8001` with graceful `503` handler when API is still starting |
| [tsconfig.json](../tsconfig.json) | TypeScript compiler configuration for the React frontend |
| [index.html](../index.html) | Root HTML shell that mounts the React app |
| [.env.example](../.env.example) | Safe environment variable template (no real secrets) including `SMTP_*` placeholders |
| [.gitignore](../.gitignore) | Prevents `.env`, `.venv`, `node_modules`, `dist`, and temp files from being committed |

### Backend (`backend/`)

| File / Folder | What it is |
| --- | --- |
| [backend/main.py](../backend/main.py) | FastAPI app entrypoint: CORS, `x-request-id` middleware, global error envelopes, `/api/v1/health`, `/api/v1/platform/domains`, and mounting of all routers |
| [backend/config.py](../backend/config.py) | Pydantic settings loader reading `.env` / environment variables (`MONGODB_URI`, `JWT_SECRET`, `WEB_ORIGIN`, `COOKIE_SECURE`, `SMTP_*`, etc.) |
| [backend/database.py](../backend/database.py) | Async MongoDB connection (strips accidental quotes), partial unique index creation + automatic legacy index migration, TTL indexes (`sessions`, `password_resets`), and idempotent seeding of classifications + 8 ledger accounts (`1000`–`5000`) |
| [backend/rate_limit.py](../backend/rate_limit.py) | `slowapi` rate limiter instance (e.g., `5/minute` login/password reset protection) |
| [backend/requirements.txt](../backend/requirements.txt) | Python dependencies (`fastapi`, `uvicorn`, `pymongo`, `bcrypt`, `PyJWT`, `slowapi`, `pydantic-settings`, etc.) |
| [backend/run-api.mjs](../backend/run-api.mjs) | Helper script used by `npm run dev` to launch Uvicorn from the workspace `.venv` |
| `backend/core/constants.py` | Central definitions: all 14 roles, public roles, platform domain catalog, default classifications, 8 chart-of-accounts entries |
| `backend/core/helpers.py` | Shared helpers: ID generator (`AT-XXX-...`), UTC timestamps, JSON serialization, role/ownership RBAC (`check_owner_or_role`), SHA-256 hash helper, `append_audit_event`, `emit_notification`, pagination |
| `backend/middleware/auth.py` | Reads `HttpOnly` JWT access cookie (or Bearer token), verifies signature/issuer/expiry, loads active user |
| `backend/middleware/permissions.py` | `require_roles(...)` dependency enforcing role-based access control |
| `backend/utils/security.py` | `bcrypt` hashing/verification, HS256 JWT creation/decoding, opaque refresh/reset token generation, cookie helpers |
| `backend/utils/responses.py` | Standard `{ success, data, meta }` response envelope helper |
| [backend/scripts/seed_professional_data.py](../backend/scripts/seed_professional_data.py) | Idempotent seed script that imported 106 interconnected Indian B2B manufacturing sample records into MongoDB Atlas |
| [backend/tests/live_smoke.py](../backend/tests/live_smoke.py) | End-to-end live QA smoke test script (creates temp QA users/company, verifies flows, cleans up; do **not** run on prod data) |
| `backend/modules/*` | 23 modular domain folders implementing all 25+ API domains (detailed in Section 5) |

### Frontend (`frontend/`)

| File | What it is |
| --- | --- |
| [frontend/src/main.tsx](../frontend/src/main.tsx) | React entrypoint mounting `<App />` |
| [frontend/src/App.tsx](../frontend/src/App.tsx) | Root shell: startup auth session check (with retry while local API boots), auth/workspace switching, and global animated **toast popup notifications** |
| [frontend/src/AuthPages.tsx](../frontend/src/AuthPages.tsx) | Sign-in, registration (all public roles + password strength meter), forgot password request, and password reset UI (reads `?reset_token=` from email link) with popup feedback |
| [frontend/src/api.ts](../frontend/src/api.ts) | Typed API client (`GET`/`POST`/`PATCH`/`DELETE`/file upload), automatic `401` token refresh, `Idempotency-Key` support, INR paise formatter (`formatPaise`), date formatter (`formatDate`) |
| [frontend/src/types.ts](../frontend/src/types.ts) | Shared TypeScript interfaces for users, roles, domains, module definitions, forms, actions, and API envelopes |
| [frontend/src/modulesConfig.ts](../frontend/src/modulesConfig.ts) | Declarative configuration for all 25+ sidebar modules: endpoints, columns, create forms, upload tabs, and inline row actions |
| [frontend/src/ManufacturerWorkspace.tsx](../frontend/src/ManufacturerWorkspace.tsx) | Main logged-in workspace shell: top bar, searchable phase-grouped sidebar, slide-in **mobile drawer menu**, and view router |
| [frontend/src/components/OverviewDashboard.tsx](../frontend/src/components/OverviewDashboard.tsx) | Dashboard home: live MongoDB KPI cards, backend online indicator, lifecycle workflow strip, and clickable platform area cards |
| [frontend/src/components/RegistrationWizard.tsx](../frontend/src/components/RegistrationWizard.tsx) | Multi-step onboarding wizard for vendors/manufacturers and consultants |
| [frontend/src/components/ModuleWorkspace.tsx](../frontend/src/components/ModuleWorkspace.tsx) | Reusable live CRUD UI engine for modules: search/filter, create forms, file upload support, inline action modals, and clean details grid (no raw JSON/API jargon shown to users) |
| [frontend/src/components/MatchmakingPanel.tsx](../frontend/src/components/MatchmakingPanel.tsx) | Interactive AI Matchmaking UI with 7 weight sliders, score breakdowns, shortlisting, and feedback |
| [frontend/src/components/LedgerPanel.tsx](../frontend/src/components/LedgerPanel.tsx) | Dedicated Double-Entry Ledger UI showing trial balance, accounts, balanced journal entry posting, and settlements |
| `frontend/src/styles.css` | Base typography, color tokens, and global utility styles |
| `frontend/src/auth.css` | Login, registration, forgot/reset password styling |
| `frontend/src/workspace.css` | Workspace layout, cards, tables, modals, toast popups, and **responsive breakpoints (`≤960px`, `≤640px`, `≤380px`)** |
| [frontend/wait-for-api.mjs](../frontend/wait-for-api.mjs) | Dev helper that waits for local port `8001` before starting Vite to prevent proxy `ECONNREFUSED` errors |

### Documentation (`docs/`)

| File | What it is |
| --- | --- |
| [docs/PROJECT_DOCUMENTATION.md](./PROJECT_DOCUMENTATION.md) | This complete project guide |
| [docs/auth-registration-company-dashboard.md](./auth-registration-company-dashboard.md) | Earlier focused guide on auth, registration, company discovery, and dashboard |

---

## 5. Complete Backend API Catalogue (328 Paths · 379 Operations)

All endpoints live under `/api/v1` and return standardized envelopes:

- **Success:** `{ "success": true, "data": ..., "meta": { "requestId": "req_...", "timestamp": "...Z" } }`
- **Error:** `{ "success": false, "error": { "code": "ERROR_CODE", "message": "...", "details": [] }, "meta": { "requestId": "req_..." } }`

| Tag / Module | Base Path | Ops | What it does | Live vs External Provider |
| --- | --- | ---: | --- | --- |
| `01 - Identity & Authentication` | `/api/v1/auth` | 15 | Register, login, logout, refresh, `/me`, sessions list/revoke, forgot/reset password | Core + `password_resets` live (`503` for OTP/MFA/email-SMS verify, and `503` for forgot-password until `SMTP_*` is configured) |
| `02 - Users & Roles` | `/api/v1/users` | 14 | User profile, directory, role assignments, delegations, status management | Live |
| `03 - Manufacturer Registry` | `/api/v1/vendors` | 18 | Vendor profiles, machinery, capabilities, certifications, capacity, financial profiles, verification | Live |
| `03b - Companies (Legacy Compatible)` | `/api/v1/companies` | 9 | Verified public company discovery, multi-filter search, company management | Live |
| `04 - Industry Classification` | `/api/v1/classifications` | 9 | Sectors, industries, processes, materials, products, machinery, skills, certifications | Live (seeded master data) |
| `05a - Principal Indent Management` | `/api/v1/indents` & `/api/v1/approvals/my-pending` | 31 | Multi-section Principal indents, BOQ auto-totals, protected doc upload/download, configurable sequential/parallel/hybrid approvals, audit trail, RFQ & AI matching launch | Live |
| `05 - Requirements Management` | `/api/v1/requirements` | 12 | Buyer briefs, BOM items, technical specs, drawings metadata, status workflow | Live |
| `06 - AI Matchmaking` | `/api/v1/matching` | 7 | Deterministic 7-factor weighted vendor scoring, shortlisting, feedback | Live (explainable advisory scorer) |
| `07 - RFQ Management` | `/api/v1/rfqs` | 8 | Create RFQs, invite vendors, confidential quotes, amendments | Live |
| `08 - Reverse Auction` | `/api/v1/auctions` | 13 | Sealed reverse auctions, strictly-decreasing bids, award justification | Live |
| `09 - Vendor Evaluation & Selection` | `/api/v1/evaluations` | 10 | Weighted technical, financial, and quality scoring sheets | Live |
| `10 - Contracts` | `/api/v1/contracts` | 9 | Contracts lifecycle, terms, history (`provider_required` for external eSign) | Live (metadata) |
| `10b - Purchase Orders` | `/api/v1/orders` | 8 | PO issuance, confirmation, tracking linked to contracts | Live |
| `11 - Project Management` | `/api/v1/projects` | 11 | Manufacturing projects, tasks, batch deliveries & tracking | Live |
| `12 - Milestone Management` | `/api/v1/milestones` | 10 | Milestone schedules, evidence upload metadata, technical completion | Live |
| `13 - Approval Management` | `/api/v1/milestone-approvals` | 9 | Independent multi-party approval decisions (buyer + quality inspector) | Live |
| `14 - Quality & Inspection` | `/api/v1/quality` | 16 | Inspection plans, scheduled/completed checks, pass/fail certs, non-conformances (NCRs) | Live |
| `15 - Consultants` | `/api/v1/consultants` | 10 | Engineering, quality, PMC, and financial consultant registry | Live |
| `15b - Consultant Assignments` | `/api/v1/consultant-assignments` | 9 | Assign consultants to projects, reports, invoices, approval status | Live |
| `16 - Document & Knowledge Vault` | `/api/v1/vaults` | 14 | Entity & transaction vault records and object metadata | Metadata live (`503` for AWS S3 signed URLs) |
| `16b - Key Management Service` | `/api/v1/kms` | 6 | Key metadata registry (never returns raw key material) | Metadata live (`503` for AWS KMS crypto/rotate) |
| `17 - UPI & Payment Gateway` | `/api/v1/payments` | 12 | Payment orders with strict approval gate (`409` if milestone unapproved) | Auth gate live (`503` for live UPI Intent/QR/webhooks) |
| `17b - Beneficiaries` | `/api/v1/beneficiaries` | 7 | Vendor bank/UPI beneficiary records & verification status | Live |
| `18 - Commission & Revenue` | `/api/v1/commissions` | 8 | Basis-point commission rules & integer-paise accruals | Live |
| `19 - Settlements` | `/api/v1/settlements` | 7 | Vendor settlement records and reconciliation status | Live |
| `19b - Financial Ledger` | `/api/v1/ledger` | 8 | Chart of accounts, trial balance, balanced append-only double-entry journals | Live |
| `20 - Refunds` | `/api/v1/refunds` | 7 | Refund request workflow & review | Workflow live (`503` for gateway execution) |
| `20b - Disputes` | `/api/v1/disputes` | 8 | Dispute filing, evidence, investigation notes, resolution | Live |
| `21 - Digital Signature & Stamping` | `/api/v1/digital-identity` | 12 | Cert/signature request metadata + hash-chained digital stamps | Hash stamps live (`503` for CA eSign & RFC-3161 TSA) |
| `22 - Notifications` | `/api/v1/notifications` | 9 | In-app notifications, read/unread state, templates | In-app live (Email/SMS/WhatsApp marked `provider_required`) |
| `22b - Facilitation Centres` | `/api/v1/facilitation-centres` | 11 | MSME centres, operators, and assistance cases (no signing on behalf of users) | Live |
| `23 - Analytics & Performance` | `/api/v1/analytics` | 12 | Dashboard KPI summary and live MongoDB aggregations | Live |
| `23b - External Integrations` | `/api/v1/integrations` | 10 | Integration provider registry & webhook metadata | Registry live (`503` for live sync/test/rotation) |
| `24 - Security & Audit` | `/api/v1/security` | 11 | Audit logs, access reviews, risk assessments, session revocation, hash-chain verifier | Live |
| `24b - AI & Amazon Bedrock` | `/api/v1/ai` | 12 | Model catalog & AI job tracking | Metadata live (`503` for Amazon Bedrock LLM calls) |
| `25 - Administration` | `/api/v1/admin` | 15 | Platform health, domain listing, system configs | Live |
| `25b - Blockchain (Hyperledger Fabric)` | `/api/v1/blockchain` | 8 | Off-chain SHA-256 document hash registry | Off-chain hash live (`503` for Fabric tx anchoring) |
| `Compatibility` | `/api/v1` | 5 | Safe multipart certification upload (10 MB cap + magic-byte check) & vendor ratings | Live |

---

## 6. Auth, Roles & Security Rules

### Roles (14 total in `backend/core/constants.py`)
- **Publicly selectable on registration:** `buyer`, `vendor`, `manufacturer` (alias), `facilitation_centre`, `engineering_consultant`, `quality_inspector`, `project_management_consultant`, `financial_consultant`, `consultant`, `finance_partner`.
- **Admin-provisioned only (blocked from public signup with `403`):** `administrator`, `finance_officer`, `auditor`, `security_officer`.

### Password Reset & Auth Feedback
- **Invalid credentials:** Returns a standardized clear message and triggers an animated popup toast in the UI.
- **Auth popup toasts:** Shown globally on successful login, registration, logout, invalid credentials, and password reset requests/completions.
- **Forgot / Reset Password flow:** Stores hashed single-use reset tokens in `db.password_resets` (with TTL auto-expiry) and sends reset links via SMTP when `SMTP_*` variables are configured; returns an honest `503` message when SMTP is not configured.

### Core Business & Security Invariants
1. **Strict payment separation:** Marking a milestone technically complete does **not** approve it. Payment authorization (`POST /payments/orders/{id}/authorize`) fails with `409` until **every** required independent `milestone_approvals` record is `approved`.
2. **Integer paise money:** Every monetary field uses `*_paise` integers (never floats).
3. **Balanced double-entry ledger:** Journal entries enforce `sum(debit_paise) == sum(credit_paise)` and are append-only/immutable.
4. **Bid & quote confidentiality:** Vendors see only their own RFQ quotes and auction bids. Auction owners cannot bid on their own auctions. Reverse bids must strictly decrease.
5. **Facilitation centre boundary:** Operators assist MSMEs with cases/docs but cannot approve milestones or sign on behalf of participants.
6. **Explainable matchmaking:** Fixed 7-factor weights (`25%` technical, `20%` machinery, `15%` quality cert, `15%` experience, `10%` financials, `10%` location, `5%` capacity) — advisory only, never auto-awards contracts.
7. **Hash-chained audit trail:** `append_audit_event()` links every audit record via SHA-256 `previous_hash` → `event_hash`, verifiable via `POST /api/v1/security/audit/verify`.
8. **Safe file uploads:** Multipart uploads stream in chunks (10 MB max) and check magic bytes (`%PDF`, JPEG, PNG).
9. **Honest external boundaries:** Unconfigured third-party services always return explicit `503` instead of faking success.
10. **No secrets in responses:** No plaintext passwords, password hashes, raw KMS keys, or internal server paths are ever returned.

---

## 7. MongoDB Collections & Seeded Professional Data

### Collection Groups
- **Identity & Auth:** `users`, `sessions`, `password_resets`, `delegations`
- **Directory & Master Data:** `companies`, `vendors`, `cls_sectors`, `cls_industries`, `cls_processes`, `cls_materials`, `cls_products`, `cls_machinery`, `cls_skills`, `cls_certifications`
- **Sourcing & Procurement:** `indents`, `indent_items`, `indent_documents`, `indent_approvals`, `indent_audit_logs`, `indent_upload_tokens`, `counters`, `requirements`, `match_results`, `rfqs`, `auctions`, `bids`, `evaluations`, `contracts`, `purchase_orders`
- **Execution & Quality:** `projects`, `tasks`, `deliveries`, `milestones`, `milestone_approvals`, `inspection_plans`, `inspections`, `non_conformances`, `ratings`
- **Consultants & Vault:** `consultants`, `consultant_assignments`, `entity_vaults`, `transaction_vaults`, `vault_objects`, `kms_keys`
- **Finance:** `beneficiaries`, `commission_rules`, `commission_accruals`, `settlement_records`, `ledger_accounts` (8 seeded accounts `1000`–`5000`), `journal_entries`, `payment_orders`, `refund_requests`, `disputes`
- **Trust, Support & Ops:** `digital_certificates`, `signature_requests`, `digital_stamps`, `notifications`, `notification_templates`, `analytics_reports`, `security_alerts`, `risk_assessments`, `audit_events`, `configurations`, `facilitation_centres`, `assistance_cases`, `integrations`, `webhooks`, `ai_jobs`, `fabric_transactions`, `document_hashes`

### Index Strategy
- All domain unique ID indexes use `partialFilterExpression: { "<id_field>": { "$type": "string" } }` to prevent `DuplicateKeyError` on legacy documents missing newer ID fields.
- Startup in [backend/database.py](../backend/database.py) automatically drops and recreates any older non-partial index matching the same name.
- TTL indexes (`expireAfterSeconds: 0`) auto-clean expired `sessions` and `password_resets`.

### Imported Professional Seed Dataset (106 records)
Inserted idempotently by [backend/scripts/seed_professional_data.py](../backend/scripts/seed_professional_data.py) (re-running inserts `0` duplicates):
- **Users & Directory:** `10` non-admin `@demo.attha.ai` stakeholders, `6` verified Indian manufacturers (`vendors` + `companies`) across Pune, Hyderabad, Chennai, Ahmedabad, Bengaluru, and Visakhapatnam.
- **Sourcing:** `5` requirements, `2` weighted matchmaking runs, `3` RFQs with confidential quotes, `3` reverse auctions, `4` bids, `2` evaluations.
- **Execution & Quality:** `3` contracts, `3` POs, `4` projects, `3` tasks, `2` deliveries, `4` milestones, `4` independent approvals, `2` inspection plans, `4` inspections, `2` non-conformances.
- **Services & Support:** `3` consultants, `2` assignments, `2` facilitation centres, `3` ratings.
- **Finance:** `3` verified beneficiaries, `3` commission rules, `3` payment orders (authorized only where milestones are approved), `2` commission accruals, `2` settlements, `2` balanced double-entry journals, `1` dispute, `1` refund request.
- **Trust & Alerts:** `1` entity vault, `1` SHA-256 document hash, `1` hash-chained digital stamp, `4` unread notifications linked to the primary existing user, plus `1` audit event (`seed.professional_data.imported`).

---

## 8. Frontend Features & Responsive Design

- **Business-friendly UI:** End users never see raw API routes, Swagger URLs, JSON blobs, or developer `(503)` codes.
- **Mobile & Tablet Responsive:**
  - Desktop (`>960px`): fixed phase-grouped sidebar with instant module search.
  - Tablet / Phone (`≤960px`, `≤640px`, `≤380px`): collapsible slide-in navigation drawer, stacked cards/grids, horizontal scroll tables, and `16px` mobile inputs to avoid iOS auto-zoom.
- **Global Toast Feedback:** Animated popups for sign-in, registration, invalid credentials, logout, and password reset status.
- **Dedicated Rich Views:**
  - `OverviewDashboard` (live DB KPIs & lifecycle strip)
  - `MatchmakingPanel` (interactive 7-factor weight sliders)
  - `LedgerPanel` (trial balance, accounts, balanced journal entry form)
  - `RegistrationWizard` (multi-step vendor/consultant onboarding)
  - `ModuleWorkspace` (searchable tables, inline modals, file uploads, key-value detail grid)

---

## 9. Local Development & Useful Commands

```powershell
# 1. Setup environment variables
Copy-Item .env.example .env
# Fill in MONGODB_URI and a random JWT_SECRET (>=32 characters)

# 2. Install frontend packages
npm install

# 3. Run API (port 8001) + Vite Web UI (port 5173)
npm run dev
```

- **Local UI:** `http://localhost:5173`
- **Local API:** `http://127.0.0.1:8001`
- **Local Swagger:** `http://127.0.0.1:8001/docs`
- **Local Health:** `http://127.0.0.1:8001/api/v1/health`

```powershell
# Build & syntax verification
npm run build
.venv\Scripts\python.exe -m compileall -q backend

# Re-run idempotent professional seed (inserts only missing demo records)
.venv\Scripts\python.exe -m backend.scripts.seed_professional_data

# QA smoke test (non-production DB only!)
.venv\Scripts\python.exe -m backend.tests.live_smoke
```

---

## 10. Environment Variables

| Variable | Example | Purpose |
| --- | --- | --- |
| `MONGODB_URI` | `mongodb+srv://...` | MongoDB connection string (Railway aliases `MONGODB_URI=${{MONGODB_URL}}`) |
| `MONGODB_DATABASE` | `attha` | Database name |
| `JWT_SECRET` | *(48-byte random string)* | Secret for HS256 JWT access cookies (≥32 chars) |
| `JWT_ISSUER` | `attha.ai` | Expected JWT `iss` claim |
| `ACCESS_TOKEN_MINUTES` | `15` | Access cookie lifetime |
| `REFRESH_TOKEN_DAYS` | `30` | Refresh session lifetime |
| `BCRYPT_ROUNDS` | `12` | bcrypt work factor |
| `LOGIN_RATE_LIMIT` | `5/minute` | Rate limit on `/auth/login` |
| `WEB_ORIGIN` | `https://attha-ai.vercel.app` | Allowed CORS origin |
| `COOKIE_SECURE` | `true` (prod) / `false` (local) | Sets `Secure` cookie attribute |
| `PORT` | `8001` | Uvicorn listening port |
| `SMTP_HOST` / `SMTP_PORT` | `smtp.example.com` / `587` | SMTP server for forgot-password emails |
| `SMTP_USER` / `SMTP_PASSWORD` | *(secret)* | SMTP credentials |
| `SMTP_FROM` / `SMTP_USE_TLS` | `no-reply@attha.ai` / `true` | Sender address & STARTTLS flag |

> **Never commit `.env` or real secrets.** Generate `JWT_SECRET` with:
> `python -c "import secrets; print(secrets.token_urlsafe(48))"`

---

## 11. What Needs External Setup / Recommended Next Steps

1. **Email delivery (Forgot Password & Notifications):** Railway Hobby/free may block outbound SMTP ports (`25`/`465`/`587`), so either set working `SMTP_*` env vars or integrate an HTTPS email API (e.g., Resend or Brevo).
2. **External enterprise providers (currently honest `503`):**
   - Live UPI Intent / QR / signed payment webhooks & refund execution
   - AWS S3 private file storage + pre-signed URLs
   - AWS KMS encryption / rotation
   - Authorized CA eSign & RFC-3161 Timestamp Authority
   - SMS / WhatsApp / OTP / MFA delivery
   - Amazon Bedrock AI extraction
   - Hyperledger Fabric blockchain anchoring
3. **Security & Ops:**
   - Rotate MongoDB Atlas password if it was ever shared or committed earlier.
   - Link GitHub repo `Narasimha4228/attha.ai` in Vercel Project Settings if you want automatic Vercel deploys on every push to `main`.
   - Move `slowapi` rate limiting to Redis when scaling beyond a single backend instance.
   - Expand automated testing beyond `live_smoke.py` with a `pytest` + `httpx` suite covering RBAC, IDOR, approval-to-payment gating, and ledger balance invariants.
