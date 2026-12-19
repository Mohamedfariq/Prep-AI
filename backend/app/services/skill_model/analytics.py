"""
Module 8 (D1 & D2): Pure SQL Performance Analytics.
- Repeated Mistake Detection: `GROUP BY (user_id, topic_id, tag) HAVING COUNT(*) >= min_count`
  across `error_tags` with optional date-range filters and related questions.
- Time-Per-Question Benchmarking: SQL aggregations across completed `candidate_attempts` and
  `oa_question_results` (excluding negative/zero/invalid durations and incomplete attempts,
  capping extreme outliers at MAX_VALID_SECONDS = 3600s).
"""

from datetime import datetime, timezone
from typing import Any
from sqlalchemy import and_, case, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.oa import OAAttempt, OAQuestionResult
from app.models.skill_intelligence import CandidateAttempt, ErrorTag

# Outlier policy: solving time <= 0 or > 3600s (1 hour on a single question) is invalid/idle-left-open
MIN_VALID_TIME_SECONDS = 1.0
MAX_VALID_TIME_SECONDS = 3600.0


def normalize_error_tag(raw_tag: str) -> str:
    """Explicit error-tag normalization: lowercased snake/space trimmed slug without silent conflation."""
    cleaned = " ".join((raw_tag or "").strip().lower().replace("_", " ").split())
    return cleaned[:120]


