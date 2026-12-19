"""
Phase 1: PostgreSQL-Backed Legacy Assessments Router.
Replaces MongoDB `assessments` & `questions` queries with PostgreSQL while
preserving endpoint URLs, request schemas, and response payloads.
"""

from datetime import datetime, timezone
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import cast, select, String
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.postgres import get_db
from app.models.question import Question
from app.models.skill_intelligence import LegacyAssessment
from app.models.user import User
from app.routers.dependencies import get_current_user
from app.schemas.assessments import AssessmentStartRequest, AssessmentSubmitRequest
from app.services.skill_model.elo import EloCalibrationService, recommend_target_difficulty

router = APIRouter(prefix="/api/assessments", tags=["assessments"])


def _question_to_dict(q: Question) -> dict[str, Any]:
    return {
        "id": q.id,
        "_id": q.id,
        "question_id": q.question_id,
        "question_key": q.question_key,
        "title": q.title,
        "leetcode_url": q.leetcode_url,
        "difficulty": q.difficulty,
        "topics": q.topics or [],
        "frequency_percent": q.frequency_percent,
        "acceptance_rate_percent": q.acceptance_rate_percent,
        "companies": q.companies or [],
    }


def _assessment_to_dict(a: LegacyAssessment) -> dict[str, Any]:
    return {
        "id": a.id,
        "_id": a.id,
        "user_id": a.user_id,
        "company_id": a.company_id,
        "duration_minutes": a.duration_minutes,
        "question_ids": a.question_ids or [],
        "status": a.status,
        "score": a.score,
        "accuracy": a.accuracy,
        "answers": a.answers or [],
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "submitted_at": a.submitted_at.isoformat() if a.submitted_at else None,
    }


@router.post("/start")
async def start_assessment(
    payload: AssessmentStartRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    cr = await EloCalibrationService.get_or_init_candidate_rating(db, user.id)
    target_diff = recommend_target_difficulty(float(cr.rating))

    stmt = select(Question)
    if payload.company_id:
        stmt = stmt.where(cast(Question.companies, String).ilike(f"%{payload.company_id.lower()}%"))

    pool = (
        await db.execute(
            stmt.order_by(Question.frequency_percent.desc()).limit(max(20, payload.question_count * 3))
        )
    ).scalars().all()
    if not pool and payload.company_id:
        pool = (
            await db.execute(
                select(Question).order_by(Question.frequency_percent.desc()).limit(max(20, payload.question_count * 3))
            )
        ).scalars().all()

    # Prioritize Elo difficulty fit while respecting frequency ordering
    pool_sorted = sorted(
        pool,
        key=lambda q: (1 if (q.difficulty or "").lower() == target_diff.lower() else 0, float(q.frequency_percent or 0.0)),
        reverse=True,
    )
    selected = pool_sorted[: payload.question_count]

    assessment = LegacyAssessment(
        user_id=user.id,
        company_id=payload.company_id,
        duration_minutes=payload.duration_minutes,
        question_ids=[q.question_id for q in selected],
        status="in_progress",
        created_at=datetime.now(timezone.utc),
    )
    db.add(assessment)
    await db.commit()
    await db.refresh(assessment)
    return {
        "assessment": _assessment_to_dict(assessment),
        "questions": [_question_to_dict(q) for q in selected],
    }


@router.get("/{assessment_id}")
async def get_assessment(
    assessment_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    assessment = (
        await db.execute(
            select(LegacyAssessment).where(
                LegacyAssessment.id == assessment_id,
                LegacyAssessment.user_id == user.id,
            )
        )
    ).scalars().first()
    if not assessment:
        raise HTTPException(status_code=404, detail="Assessment not found")

    q_ids = assessment.question_ids or []
    questions = []
    if q_ids:
        questions = (
            await db.execute(select(Question).where(Question.question_id.in_(q_ids)))
        ).scalars().all()
    return {
        "assessment": _assessment_to_dict(assessment),
        "questions": [_question_to_dict(q) for q in questions],
    }


@router.post("/{assessment_id}/submit")
async def submit_assessment(
    assessment_id: str,
    payload: AssessmentSubmitRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    assessment = (
        await db.execute(
            select(LegacyAssessment).where(
                LegacyAssessment.id == assessment_id,
                LegacyAssessment.user_id == user.id,
            )
        )
    ).scalars().first()
    if not assessment:
        raise HTTPException(status_code=404, detail="Assessment not found")

    score = sum(1 for answer in payload.answers if answer.get("correct"))
    total = len(payload.answers)
    accuracy = round(score / total * 100, 2) if total else 0.0
    now = datetime.now(timezone.utc)

    assessment.status = "submitted"
    assessment.score = score
    assessment.accuracy = accuracy
    assessment.submitted_at = now
    assessment.answers = payload.answers

    for idx, ans in enumerate(payload.answers):
        q_id = str(ans.get("question_id") or f"{assessment_id}:q{idx}")
        is_corr = bool(ans.get("correct"))
        await EloCalibrationService.record_attempt_elo(
            db=db,
            user_id=user.id,
            question_id=q_id,
            attempt_id=f"{assessment_id}:{q_id}",
            observed_score=1.0 if is_corr else 0.0,
            difficulty=str(ans.get("difficulty") or "Medium"),
        )

    await db.commit()
    return {
        "status": "submitted",
        "score": score,
        "accuracy": accuracy,
        "submitted_at": now.isoformat(),
        "answers": payload.answers,
    }
