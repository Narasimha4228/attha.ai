"""Module 04: Industry Classification Master Data (/api/v1/classifications)."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Query, Request

from backend.core.helpers import serialize_docs
from backend.database import get_db
from backend.utils.responses import success

router = APIRouter()
CATEGORIES = ("sectors", "industries", "processes", "materials", "products", "machinery", "skills", "certifications")


@router.get("/search")
async def search_classifications(
    request: Request,
    q: str = Query(min_length=1, max_length=100),
    category: str | None = Query(default=None),
    db=Depends(get_db),
):
    regex = {"$regex": re.escape(q.strip()), "$options": "i"}
    targets = [category] if category in CATEGORIES else list(CATEGORIES)
    results = []
    for cat in targets:
        rows = await db[f"cls_{cat}"].find({"active": True, "$or": [{"name": regex}, {"code": regex}]}, {"_id": 0}).limit(50).to_list(length=50)
        results.extend(serialize_docs(rows))
    return success(request, results, {"total": len(results)})


def _make_list_route(cat: str):
    async def endpoint(request: Request, db=Depends(get_db)):
        rows = await db[f"cls_{cat}"].find({"active": True}, {"_id": 0}).sort("name", 1).to_list(length=500)
        return success(request, serialize_docs(rows), {"total": len(rows), "category": cat})
    endpoint.__name__ = f"list_{cat}"
    return endpoint


for _cat in CATEGORIES:
    router.add_api_route(f"/{_cat}", _make_list_route(_cat), methods=["GET"])