class SkillAnalyticsService:
    """Efficient SQL-first queries for repeated mistakes and time benchmarking."""

    @classmethod
    async def log_error_tags(
        cls,
        db: AsyncSession,
        user_id: str,
        attempt_id: str,
        question_id: str,
        topic_id: str,
        tags: list[str],
    ) -> list[ErrorTag]:
        created: list[ErrorTag] = []
        seen: set[str] = set()
        for raw in tags or []:
            norm = normalize_error_tag(raw)
            if not norm or norm in seen:
                continue
            seen.add(norm)
            et = ErrorTag(
                attempt_id=attempt_id,
                user_id=user_id,
                question_id=question_id,
                topic_id=topic_id,
                tag=norm,
            )
            db.add(et)
            created.append(et)
        if created:
            await db.flush()
        return created

    @classmethod
    async def get_repeated_mistakes(
        cls,
        db: AsyncSession,
        user_id: str,
        topic_id: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        min_occurrences: int = 3,
    ) -> list[dict[str, Any]]:
        """
        Detects repeated mistakes via SQL `GROUP BY user_id, topic_id, tag HAVING COUNT(*) >= min_occurrences`.
        Returns occurrence count, latest timestamp, and distinct related questions.
        """
        filters = [ErrorTag.user_id == user_id]
        if topic_id:
            filters.append(ErrorTag.topic_id == topic_id)
        if start_date:
            sd = start_date if start_date.tzinfo else start_date.replace(tzinfo=timezone.utc)
            filters.append(ErrorTag.created_at >= sd)
        if end_date:
            ed = end_date if end_date.tzinfo else end_date.replace(tzinfo=timezone.utc)
            filters.append(ErrorTag.created_at <= ed)

        stmt = (
            select(
                ErrorTag.topic_id,
                ErrorTag.tag,
                func.count(ErrorTag.id).label("occurrence_count"),
                func.max(ErrorTag.created_at).label("most_recent_at"),
            )
            .where(and_(*filters))
            .group_by(ErrorTag.user_id, ErrorTag.topic_id, ErrorTag.tag)
            .having(func.count(ErrorTag.id) >= max(1, int(min_occurrences)))
            .order_by(func.count(ErrorTag.id).desc(), func.max(ErrorTag.created_at).desc())
        )
        rows = (await db.execute(stmt)).all()
        if not rows:
            return []

        results: list[dict[str, Any]] = []
        for r in rows:
            q_stmt = (
                select(ErrorTag.question_id)
                .where(
                    and_(
                        ErrorTag.user_id == user_id,
                        ErrorTag.topic_id == r.topic_id,
                        ErrorTag.tag == r.tag,
                        *filters[1:],
                    )
                )
                .distinct()
                .limit(10)
            )
            rel_qs = list((await db.execute(q_stmt)).scalars().all())
            most_recent = r.most_recent_at
            results.append({
                "topic_id": r.topic_id,
                "error_tag": r.tag,
                "occurrence_count": int(r.occurrence_count),
                "most_recent_occurrence": most_recent.isoformat() if hasattr(most_recent, "isoformat") else str(most_recent),
                "related_questions": rel_qs,
            })
        return results

    @classmethod
    async def get_time_benchmarks(
        cls,
        db: AsyncSession,
        user_id: str,
        topic_id: str | None = None,
        difficulty: str | None = None,
    ) -> dict[str, Any]:
        """
        Computes candidate solving-time statistics cleanly via SQL aggregations over completed
        attempts (`candidate_attempts` + completed `oa_question_results`) excluding invalid/negative
        durations and extreme outliers (`> 3600s`), without exposing any other candidate PII.
        """
        ca_filters = [
            CandidateAttempt.user_id == user_id,
            CandidateAttempt.time_taken >= MIN_VALID_TIME_SECONDS,
            CandidateAttempt.time_taken <= MAX_VALID_TIME_SECONDS,
        ]
        if topic_id:
            ca_filters.append((CandidateAttempt.topic_id == topic_id) | (CandidateAttempt.topic.ilike(topic_id)))
        if difficulty:
            ca_filters.append(CandidateAttempt.difficulty.ilike(difficulty))

        # 1. SQL Aggregate on candidate_attempts
        overall_stmt = select(
            func.count(CandidateAttempt.id).label("cnt"),
            func.avg(CandidateAttempt.time_taken).label("avg_t"),
            func.min(CandidateAttempt.time_taken).label("min_t"),
            func.max(CandidateAttempt.time_taken).label("max_t"),
            func.avg(case((CandidateAttempt.correct.is_(True), 1.0), else_=0.0)).label("acc"),
        ).where(and_(*ca_filters))
        oa_overall_filters = [
            OAAttempt.user_id == user_id,
            OAAttempt.status == "submitted",
            OAQuestionResult.time_spent_seconds >= int(MIN_VALID_TIME_SECONDS),
            OAQuestionResult.time_spent_seconds <= int(MAX_VALID_TIME_SECONDS),
        ]
        if topic_id:
            oa_overall_filters.append(OAQuestionResult.topic.ilike(f"%{topic_id}%"))
        if difficulty:
            oa_overall_filters.append(OAQuestionResult.difficulty.ilike(difficulty))

        oa_overall_stmt = (
            select(
                func.count(OAQuestionResult.id).label("cnt"),
                func.avg(OAQuestionResult.time_spent_seconds).label("avg_t"),
                func.min(OAQuestionResult.time_spent_seconds).label("min_t"),
                func.max(OAQuestionResult.time_spent_seconds).label("max_t"),
                func.avg(case((OAQuestionResult.is_correct.is_(True), 1.0), else_=0.0)).label("acc"),
            )
            .select_from(OAQuestionResult)
            .join(OAAttempt, OAAttempt.id == OAQuestionResult.attempt_id)
            .where(and_(*oa_overall_filters))
        )

        ca_row = (await db.execute(overall_stmt)).first()
        oa_row = (await db.execute(oa_overall_stmt)).first()

        # Fetch ordered durations for median computation (dialect-safe across SQLite & Postgres)
        dur_stmt = select(CandidateAttempt.time_taken).where(and_(*ca_filters))
        oa_dur_stmt = (
            select(OAQuestionResult.time_spent_seconds)
            .select_from(OAQuestionResult)
            .join(OAAttempt, OAAttempt.id == OAQuestionResult.attempt_id)
            .where(and_(*oa_overall_filters))
        )
        durations = [float(x) for x in (await db.execute(dur_stmt)).scalars().all()]
        durations.extend(float(x) for x in (await db.execute(oa_dur_stmt)).scalars().all())
        durations.sort()

        total_count = int((ca_row.cnt or 0) + (oa_row.cnt or 0))
        if total_count > 0:
            weighted_sum = (float(ca_row.avg_t or 0) * int(ca_row.cnt or 0)) + (
                float(oa_row.avg_t or 0) * int(oa_row.cnt or 0)
            )
            avg_time = round(weighted_sum / total_count, 2)
            weighted_acc = (float(ca_row.acc or 0) * int(ca_row.cnt or 0)) + (
                float(oa_row.acc or 0) * int(oa_row.cnt or 0)
            )
            accuracy = round((weighted_acc / total_count) * 100.0, 1)
            mins = [float(x) for x in (ca_row.min_t, oa_row.min_t) if x is not None]
            maxs = [float(x) for x in (ca_row.max_t, oa_row.max_t) if x is not None]
            min_time = round(min(mins), 2) if mins else 0.0
            max_time = round(max(maxs), 2) if maxs else 0.0
            mid = len(durations) // 2
            median_time = (
                round((durations[mid - 1] + durations[mid]) / 2.0, 2)
                if durations and len(durations) % 2 == 0
                else (round(durations[mid], 2) if durations else 0.0)
            )
        else:
            avg_time = median_time = min_time = max_time = accuracy = 0.0

        # 2. Topic-wise breakdown (SQL GROUP BY)
        by_topic_stmt = (
            select(
                CandidateAttempt.topic_id,
                CandidateAttempt.topic,
                func.count(CandidateAttempt.id).label("cnt"),
                func.avg(CandidateAttempt.time_taken).label("avg_t"),
                func.avg(case((CandidateAttempt.correct.is_(True), 1.0), else_=0.0)).label("acc"),
            )
            .where(and_(*ca_filters))
            .group_by(CandidateAttempt.topic_id, CandidateAttempt.topic)
        )
        topic_rows = (await db.execute(by_topic_stmt)).all()

        # 3. Difficulty-wise breakdown (SQL GROUP BY)
        by_diff_stmt = (
            select(
                CandidateAttempt.difficulty,
                func.count(CandidateAttempt.id).label("cnt"),
                func.avg(CandidateAttempt.time_taken).label("avg_t"),
                func.avg(case((CandidateAttempt.correct.is_(True), 1.0), else_=0.0)).label("acc"),
            )
            .where(and_(*ca_filters))
            .group_by(CandidateAttempt.difficulty)
        )
        diff_rows = (await db.execute(by_diff_stmt)).all()

        # 4. Aggregate population baseline (anonymized SQL average, zero PII exposed)
        base_ca_stmt = select(
            func.avg(CandidateAttempt.time_taken).label("base_avg"),
            func.count(CandidateAttempt.id).label("base_cnt"),
        ).where(
            and_(
                CandidateAttempt.time_taken >= MIN_VALID_TIME_SECONDS,
                CandidateAttempt.time_taken <= MAX_VALID_TIME_SECONDS,
            )
        )
        base_row = (await db.execute(base_ca_stmt)).first()
        baseline_avg = round(float(base_row.base_avg or 180.0), 2) if base_row and base_row.base_cnt else 180.0

        # Speed vs Accuracy Profile (never equates speed alone with mastery)
        pace_ratio = (avg_time / baseline_avg) if (baseline_avg > 0 and avg_time > 0) else 1.0
        if total_count == 0:
            profile_label = "Insufficient Completed Attempts"
        elif accuracy >= 70.0 and pace_ratio <= 1.05:
            profile_label = "Accurate & Consistent Pace"
        elif accuracy >= 70.0 and pace_ratio > 1.05:
            profile_label = "Accurate but Slow"
        elif accuracy < 70.0 and pace_ratio <= 0.90:
            profile_label = "Fast but Inaccurate (Slow down & check edge cases)"
        else:
            profile_label = "Building Speed & Accuracy"

        return {
            "completed_attempts_count": total_count,
            "average_time_seconds": avg_time,
            "median_time_seconds": median_time,
            "min_time_seconds": min_time,
            "max_time_seconds": max_time,
            "accuracy_percent": accuracy,
            "historical_baseline_seconds": baseline_avg,
            "relative_pace_ratio": round(pace_ratio, 2),
            "speed_accuracy_classification": profile_label,
            "outlier_policy": f"Valid durations strictly within [{int(MIN_VALID_TIME_SECONDS)}s, {int(MAX_VALID_TIME_SECONDS)}s]",
            "by_topic": [
                {
                    "topic_id": r.topic_id or r.topic.lower().replace(" ", "-"),
                    "topic": r.topic,
                    "attempts": int(r.cnt),
                    "average_time_seconds": round(float(r.avg_t or 0.0), 2),
                    "accuracy_percent": round(float(r.acc or 0.0) * 100.0, 1),
                }
                for r in topic_rows
            ],
            "by_difficulty": [
                {
                    "difficulty": r.difficulty,
                    "attempts": int(r.cnt),
                    "average_time_seconds": round(float(r.avg_t or 0.0), 2),
                    "accuracy_percent": round(float(r.acc or 0.0) * 100.0, 1),
                }
                for r in diff_rows
            ],
        }
