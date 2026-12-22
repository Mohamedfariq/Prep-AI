"""
Phase 1: PostgreSQL-Backed Candidate Attempts Router.
Replaces legacy MongoDB `candidate_attempts` & `skill_mastery` mutations with
PostgreSQL transactions integrating BKT, Elo Calibration, and Error Tag logging.
"""

from datetime import datetime, timezone
from typing import Any
import uuid
from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, case, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bkt.service import DEFAULT_BKT, update_mastery
from app.database.postgres import get_db
from app.models.candidate import CandidateProfile, SkillProfile
from app.models.skill_intelligence import CandidateAttempt
from app.models.user import User
from app.routers.dependencies import get_current_user
from app.schemas.attempts import AttemptCreate
from app.services.interview_engine.service import InterviewEngine
from app.services.skill_model.analytics import SkillAnalyticsService
from app.services.skill_model.elo import EloCalibrationService
from app.services.taxonomy_service import sync_user_taxonomy_skills
from app.services.hybrid.event_logger import record_attempt_event, sync_skill_bkt_fields

router = APIRouter(prefix="/api/attempts", tags=["attempts"])


def _attempt_to_dict(a: CandidateAttempt) -> dict[str, Any]:
    return {
        "id": a.id,
        "_id": a.id,
        "user_id": a.user_id,
        "question_id": a.question_id,
        "company": a.company,
        "topic": a.topic,
        "topic_id": a.topic_id,
        "difficulty": a.difficulty,
        "correct": a.correct,
        "time_taken": a.time_taken,
        "attempts": a.attempts,
        "error_tags": a.error_tags_list or [],
        "source_type": a.source_type,
        "timestamp": a.timestamp.isoformat() if a.timestamp else None,
    }


@router.post("")
async def create_attempt(
    payload: AttemptCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    mapped = InterviewEngine._map_topic_to_taxonomy(payload.topic)
    canonical_tid = mapped[0][0] if mapped else payload.topic.lower().replace(" ", "-")
    canonical_tname = mapped[0][1] if mapped else payload.topic
    canonical_cat = mapped[0][2] if mapped else "DSA"

    attempt_id = payload.attempt_id or str(uuid.uuid4())
    attempt = CandidateAttempt(
        id=attempt_id,
        user_id=user.id,
        question_id=payload.question_id,
        company=payload.company,
        topic=payload.topic,
        topic_id=canonical_tid,
        difficulty=payload.difficulty,
        correct=payload.correct,
        time_taken=payload.time_taken,
        attempts=payload.attempts,
        error_tags_list=payload.error_tags or [],
        source_type="practice",
        timestamp=now,
    )
    db.add(attempt)
    await db.flush()

    # 1. Update raw BKT mastery in Postgres SkillProfile
    await sync_user_taxonomy_skills(db, user.id)
    skill = (
        await db.execute(
            select(SkillProfile).where(
                SkillProfile.user_id == user.id,
                (SkillProfile.topic_id == canonical_tid) | (SkillProfile.topic_name.ilike(payload.topic)),
            )
        )
    ).scalars().first()
    prior = float(skill.mastery_probability or 0.35) if skill else 0.35
    updated_p = update_mastery(prior, payload.correct, DEFAULT_BKT)
    if skill:
        sync_skill_bkt_fields(skill, updated_p)
        skill.attempts = int(skill.attempts or 0) + 1
        skill.updated_at = now
    else:
        skill = SkillProfile(
            user_id=user.id,
            topic_id=canonical_tid,
            topic_name=canonical_tname,
            category=canonical_cat,
            mastery_probability=updated_p,
            bkt_mastery=updated_p,
            proficiency=updated_p,
            attempts=1,
            updated_at=now,
        )
        db.add(skill)

    # 2. Update Elo difficulty calibration (with duplicate-attempt protection)
    elo_update = await EloCalibrationService.record_attempt_elo(
        db=db,
        user_id=user.id,
        question_id=payload.question_id,
        attempt_id=attempt_id,
        observed_score=1.0 if payload.correct else 0.0,
        difficulty=payload.difficulty,
        topic_id=canonical_tid,
    )

    # 3. Log Error Tags for SQL repeated-mistake detection
    if payload.error_tags:
        await SkillAnalyticsService.log_error_tags(
            db=db,
            user_id=user.id,
            attempt_id=attempt_id,
            question_id=payload.question_id,
            topic_id=canonical_tid,
            tags=payload.error_tags,
        )

    await record_attempt_event(
        db,
        user_id=user.id,
        item_id=str(payload.question_id),
        item_type="practice",
        source="practice",
        ts=now,
        verdict="Accepted" if payload.correct else "Wrong Answer",
        score=1.0 if payload.correct else 0.0,
        partial=1.0 if payload.correct else 0.0,
        time_s=float(payload.time_taken) if payload.time_taken else None,
        n_submissions=int(payload.attempts or 1),
        error_tags=list(payload.error_tags or ([] if payload.correct else ["wrong_answer"])),
        topic_id=canonical_tid,
        difficulty=payload.difficulty,
        company_id=payload.company,
        source_event_key=f"att:{attempt_id}",
    )

    # 4. Aggregate CandidateProfile stats cleanly in SQL
    agg_row = (
        await db.execute(
            select(
                func.count(CandidateAttempt.id).label("total"),
                func.sum(case((CandidateAttempt.correct.is_(True), 1), else_=0)).label("solved"),
                func.avg(CandidateAttempt.time_taken).label("avg_time"),
            ).where(CandidateAttempt.user_id == user.id)
        )
    ).first()
    total_cnt = int(agg_row.total or 0)
    solved_cnt = int(agg_row.solved or 0)
    avg_time = round(float(agg_row.avg_time or 0.0), 2)

    prof = (
        await db.execute(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
    ).scalars().first()
    if not prof:
        prof = CandidateProfile(user_id=user.id)
        db.add(prof)
    prof.questions_attempted = total_cnt
    prof.questions_solved = solved_cnt
    prof.accuracy = round((solved_cnt / total_cnt) * 100.0, 2) if total_cnt > 0 else 0.0
    prof.average_time = avg_time
    prof.updated_at = now

    await db.commit()
    return {
        "attempt": _attempt_to_dict(attempt),
        "updated_skill": {
            "topic_id": skill.topic_id,
            "topic": skill.topic_name,
            "prior_mastery": round(prior, 4),
            "mastery_probability": skill.mastery_probability,
            "attempts": skill.attempts,
        },
        "elo_update": elo_update,
    }


@router.get("")
async def get_attempts(
    topic_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    filters = [CandidateAttempt.user_id == user.id]
    if topic_id:
        filters.append(CandidateAttempt.topic_id == topic_id)
    rows = (
        await db.execute(
            select(CandidateAttempt)
            .where(and_(*filters))
            .order_by(desc(CandidateAttempt.timestamp))
            .offset(offset)
            .limit(limit)
        )
    ).scalars().all()
    return [_attempt_to_dict(r) for r in rows]


@router.get("/history")
async def history(
    topic_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    items = await get_attempts(topic_id=topic_id, limit=limit, offset=offset, user=user, db=db)
    return {"items": items}
