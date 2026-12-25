# Attha.ai workspace starter

The app uses React + TypeScript for the frontend and FastAPI + async PyMongo for the API. The backend file is [backend/main.py](./backend/main.py); the frontend calls it through Vite's `/api` proxy.

## Setup and run

1. Install Node.js 20+ and use the project Python environment. If it is not configured, configure an isolated environment and install `backend/requirements.txt`.
2. Copy `.env.example` to `.env`, set `MONGODB_URI` to your local MongoDB or Atlas connection string, and replace `JWT_SECRET` with a random secret of at least 32 characters. Do not commit `.env`.
3. Install frontend packages and start both services:

```sh
npm install
npm run dev
```

Frontend: `http://localhost:5173` · API: `http://localhost:8001` · Swagger UI: `http://127.0.0.1:8001/docs` · Health: `http://localhost:8001/api/v1/health`. Set `ATTHA_API_PORT=8000` before `npm run dev` if port 8000 is free and you prefer the original spec port.

The Python runner uses the workspace `.venv` and starts Uvicorn. Set `COOKIE_SECURE=true` behind HTTPS in production.

## Implemented

- MongoDB async connection using PyMongo `AsyncMongoClient`; startup creates unique email/session indexes, a session TTL index, and a user requirement index.
- Modular auth, users, and companies endpoints under `/api/v1`; FastAPI publishes OpenAPI 3.1 and Swagger UI.
- Registration and login fields, duplicate email/mobile checks, pending-verification account status, bcrypt password hashing, and no plaintext/hash password in API responses.
- JWT access cookies, hashed opaque refresh sessions, logout, current-user profiles, suspended-account rejection, and login rate limiting.
- Company records in a separate MongoDB collection, authorized user membership, restricted updates, verified-only public discovery, multi-filter search, pagination, and confidential-field filtering.
- Login and registration screen, session restoration, logout, and buyer-only requirement creation/listing.
- Standard success/error envelope and request IDs.

Database-backed routes return 503 when MongoDB is unavailable. Password reset endpoints return 503 until an email delivery provider is configured; no fake reset success is returned. MFA, email/mobile verification, broader admin/project permissions, approval workflows (none existed in the inspected backend), and other API catalogue domains remain future work. Configure a production secrets manager, HTTPS, CSRF protections for cross-site deployments, distributed rate-limit storage, and security monitoring before production use.

## Live smoke checks

With the API and MongoDB running, execute `.venv\Scripts\python.exe -m backend.tests.live_smoke` from the project root on Windows. It creates unique QA accounts and a company, checks registration/login/access/search/permissions/pagination/refresh/logout, then removes those QA records. Do not run this against production data.
