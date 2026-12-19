"""
Module 20 Worker Job: Scheduled Nightly Aggregation & Maintenance.
"""

import asyncio
import logging
from typing import Any

from sqlalchemy import select

from app.database.postgres import AsyncSessionLocal
from app.models.planner import PreparationPlan
from app.services.planner.service import PreparationPlanService
from app.workers.aggregation_jobs import run_aggregation_job_async
from app.workers.ingestion_jobs import run_ingestion_pipeline_async

logger = logging.getLogger("uvicorn")


async def run_weekly_plan_regeneration_async() -> dict[str, Any]:
    """
    Checks active preparation plans older than `weekly_regeneration_days`
    and creates updated immutable plan versions for those candidates.
    """
    regenerated = 0
    checked = 0
    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(
                select(PreparationPlan.user_id, PreparationPlan.company_id).where(
                    PreparationPlan.is_current.is_(True)
                )
            )
        ).all()
        for uid, cid in rows:
            checked += 1
            res = await PreparationPlanService.maybe_regenerate_after_event(
                db=db,
                user_id=uid,
                company_id=cid,
                trigger_reason="weekly_schedule",
            )
            if res is not None:
                regenerated += 1
    return {"checked": checked, "regenerated": regenerated}


async def run_nightly_pipeline_cycle() -> dict[str, Any]:
    """
    Nightly pipeline cycle:
    1. Ingests any pending raw documents.
    2. Runs Bayesian shrinkage aggregation across all companies.
    3. Runs weekly preparation plan regeneration check.
    """
    logger.info("[Scheduler] Starting nightly data pipeline cycle")
    ingest_res = await run_ingestion_pipeline_async(limit=100)
    agg_res = await run_aggregation_job_async(company_id=None)
    plan_res = await run_weekly_plan_regeneration_async()
    logger.info("[Scheduler] Nightly pipeline cycle finished successfully")
    return {
        "ingestion": ingest_res,
        "aggregation": agg_res,
        "weekly_plans": plan_res,
    }


def run_nightly_job() -> dict[str, Any]:
    return asyncio.run(run_nightly_pipeline_cycle())
