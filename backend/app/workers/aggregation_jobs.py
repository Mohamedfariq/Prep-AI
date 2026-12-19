"""
Module 20 Worker Job: Bayesian Company Intelligence Aggregation.
Fuses approved experiences and questions into company profiles with Bayesian shrinkage.
Can be executed as an RQ worker job or called directly in an async task.
"""

import asyncio
import logging
from typing import Any

from app.database.postgres import AsyncSessionLocal
from app.services.collection.aggregator import CompanyIntelligenceAggregator

logger = logging.getLogger("uvicorn")


async def run_aggregation_job_async(company_id: str | None = None) -> dict[str, Any]:
    logger.info(f"[Worker] Starting Company Intelligence Aggregation Job (target={company_id or 'ALL'})")
    async with AsyncSessionLocal() as session:
        if company_id:
            res = await CompanyIntelligenceAggregator.aggregate_company(session, company_id)
            await session.commit()
            logger.info(f"[Worker] Incremental aggregation for {company_id} complete")
            return res
        else:
            res = await CompanyIntelligenceAggregator.aggregate_all(session)
            logger.info(f"[Worker] Full aggregation complete across {res.get('total_companies_aggregated', 0)} companies")
            return res


def run_aggregation_job(company_id: str | None = None) -> dict[str, Any]:
    """Synchronous entry point for RQ worker queues."""
    return asyncio.run(run_aggregation_job_async(company_id=company_id))
