# Attha.ai Identity, Registration and Dashboard Architecture

## 1. Scope and current implementation

This document describes the implementation currently in this repository. It covers login, public registration, vendor/company onboarding, consultant registration, and the role-aware workspace. It is not a statement that every marketplace module shown in product mock-ups is already backed by an API.

### Technology

- Frontend: React, TypeScript and Vite (`frontend/src/App.tsx`, `frontend/src/ManufacturerWorkspace.tsx`).
- Backend: Python, FastAPI, Pydantic v2 and async PyMongo (`backend/main.py`).
- Database: MongoDB collections `users`, `companies`, `sessions`, and `requirements`.
- Authentication: bcrypt password hashes, signed access JWT, opaque rotating refresh tokens, and HttpOnly cookies.
- API reference: `http://127.0.0.1:8001/docs` (OpenAPI 3.1).

```mermaid
flowchart LR
  Browser[React workspace] -->|Vite /api proxy| API[FastAPI routers]
  API --> Auth[Auth module]
  API --> Users[Users module]
  API --> Companies[Companies module]
  API --> Requirements[Requirements module]
  Auth --> UsersDB[(MongoDB users)]
  Auth --> SessionsDB[(MongoDB sessions)]
  Users --> UsersDB
  Companies --> CompaniesDB[(MongoDB companies)]
  Requirements --> RequirementsDB[(MongoDB requirements)]
```

## 2. Roles and account creation

| Role | Public registration | Main workspace purpose |
|---|---|---|
| `buyer` | Yes | Create/view the signed-in buyer's requirements and discover verified vendors |
| `vendor` | Yes | Create a vendor account; complete its company profile from Company dashboard |
| `manufacturer` | Legacy existing value | Existing stored accounts continue to work as vendor accounts |
| `consultant` | Yes | Save a consultant/agency registration profile |
| `administrator` | No | Reserved for provisioned accounts; public registration is rejected |

All signed-in roles share the workspace shell and navigation. Sharing navigation does **not** grant access to another user's private company, financial, or profile data. Public company search returns only its public projection and verified companies by default. Vendor company edits require company membership.

## 3. Login and session lifecycle

### Login

`POST /api/v1/auth/login` accepts an email or mobile number. `identifier` is the current field; the earlier `email` request field remains accepted for compatibility.

```json
{
  "identifier": "buyer@example.com",
  "password": "Example-password-123"
}
```

Or:

```json
{
  "identifier": "9876543210",
  "password": "Example-password-123"
}
```

On success the API returns a safe user projection and sets `attha_access` and `attha_refresh` as HttpOnly cookies. The response never contains a password hash.

```json
{
  "success": true,
  "data": {
    "user": {
      "user_id": "AT-USER-…",
      "full_name": "Ramesh Kumar",
      "email": "buyer@example.com",
      "mobile": "9876543210",
      "account_type": "buyer",
      "account_status": "pending_verification",
      "company_id": null
    }
  },
  "meta": { "requestId": "req_…", "timestamp": "…" }
}
```

The login endpoint is rate-limited (`LOGIN_RATE_LIMIT`, default `5/minute`). Invalid credentials return 401; suspended accounts return 403. The optional `remember_me` boolean uses a one-day refresh lifetime when unchecked and configured `REFRESH_TOKEN_DAYS` when checked. Tokens are held in HttpOnly cookies, not browser local storage.

### Session endpoints

| Method | Endpoint | Behavior |
|---|---|---|
| `GET` | `/api/v1/auth/me` | Return current safe user from the access cookie |
| `POST` | `/api/v1/auth/refresh` | Rotate the refresh session and issue new cookies |
| `POST` | `/api/v1/auth/logout` | Revoke refresh session and delete auth cookies |
| `POST` | `/api/v1/auth/password/forgot` | Currently returns 503 because email delivery is not configured |
| `POST` | `/api/v1/auth/password/reset` | Currently returns 503 because reset-token delivery/storage is not configured |

## 4. Public account registration

`POST /api/v1/auth/register`

```json
{
  "full_name": "Ramesh Kumar",
  "email": "ramesh@example.com",
  "mobile": "9876543210",
  "password": "Example-password-123",
  "confirm_password": "Example-password-123",
  "account_type": "vendor",
  "accepted_terms": true,
  "company_name": "ABC Manufacturing (optional)"
}
```

Registration validates the fields with Pydantic (including Terms acceptance), rejects duplicate email/mobile, hashes the password, generates a user ID, records `accepted_terms_at`, and sets `account_status` to `pending_verification`. A company name is optional; detailed vendor company registration is completed in the Company dashboard after sign-in.

Public `administrator` registration is rejected (403). An administrator must be provisioned through an authorized operational process; there is no public admin signup or admin-provisioning endpoint.

## 5. Vendor company dashboard onboarding

### Flow

1. Vendor signs in and the frontend calls `GET /api/v1/companies/my-company`.
2. If the account already has an associated company, its private company projection is loaded.
3. If no company exists yet, the user opens **Company dashboard** and completes the profile wizard. Saving the first company profile calls `POST /api/v1/companies`.
4. Later draft saves call `PATCH /api/v1/companies/{company_id}`.
5. The company starts with `verification_status: "pending_verification"`. The UI displays the API status and does not calculate or fabricate a rating.

### Company creation API

