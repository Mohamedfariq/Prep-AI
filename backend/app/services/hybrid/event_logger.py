"""
Unified AttemptEvent writer & SkillProfile BKT mirror helpers (Phase 2).
Writes normalized attempt events across OA, Interview, and Recommended practice
without inventing unavailable values (left None / null cleanly).
"""

from datetime import datetime, timezone
from typing import Any
import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate import SkillProfile
from app.models.hybrid import AttemptEvent


def expected_time_seconds_for(difficulty: str | None, item_type: str | None = None) -> float:
    """Returns canonical expected completion time in seconds for difficulty / item type."""
    itype = (item_type or "coding").strip().lower()
    diff = (difficulty or "Medium").strip().lower()
    if itype in ("aptitude", "cs_mcq", "mcq"):
        return 120.0
    if itype == "interview":
        return 180.0
    if diff == "easy":
        return 900.0
    if diff == "hard":
        return 3000.0
    return 1800.0


def sync_skill_bkt_fields(
    skill: SkillProfile,
    new_bkt: float,
    update_proficiency_if_unlearned: bool = True,
) -> None:
    """
    Keeps `mastery_probability` and `bkt_mastery` identically synced.
    For cold-start / unlearned topics, keeps `proficiency` aligned unless hybrid blend writes `prof_t`.
    """
    clamped = round(max(0.01, min(0.99, float(new_bkt))), 4)
    skill.mastery_probability = clamped
    skill.bkt_mastery = clamped
    if update_proficiency_if_unlearned and int(skill.attempts or 0) < 20:
        skill.proficiency = clamped


async def record_attempt_event(
    db: AsyncSession,
    *,
    user_id: str,
    item_id: str,
    item_type: str,
    source: str,
    session_id: str | None = None,
    ts: datetime | None = None,
    verdict: str | None = None,
    score: float | None = None,
    partial: float | None = None,
    time_s: float | None = None,
    expected_time_s: float | None = None,
    n_submissions: int | None = None,
    error_tags: list[str] | None = None,
    hint_level: int | None = None,
    topic_id: str | None = None,
    difficulty: str | None = None,
    company_id: str | None = None,
    source_event_key: str | None = None,
) -> AttemptEvent:
    """
    Inserts an immutable `attempt_events` record.
    If `source_event_key` already exists, returns the existing row idempotently.
    """
    if source_event_key:
        existing = (
            await db.execute(
                select(AttemptEvent).where(AttemptEvent.source_event_key == source_event_key).limit(1)
            )
        ).scalars().first()
        if existing is not None:
            return existing

    event_ts = ts or datetime.now(timezone.utc)
    if event_ts.tzinfo is None:
        event_ts = event_ts.replace(tzinfo=timezone.utc)

    evt = AttemptEvent(
        id=str(uuid.uuid4()),
        user_id=user_id,
        item_id=str(item_id),
        item_type=str(item_type or "coding"),
        session_id=str(session_id) if session_id else None,
        ts=event_ts,
        verdict=str(verdict)[:64] if verdict else None,
        score=float(score) if score is not None else None,
        partial=float(partial) if partial is not None else None,
        time_s=max(0.0, float(time_s)) if time_s is not None else None,
        expected_time_s=(
            float(expected_time_s)
            if expected_time_s is not None
            else (None if str(source).startswith("backfill") else expected_time_seconds_for(difficulty, item_type))
        ),
        n_submissions=int(n_submissions) if n_submissions is not None else None,
        error_tags=list(error_tags) if error_tags is not None else None,
        hint_level=int(hint_level) if hint_level is not None else None,
        source=str(source),
        topic_id=str(topic_id)[:100] if topic_id else None,
        difficulty=str(difficulty)[:40] if difficulty else None,
        company_id=str(company_id)[:100] if company_id else None,
        source_event_key=source_event_key,
    )
    db.add(evt)
    return evt
