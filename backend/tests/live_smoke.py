"""Live API smoke checks for a running local FastAPI + MongoDB development stack.

Run with: .venv/Scripts/python.exe backend/tests/live_smoke.py
The script creates uniquely prefixed QA records and removes them in a finally block.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.cookiejar import CookieJar
from typing import Any

from pymongo import AsyncMongoClient

from backend.config import settings

BASE_URL = os.environ.get("ATTHA_API_BASE_URL", "http://127.0.0.1:8001")
PREFIX = f"Attha QA {uuid.uuid4().hex[:8]}"
SUFFIX = uuid.uuid4().hex[:8]
EMAILS = [f"attha.qa.{SUFFIX}.{i}@example.com" for i in range(1, 4)]
MOBILE_BASE = int(time.time() * 1000) % 8_999_999_990 + 1_000_000_000
MOBILES = [str(MOBILE_BASE + i) for i in range(3)]
PASSWORD = "Attha-QA-Test@123"
passed: list[str] = []
created_company_id: str | None = None


def request(path: str, method: str = "GET", payload: dict[str, Any] | None = None, opener=None):
    client = opener or urllib.request.build_opener()
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        f"{BASE_URL}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data is not None else {},
    )
    try:
        with client.open(req, timeout=10) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def check(name: str, actual: int, expected: int):
    if actual != expected:
        raise AssertionError(f"{name}: expected HTTP {expected}, received {actual}")
    passed.append(name)


def register_payload(email: str, mobile: str, account_type: str = "buyer"):
    payload = {
        "full_name": f"{PREFIX} User",
        "email": email,
        "mobile": mobile,
        "password": PASSWORD,
        "confirm_password": PASSWORD,
        "accepted_terms": True,
        "account_type": account_type,
    }
    if account_type == "manufacturer":
        payload.update({"company_name": f"{PREFIX} Manufacturing", "state": "Andhra Pradesh", "district": "Prakasam", "address": "QA Industrial Area"})
    return payload


def main():
    global created_company_id
    buyer = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    manufacturer = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    guest = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    buyer_payload = register_payload(EMAILS[0], MOBILES[0])

    code, body = request("/api/v1/auth/register", "POST", buyer_payload)
    check("registration returns pending user without password hash", code, 201)
    assert body["data"]["user"]["account_status"] == "pending_verification"
    assert "password" not in body["data"]["user"] and "password_hash" not in body["data"]["user"]

    code, _ = request("/api/v1/auth/register", "POST", buyer_payload)
    check("duplicate email rejected", code, 409)
    code, _ = request("/api/v1/auth/register", "POST", register_payload(EMAILS[1], MOBILES[0]))
    check("duplicate mobile rejected", code, 409)
    code, _ = request("/api/v1/auth/login", "POST", {"email": EMAILS[0], "password": "wrong-password"})
    check("invalid password rejected", code, 401)

    code, _ = request("/api/v1/requirements")
    check("protected requirements reject guest", code, 401)
    code, body = request("/api/v1/auth/login", "POST", {"email": EMAILS[0], "password": PASSWORD}, buyer)
    check("valid login issues authenticated session", code, 200)
    code, body = request("/api/v1/auth/me", opener=buyer)
    check("JWT current-user profile", code, 200)

    code, body = request("/api/v1/auth/register", "POST", register_payload(EMAILS[1], MOBILES[1], "manufacturer"))
    check("manufacturer registration creates pending company association", code, 201)
    created_company_id = body["data"]["user"]["company_id"]
    second_manufacturer = register_payload(EMAILS[2], MOBILES[2], "manufacturer")
    second_manufacturer.pop("company_name")
    second_manufacturer.pop("state")
    second_manufacturer.pop("district")
    second_manufacturer.pop("address")
    code, body = request("/api/v1/auth/register", "POST", second_manufacturer)
    if code != 201:
        print("SECOND_MANUFACTURER_RESPONSE", code, body)
    check("second manufacturer user registration", code, 201)
    code, _ = request("/api/v1/auth/login", "POST", {"email": EMAILS[1], "password": PASSWORD}, manufacturer)
    check("manufacturer login", code, 200)

    company = {
        "company_name": f"{PREFIX} Precision Manufacturing",
        "registered_name": f"{PREFIX} Precision Manufacturing Pvt Ltd",
        "company_type": "Manufacturing",
        "industry": "Automobile",
        "sector": "Engineering",
        "gst_number": None,
        "cin_number": None,
        "email": EMAILS[1],
        "mobile": MOBILES[1],
        "website": "https://example.com",
        "state": "Andhra Pradesh",
        "district": "Prakasam",
        "city": "Kandukur",
        "address": "QA Industrial Area",
        "pincode": "523105",
        "description": "Temporary QA company for manufacturing platform integration checks.",
        "establishment_year": 2020,
        "manufacturing_processes": ["CNC Machining"],
        "machinery_capabilities": ["5-axis CNC"],
        "production_capacity": 2500,
    }
    code, body = request("/api/v1/companies", "POST", company, manufacturer)
    check("company registration and authenticated association", code, 201)
    created_company_id = body["data"]["company"]["company_id"]
    code, _ = request("/api/v1/companies/my-company", opener=manufacturer)
    check("company member can retrieve private company record", code, 200)
    code, _ = request(f"/api/v1/companies/{created_company_id}", "PATCH", {"description": "Updated by authorized QA member"}, buyer)
    check("unauthorized company update rejected", code, 403)
    code, _ = request(f"/api/v1/companies/{created_company_id}", "PATCH", {"description": "Updated by authorized QA member"}, manufacturer)
    check("authorized company update accepted", code, 200)
    code, _ = request(f"/api/v1/companies/{created_company_id}/members", "POST", {"email": EMAILS[2]}, manufacturer)
    check("authorized user can add another company member", code, 201)

    name_query = urllib.parse.urlencode({"name": PREFIX})
    code, body = request(f"/api/v1/companies/search?{name_query}")
    check("public company search hides pending verification", code, 200)
    assert body["meta"]["total"] == 0
    pending_query = urllib.parse.urlencode({"name": PREFIX, "industry": "Automobile", "state": "Andhra Pradesh", "district": "Prakasam", "manufacturing_process": "cnc", "machinery_capability": "5-axis", "min_capacity": 2000, "verification_status": "pending_verification", "page": 1, "limit": 1})
    code, body = request(f"/api/v1/companies/search?{pending_query}", opener=manufacturer)
    check("multi-filter company search, status access and pagination", code, 200)
    assert body["meta"]["total"] == 1 and body["meta"]["limit"] == 1
    assert body["data"][0]["company_id"] == created_company_id
    assert "email" not in body["data"][0] and "address" not in body["data"][0] and "gst_number" not in body["data"][0]
    code, _ = request("/api/v1/companies/search?verification_status=pending_verification")
    check("unverified status search requires authentication", code, 403)
    code, _ = request("/api/v1/auth/refresh", "POST", opener=manufacturer)
    check("refresh token rotation", code, 200)
    code, _ = request("/api/v1/auth/logout", "POST", opener=manufacturer)
    check("logout", code, 200)

    print(f"PASS {len(passed)} live API smoke checks")
    for item in passed:
        print(f"- {item}")


async def cleanup():
    if not settings.mongodb_uri:
        return
    client = AsyncMongoClient(settings.mongodb_uri, serverSelectionTimeoutMS=5000, tz_aware=True)
    try:
        await client.admin.command("ping")
        db = client[settings.mongodb_database]
        users = await db.users.find({"email": {"$in": EMAILS}}, {"_id": 1}).to_list(length=10)
        user_ids = [user["_id"] for user in users]
        await db.sessions.delete_many({"userId": {"$in": user_ids}})
        await db.users.delete_many({"email": {"$in": EMAILS}})
        if created_company_id:
            await db.companies.delete_one({"company_id": created_company_id})
        await db.companies.delete_many({"company_name": {"$regex": f"^{re_escape(PREFIX)}"}})
    finally:
        await client.close()


def re_escape(value: str) -> str:
    import re

    return re.escape(value)


if __name__ == "__main__":
    import asyncio

    try:
        main()
    finally:
        asyncio.run(cleanup())
