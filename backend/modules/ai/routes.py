"""AI & Amazon Bedrock APIs (/api/v1/ai).

Bedrock LLM calls honestly return 503 until AWS Bedrock credentials are configured.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from backend.core.helpers import new_id, serialize_doc, utc_now
from backend.database import get_db
from backend.middleware.auth import get_current_user
from backend.utils.responses import success

router = APIRouter()


class AiPromptPayload(BaseModel):
    reference_id: str | None = None
    prompt: str = Field(default="", max_length=4000)


@router.get("/models")
async def list_models(request: Request, user=Depends(get_current_user)):
    return success(request, [
        {"id": "deterministic_weighted_v1", "provider": "internal", "status": "available", "purpose": "Vendor capability matchmaking"},
        {"id": "amazon.bedrock", "provider": "aws_bedrock", "status": "not_configured", "purpose": "Drawing extraction, BOM analysis, cost estimation, assistant"},
    ])


@router.get("/jobs/{job_id}")
async def get_ai_job(job_id: str, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
    doc = await db.ai_jobs.find_one({"job_id": job_id})
    if doc is None:
        raise HTTPException(status_code=404, detail="AI job not found")
    return success(request, {"job": serialize_doc(doc)})


def _make_bedrock_route(name: str):
    async def endpoint(payload: AiPromptPayload, request: Request, db=Depends(get_db), user=Depends(get_current_user)):
        job_id = new_id("AIJ")
        await db.ai_jobs.insert_one({
            "job_id": job_id,
            "task": name,
            "reference_id": payload.reference_id,
            "requested_by": user["user_id"],
            "status": "provider_required",
            "created_at": utc_now(),
        })
        raise HTTPException(status_code=503, detail=f"Amazon Bedrock provider is not configured for '{name}' (recorded job {job_id})")
    endpoint.__name__ = f"ai_{name.replace('-', '_').replace('/', '_')}"
    return endpoint


for _path, _task in [
    ("/matchmaking", "matchmaking"),
    ("/requirements/analyse", "requirements_analyse"),
    ("/drawings/extract", "drawings_extract"),
    ("/bom/analyse", "bom_analyse"),
    ("/cost-estimation", "cost_estimation"),
    ("/process/recommend", "process_recommend"),
    ("/vendor/risk-assessment", "vendor_risk_assessment"),
    ("/quality/predict", "quality_predict"),
    ("/documents/summarise", "documents_summarise"),
    ("/assistant/query", "assistant_query"),
]:
    router.add_api_route(_path, _make_bedrock_route(_task), methods=["POST"])
