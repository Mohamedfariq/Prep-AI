"""
Module 20: Data Pipeline API Router.
Exposes endpoints for running pipeline stages, inspecting telemetry,
triggering Bayesian shrinkage aggregation, and testing NLP classification.
"""

from typing import Any
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.postgres import get_db
from app.services.collection.aggregator import CompanyIntelligenceAggregator
from app.services.collection.classifier import TopicDifficultyClassifier
from app.services.collection.company_mapper import CompanyMapper
from app.services.collection.pipeline_orchestrator import DataPipelineOrchestrator

router = APIRouter(prefix="/api/pipeline", tags=["pipeline"])


class ClassifyRequest(BaseModel):
    text: str


class NormalizeCompanyRequest(BaseModel):
    raw_name: str


class AggregateRequest(BaseModel):
    company_id: str | None = None


@router.get("/telemetry")
async def get_pipeline_telemetry(session: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Retrieve live queue telemetry, stage progression, and datastore metrics."""
    return await DataPipelineOrchestrator.get_pipeline_telemetry(session)


@router.post("/run")
async def trigger_pipeline_run(
    limit: int = Query(50, ge=1, le=200),
    source_id: str | None = None,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Trigger the 8-stage data pipeline over un-processed raw documents."""
    return await DataPipelineOrchestrator.run_pipeline(session, limit=limit, source_id=source_id)


@router.post("/aggregate")
async def trigger_aggregation(
    payload: AggregateRequest | None = None,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Trigger Bayesian shrinkage intelligence aggregation for one or all companies."""
    company_id = payload.company_id if payload else None
    if company_id:
        res = await CompanyIntelligenceAggregator.aggregate_company(session, company_id)
        await session.commit()
        return res
    else:
        return await CompanyIntelligenceAggregator.aggregate_all(session)


@router.post("/classify")
async def test_classification(payload: ClassifyRequest) -> dict[str, Any]:
    """Classify arbitrary interview question or round description into taxonomy and difficulty."""
    return await TopicDifficultyClassifier.classify(payload.text)


@router.post("/normalize-company")
async def test_normalize_company(payload: NormalizeCompanyRequest) -> dict[str, Any]:
    """Normalize noisy company string to canonical company_id using alias table and rapidfuzz."""
    return CompanyMapper.normalize_company(payload.raw_name)
