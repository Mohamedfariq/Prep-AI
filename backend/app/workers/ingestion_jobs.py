"""
Module 20 Worker Job: Ingestion & Extraction Pipeline.
Processes raw documents through cleaning, extraction, classification, embedding, and storage.
Can be executed as an RQ worker job or called directly in an async task.
"""

import asyncio
import logging
from typing import Any

from app.database.postgres import AsyncSessionLocal
from app.services.collection.pipeline_orchestrator import DataPipelineOrchestrator

logger = logging.getLogger("uvicorn")


async def run_ingestion_pipeline_async(limit: int = 50, source_id: str | None = None) -> dict[str, Any]:
    logger.info(f"[Worker] Starting ingestion pipeline job (limit={limit}, source={source_id})")
    async with AsyncSessionLocal() as session:
        result = await DataPipelineOrchestrator.run_pipeline(session, limit=limit, source_id=source_id)
        logger.info(f"[Worker] Ingestion completed: {result.get('approved', 0)} approved, {result.get('failed', 0)} failed")
        return result


def run_ingestion_job(limit: int = 50, source_id: str | None = None) -> dict[str, Any]:
    """Synchronous entry point for RQ worker queues."""
    return asyncio.run(run_ingestion_pipeline_async(limit=limit, source_id=source_id))
