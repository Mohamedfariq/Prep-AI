from typing import Any
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.postgres import get_db
from app.services.collection.experience_service import ExperienceSubmissionRequest, ExperienceSubmissionService
from app.services.collection.service import CollectionService

router = APIRouter(prefix="/api/collection", tags=["Module 19 - Data Collection & Provenance"])


class SourceCreateRequest(BaseModel):
    id: str = Field(..., description="Unique alphanumeric identifier (e.g. 'college_placement_drive_2025')")
    name: str = Field(..., description="Human readable name of the source")
    base_url: str | None = Field(None, description="Base URL or entrypoint")
    access_method: str = Field("csv_import", description="'csv_import', 'github_api', 'web_scrape'")
    licence_or_terms: str = Field("Permitted / Educational Fair Use", description="Licensing and terms note")
    reliability_score: float = Field(0.85, ge=0.0, le=1.0, description="Prior reliability s_src (0.0 to 1.0)")
    rate_limit_per_minute: int = Field(15, ge=1, le=120)
    enabled: bool = True


class ToggleSourceRequest(BaseModel):
    enabled: bool


@router.get("/sources")
async def list_sources(db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    """List all registered data collection sources with status and metrics."""
    await CollectionService.seed_default_sources(db)
    sources = await CollectionService.list_sources(db)
    return [
        {
            "id": s.id,
            "name": s.name,
            "base_url": s.base_url,
            "access_method": s.access_method,
            "licence_or_terms": s.licence_or_terms,
            "robots_status": s.robots_status,
            "reliability_score": s.reliability_score,
            "rate_limit_per_minute": s.rate_limit_per_minute,
            "enabled": s.enabled,
            "last_scraped_at": s.last_scraped_at.isoformat() if s.last_scraped_at else None,
            "total_documents_collected": s.total_documents_collected,
            "created_at": s.created_at.isoformat() if s.created_at else None,
        }
        for s in sources
    ]


@router.patch("/sources/{source_id}/toggle")
async def toggle_source(
    source_id: str,
    payload: ToggleSourceRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Enable or disable a collection source after terms review."""
    updated = await CollectionService.toggle_source(db, source_id, payload.enabled)
    if not updated:
        raise HTTPException(status_code=404, detail=f"Source '{source_id}' not found.")
    return {"message": f"Source '{source_id}' enabled status set to {payload.enabled}", "enabled": updated.enabled}


@router.post("/collect/{source_id}")
async def trigger_collection(
    source_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Run data collection for a permitted source.
    Performs change detection via SHA-256 hash, PII scrubbing, extraction, and provenance linkage.
    """
    try:
        result = await CollectionService.run_collection(db, source_id)
        return {"status": "success", "result": result}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Collection failed: {str(e)}")


@router.post("/collect-all")
async def trigger_all_collections(
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Trigger collection across all enabled permitted sources (GitHub archives, web curricula).
    """
    try:
        results = await CollectionService.collect_all_enabled_sources(db)
        return {"status": "success", "results": results}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Collect-all failed: {str(e)}")


@router.post("/upload-csv")
async def upload_placement_csv(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Upload senior/alumni placement feedback CSV into the collection pipeline.
    High-value source (reliability s_src = 1.0) with automated PII scrubbing.
    """
    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only .csv files are supported.")

    content_bytes = await file.read()
    csv_text = content_bytes.decode("utf-8", errors="replace")

    result = await CollectionService.import_csv_feedback(db, csv_text, filename=file.filename)
    return {"status": "success", "filename": file.filename, "result": result}


@router.get("/raw-documents")
async def get_raw_documents(
    source_id: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """Inspect immutable raw documents and content hashes stored in PostgreSQL."""
    docs = await CollectionService.get_raw_documents(db, limit, offset, source_id)
    return [
        {
            "id": d.id,
            "source_id": d.source_id,
            "url": d.url,
            "content_hash": d.content_hash,
            "fetched_at": d.fetched_at.isoformat() if d.fetched_at else None,
            "http_status": d.http_status,
            "raw_text_preview": d.raw_text[:300] + ("..." if len(d.raw_text) > 300 else ""),
            "licence_note": d.licence_note,
            "status": d.status,
        }
        for d in docs
    ]


@router.get("/experiences")
async def get_interview_experiences(
    company_id: str | None = None,
    search: str | None = None,
    status: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """List extracted company interview experiences with round breakdown and provenance."""
    exps = await CollectionService.get_experiences(db, limit, offset, company_id, search, status)
    return [
        {
            "id": e.id,
            "company_id": e.company_id,
            "company_name": e.company_name,
            "role": e.role,
            "batch_or_year": e.batch_or_year,
            "rounds": e.rounds,
            "experience_summary": e.experience_summary,
            "difficulty_rating": e.difficulty_rating,
            "offer_status": e.offer_status,
            "source_id": e.source_id,
            "raw_document_id": e.raw_document_id,
            "user_id": getattr(e, "user_id", None),
            "user_trust_score": getattr(e, "user_trust_score", 0.75),
            "matched_question_ids": getattr(e, "matched_question_ids", []),
            "status": e.status,
            "created_at": e.created_at.isoformat() if e.created_at else None,
        }
        for e in exps
    ]


@router.post("/submit-experience")
async def submit_candidate_experience(
    payload: ExperienceSubmissionRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Module 3: Direct candidate interview experience submission endpoint.
    Performs PII scrubbing, SHA-256 deduplication, question matching (>= 0.85 similarity),
    topic classification for unmatched questions, user trust rating, and incremental recompute.
    """
    try:
        result = await ExperienceSubmissionService.submit_candidate_experience(
            db=db,
            payload=payload,
            user_id=None,  # User authentication optional, can be enriched via bearer token
        )
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Submission failed: {str(e)}")


@router.post("/experiences/{experience_id}/approve")
async def approve_interview_experience(
    experience_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Module 3: Approves a pending candidate interview experience and
    triggers an incremental hiring intelligence recompute for that company only.
    """
    try:
        return await ExperienceSubmissionService.approve_experience(db, experience_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Approval failed: {str(e)}")


@router.get("/stats")
async def get_collection_statistics(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Retrieve collection pipeline health, active sources, and provenance statistics."""
    await CollectionService.seed_default_sources(db)
    return await CollectionService.get_stats(db)
