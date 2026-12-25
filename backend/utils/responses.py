from datetime import UTC, datetime
from typing import Any

from fastapi import Request


def success(request: Request, data: Any, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    response_meta: dict[str, Any] = {
        "requestId": getattr(request.state, "request_id", None),
        "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }
    if meta:
        response_meta.update(meta)
    return {"success": True, "data": data, "meta": response_meta}


def public_company(company: dict[str, Any]) -> dict[str, Any]:
    """Fields safe for unauthenticated company discovery."""
    return {
        "company_id": company["company_id"],
        "company_name": company["company_name"],
        "company_type": company.get("company_type"),
        "industry": company.get("industry"),
        "sector": company.get("sector"),
        "state": company.get("state"),
        "district": company.get("district"),
        "city": company.get("city"),
        "verification_status": company.get("verification_status", "pending_verification"),
        "manufacturing_processes": company.get("manufacturing_processes", []),
        "machinery_capabilities": company.get("machinery_capabilities", []),
        "production_capacity": company.get("production_capacity"),
        "registered_at": company.get("registered_at").isoformat().replace("+00:00", "Z") if company.get("registered_at") else None,
    }


def private_company(company: dict[str, Any]) -> dict[str, Any]:
    """Company fields returned only to authorized members."""
    result = dict(company)
    if "_id" in result:
        result["id"] = str(result.pop("_id"))
    result.pop("authorized_user_ids", None)
    result.pop("owner_user_id", None)
    for field in ("registered_at", "updated_at", "submitted_at", "verified_at"):
        val = result.get(field)
        if isinstance(val, datetime):
            result[field] = val.isoformat().replace("+00:00", "Z")
    return result