`POST /api/v1/companies` requires an authenticated vendor/manufacturer account. These fields are required by the current `CompanyCreate` schema:

```json
{
  "company_name": "ABC Manufacturing",
  "company_type": "Private Limited Company",
  "industry": "Automobile",
  "sector": "Engineering",
  "email": "office@example.com",
  "mobile": "9876543210",
  "state": "Andhra Pradesh",
  "district": "Prakasam",
  "city": "Kandukur",
  "address": "Industrial Area",
  "pincode": "523105",
  "registered_name": "ABC Manufacturing Private Limited",
  "gst_number": "",
  "cin_number": "",
  "website": "https://example.com",
  "establishment_year": 2020,
  "manufacturing_processes": ["CNC machining", "Welding"],
  "machinery_capabilities": ["5-axis CNC"],
  "production_capacity": 1000,
  "registration_profile": {
    "udyam_number": "",
    "pan": "",
    "constitution": "Private Limited",
    "materials_handled": "Stainless steel, carbon steel"
  }
}
```

The wizard stores its extended registration data in `registration_profile`, while the searchable fields (company name, type, industry, location, processes, capabilities, and capacity) are stored as company fields. `registration_profile` is returned only in the authorized private company response; it is excluded from public company search.

### Company APIs

| Method | Endpoint | Auth | Purpose |
|---|---|---|---|
| `POST` | `/api/v1/companies` | Required vendor | Create/associate company |
| `GET` | `/api/v1/companies/my-company` | Required | Load own associated company |
| `GET` | `/api/v1/companies/search?name=ABC&page=1&limit=10` | Optional; non-verified statuses require auth | Search public verified vendors |
| `GET` | `/api/v1/companies/{company_id}` | Optional | Public projection for verified companies; private view for authorized member |
| `PATCH` | `/api/v1/companies/{company_id}` | Required company member | Update company fields and profile draft |
| `POST` | `/api/v1/companies/{company_id}/members` | Required company member | Associate an existing vendor user with company |

The company dashboard includes profile steps for company identity, manufacturing capabilities, infrastructure, manpower, experience/certifications, finance, compliance/document references, and review. Values are saved as text/profile data where the current API supports them.

## 6. Consultant registration

Consultants save their own agency profile independently from vendor companies:

| Method | Endpoint | Auth | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/users/me/registration-profile` | Required | Load signed-in consultant profile |
| `PATCH` | `/api/v1/users/me/registration-profile` | Required consultant | Save profile fields under the current user |

Request:

```json
{
  "registration_profile": {
    "agency_name": "Example Inspection Services",
    "organisation_type": "Private Limited Company",
    "services": "NDT inspection, quality audit",
    "team_size": "12"
  }
}
```

Non-consultant accounts receive 403 from the consultant profile update endpoint.

## 7. Buyer requirement integration

| Method | Endpoint | Auth | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/requirements` | Required | List current user's requirements |
| `POST` | `/api/v1/requirements` | Required buyer | Create a requirement |

The buyer dashboard reads requirements from this API; the data is scoped to the signed-in user. Project/order execution is not yet backed by a project API.

## 8. Architecture and responsibilities

```text
backend/
  main.py                         FastAPI app, lifespan, CORS, errors, request IDs, router registration
  config.py                       Environment-backed settings
  database.py                     Async PyMongo connection, indexes, DB dependency
  modules/auth/                   Registration, login, session issue/refresh/logout
  modules/users/                  Current-user profile and consultant registration profile
  modules/companies/              Company create/read/update/search/member operations
  modules/requirements/           Buyer-owned sourcing requirements
  middleware/                     Current-user authentication and role permission helpers
  utils/security.py               Password hashing, JWT/session token utilities
  utils/responses.py              Safe response envelopes and public/private company projections
frontend/src/
  App.tsx                         Login, register, auth bootstrap and top-level role handoff
  ManufacturerWorkspace.tsx       Shared workspace shell, buyer requirement panel,
                                  vendor company wizard, consultant registration wizard
  styles.css                      Login and responsive workspace styling
```

Request path example:

```text
React form → Vite /api proxy → FastAPI router → auth/company controller
→ service validation and authorization → async PyMongo → response projection
```

## 9. Security and operational notes

- Never commit or paste `MONGODB_URI` or `JWT_SECRET`; configure them in local environment secrets.
- Auth cookies are HttpOnly. Production should use HTTPS and `COOKIE_SECURE=true`; review CSRF policy before cross-site deployment.
- Company access checks require authorized membership. Do not expose private registration/financial fields through public search.
- Do not enable admin self-registration. Add audited admin provisioning and explicit admin authorization policies before building admin UI data access.
- The current wizard stores document references/names only. Binary document upload, malware scanning, third-party verification, ratings, signatures and certification review actions need dedicated APIs/storage and reviewer permissions.
- Password reset and OTP login are not operational until delivery providers and token workflows are implemented.
- Mongo-dependent routes return 503 when database configuration/connectivity is unavailable.

## 10. Local run and verification

From the project root:

```powershell
npm run dev
```

The frontend is served at `http://localhost:5173`, API at `http://127.0.0.1:8001`, Swagger at `http://127.0.0.1:8001/docs`, and health at `http://127.0.0.1:8001/api/v1/health`.

Build the frontend with:

```powershell
npm run build
```

