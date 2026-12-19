"""
Module 8 (C3): Elo-Style Difficulty Calibration Service.
Separates problem-solving ability ratings (`CandidateRating` & `QuestionRating`)
from BKT topic mastery probabilities (`SkillProfile.mastery_probability`), with
duplicate-attempt protection and full rating transition auditability in `RatingHistory`.
"""

from datetime import datetime, timezone
from typing import Any
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.skill_intelligence import CandidateRating, QuestionRating, RatingHistory

DEFAULT_CANDIDATE_RATING = 1200.0
DEFAULT_K_FACTOR = 32.0
QUESTION_K_FACTOR = 8.0

DIFFICULTY_BASE_RATINGS: dict[str, float] = {
    "easy": 1000.0,
    "medium": 1300.0,
    "hard": 1600.0,
}


def initial_question_rating(difficulty: str | None) -> float:
    return DIFFICULTY_BASE_RATINGS.get((difficulty or "medium").lower().strip(), 1300.0)


def expected_probability(candidate_rating: float, question_rating: float) -> float:
    """Computes standard Elo expected score E in (0, 1)."""
    exponent = (float(question_rating) - float(candidate_rating)) / 400.0
    return 1.0 / (1.0 + (10.0 ** exponent))


def compute_new_rating(
    current_rating: float,
    expected_score: float,
    observed_score: float,
    k_factor: float = DEFAULT_K_FACTOR,
) -> float:
    """Updates Elo rating using `R_new = R_old + K * (S - E)` clamped to `[100, 3500]`."""
    s = max(0.0, min(1.0, float(observed_score)))
    delta = float(k_factor) * (s - float(expected_score))
    return round(max(100.0, min(3500.0, float(current_rating) + delta)), 2)


def recommend_target_difficulty(candidate_rating: float) -> str:
    """Maps calibrated candidate Elo rating to adaptive question difficulty band."""
    r = float(candidate_rating)
    if r < 1120.0:
        return "Easy"
    if r <= 1450.0:
        return "Medium"
    return "Hard"


class EloCalibrationService:
    """Transactional Elo calibration helper for candidate ability and question difficulty."""

    @classmethod
    async def get_or_init_question_rating(
        cls,
        db: AsyncSession,
        question_id: str,
        difficulty: str | None = None,
    ) -> QuestionRating:
        qr = (
            await db.execute(select(QuestionRating).where(QuestionRating.question_id == question_id))
        ).scalars().first()
        if not qr:
            qr = QuestionRating(
                question_id=question_id,
                rating=initial_question_rating(difficulty),
                attempts_count=0,
            )
            db.add(qr)
            await db.flush()
        return qr

    @classmethod
    async def get_or_init_candidate_rating(
        cls,
        db: AsyncSession,
        user_id: str,
        topic_id: str | None = None,
    ) -> CandidateRating:
        cond = (
            and_(CandidateRating.user_id == user_id, CandidateRating.topic_id.is_(None))
            if topic_id is None
            else and_(CandidateRating.user_id == user_id, CandidateRating.topic_id == topic_id)
        )
        cr = (await db.execute(select(CandidateRating).where(cond))).scalars().first()
        if not cr:
            cr = CandidateRating(
                user_id=user_id,
                topic_id=topic_id,
                rating=DEFAULT_CANDIDATE_RATING,
                attempts_rated=0,
            )
            db.add(cr)
            await db.flush()
        return cr

    @classmethod
    async def record_attempt_elo(
        cls,
        db: AsyncSession,
        user_id: str,
        question_id: str,
        attempt_id: str,
        observed_score: float,
        difficulty: str | None = "Medium",
        topic_id: str | None = None,
        k_factor: float = DEFAULT_K_FACTOR,
    ) -> dict[str, Any]:
        """
        Updates candidate overall rating (and topic-specific rating if `topic_id` provided)
        plus question difficulty calibration inside the caller's transaction.
        Guards against duplicate processing of the same `(user_id, attempt_id, scope)`.
        """
        s_val = max(0.0, min(1.0, float(observed_score)))
        qr = await cls.get_or_init_question_rating(db, question_id, difficulty)

        scopes: list[str | None] = [None]
        if topic_id:
            scopes.append(topic_id)

        results: dict[str, Any] = {}
        now = datetime.now(timezone.utc)

        for scope_topic in scopes:
            scope_key = scope_topic or "__overall__"
            dup_cond = (
                and_(
                    RatingHistory.user_id == user_id,
                    RatingHistory.attempt_id == attempt_id,
                    RatingHistory.topic_id.is_(None),
                )
                if scope_topic is None
                else and_(
                    RatingHistory.user_id == user_id,
                    RatingHistory.attempt_id == attempt_id,
                    RatingHistory.topic_id == scope_topic,
                )
            )
            existing_hist = (await db.execute(select(RatingHistory).where(dup_cond))).scalars().first()
            if existing_hist:
                results[scope_key] = {
                    "duplicate_skipped": True,
                    "previous_rating": existing_hist.previous_rating,
                    "new_rating": existing_hist.new_rating,
                    "expected_score": existing_hist.expected_score,
                }
                continue

            cr = await cls.get_or_init_candidate_rating(db, user_id, scope_topic)
            prev_r = float(cr.rating)
            q_r = float(qr.rating)
            exp_s = round(expected_probability(prev_r, q_r), 4)
            new_r = compute_new_rating(prev_r, exp_s, s_val, k_factor=k_factor)

            cr.rating = new_r
            cr.attempts_rated = int(cr.attempts_rated or 0) + 1
            cr.updated_at = now

            if scope_topic is None:
                # Calibrate question difficulty rating inversely to candidate expected success
                q_expected = 1.0 - exp_s
                q_observed = 1.0 - s_val
                qr.rating = compute_new_rating(q_r, q_expected, q_observed, k_factor=QUESTION_K_FACTOR)
                qr.attempts_count = int(qr.attempts_count or 0) + 1
                qr.updated_at = now

            hist = RatingHistory(
                user_id=user_id,
                question_id=question_id,
                attempt_id=attempt_id,
                topic_id=scope_topic,
                previous_rating=prev_r,
                question_rating=q_r,
                expected_score=exp_s,
                observed_score=round(s_val, 3),
                new_rating=new_r,
                k_factor=k_factor,
            )
            db.add(hist)
            results[scope_key] = {
                "duplicate_skipped": False,
                "previous_rating": prev_r,
                "new_rating": new_r,
                "expected_score": exp_s,
                "observed_score": round(s_val, 3),
                "question_rating": float(qr.rating),
            }

        await db.flush()
        return {
            "attempt_id": attempt_id,
            "question_id": question_id,
            "overall": results.get("__overall__", {}),
            "topic": results.get(topic_id, {}) if topic_id else None,
        }
