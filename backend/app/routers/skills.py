"""
Module 8 (Part E): Unified Skill Intelligence, Analytics & Elo Ratings API Router.
Endpoints:
- GET /api/skills/profile
- GET /api/skills/weak-topics
- GET /api/skills/repeated-mistakes
- GET /api/skills/time-benchmarks
- GET /api/skills/{topic_id}
- GET /api/ratings/profile
"""

from datetime import datetime
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.postgres import get_db
from app.models.skill_intelligence import CandidateRating, RatingHistory
from app.models.user import User
from app.routers.dependencies import get_current_user
from app.services.skill_model.analytics import SkillAnalyticsService
from app.services.skill_model.elo import DEFAULT_CANDIDATE_RATING, recommend_target_difficulty
from app.services.skill_model.profile_service import SkillIntelligenceService

router = APIRouter(prefix="/api/skills", tags=["Module 8 - Enhanced Skill Model"])
ratings_router = APIRouter(prefix="/api/ratings", tags=["Module 8 - Elo Difficulty Calibration"])


@router.get("/profile")
async def get_skills_profile(
    prereq_strategy: str = Query(default="soft_min_margin", pattern="^(strict_min|soft_min_margin|weighted_mean)$"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns full candidate skill profile with raw BKT, decayed effective mastery, prerequisite-adjusted mastery, and Elo rating."""
    return await SkillIntelligenceService.get_enhanced_skill_profile(
        db=db,
        user_id=user.id,
        prereq_strategy=prereq_strategy,
    )


@router.get("/weak-topics")
async def get_weak_topics(
    threshold: float = Query(default=0.55, ge=0.05, le=0.95),
    include_unattempted: bool = True,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns topics ranked weakest-first using prerequisite-adjusted effective mastery."""
    profile_data = await SkillIntelligenceService.get_enhanced_skill_profile(db=db, user_id=user.id)
    weak = [
        s
        for s in profile_data["skills"]
        if float(s["prerequisite_adjusted_mastery"]) < threshold
        and (include_unattempted or int(s["attempts"] or 0) > 0)
    ]
    weak.sort(key=lambda x: float(x["prerequisite_adjusted_mastery"]))
    return {
        "threshold": threshold,
        "count": len(weak),
        "weak_topics": weak,
    }


@router.get("/repeated-mistakes")
async def get_repeated_mistakes(
    topic_id: str | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    min_occurrences: int = Query(default=3, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns repeated error tags grouped by (candidate, topic, tag) with HAVING COUNT >= min_occurrences."""
    items = await SkillAnalyticsService.get_repeated_mistakes(
        db=db,
        user_id=user.id,
        topic_id=topic_id,
        start_date=start_date,
        end_date=end_date,
        min_occurrences=min_occurrences,
    )
    return {
        "min_occurrences": min_occurrences,
        "count": len(items),
        "repeated_mistakes": items,
    }


@router.get("/time-benchmarks")
async def get_time_benchmarks(
    topic_id: str | None = None,
    difficulty: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns SQL-aggregated solving time statistics, topic/difficulty breakdowns, and pace-vs-accuracy profile."""
    return await SkillAnalyticsService.get_time_benchmarks(
        db=db,
        user_id=user.id,
        topic_id=topic_id,
        difficulty=difficulty,
    )


@router.get("/{topic_id}")
async def get_single_topic_skill(
    topic_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns enhanced skill, prerequisite chain, and repeated mistake breakdown for a single topic."""
    profile_data = await SkillIntelligenceService.get_enhanced_skill_profile(db=db, user_id=user.id)
    match = next(
        (
            s
            for s in profile_data["skills"]
            if s["topic_id"].lower() == topic_id.lower() or s["topic"].lower() == topic_id.lower()
        ),
        None,
    )
    if not match:
        raise HTTPException(status_code=404, detail=f"Topic '{topic_id}' not found in skill profile")

    mistakes = await SkillAnalyticsService.get_repeated_mistakes(
        db=db,
        user_id=user.id,
        topic_id=match["topic_id"],
        min_occurrences=1,
    )
    return {
        "skill": match,
        "error_summary": mistakes,
    }


@ratings_router.get("/profile")
async def get_ratings_profile(
    limit: int = Query(default=25, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns candidate overall and per-topic Elo ratings alongside recent auditable RatingHistory transitions."""
    cr_rows = (
        await db.execute(select(CandidateRating).where(CandidateRating.user_id == user.id))
    ).scalars().all()

    overall_rating = DEFAULT_CANDIDATE_RATING
    overall_attempts = 0
    topic_ratings = []
    for r in cr_rows:
        if r.topic_id is None:
            overall_rating = float(r.rating)
            overall_attempts = int(r.attempts_rated or 0)
        else:
            topic_ratings.append({
                "topic_id": r.topic_id,
                "rating": round(float(r.rating), 1),
                "attempts_rated": int(r.attempts_rated or 0),
                "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            })

    hist_rows = (
        await db.execute(
            select(RatingHistory)
            .where(RatingHistory.user_id == user.id)
            .order_by(desc(RatingHistory.created_at))
            .limit(limit)
        )
    ).scalars().all()

    return {
        "overall_rating": round(overall_rating, 1),
        "attempts_rated": overall_attempts,
        "recommended_difficulty": recommend_target_difficulty(overall_rating),
        "topic_ratings": sorted(topic_ratings, key=lambda x: x["topic_id"]),
        "recent_history": [
            {
                "id": h.id,
                "attempt_id": h.attempt_id,
                "question_id": h.question_id,
                "topic_id": h.topic_id,
                "previous_rating": h.previous_rating,
                "question_rating": h.question_rating,
                "expected_score": h.expected_score,
                "observed_score": h.observed_score,
                "new_rating": h.new_rating,
                "created_at": h.created_at.isoformat() if h.created_at else None,
            }
            for h in hist_rows
        ],
    }
