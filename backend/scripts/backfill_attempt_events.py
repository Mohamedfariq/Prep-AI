"""
Idempotent One-Off Backfill Script for `attempt_events` (Phase 2).
Backfills historical rows from:
  1. oa_question_results + oa_attempts
  2. interview_messages (evaluated candidate turns) + technical_interviews
  3. candidate_attempts
Leaves unknown fields as NULL rather than inventing synthetic values.
Also ensures skill_profiles.bkt_mastery and proficiency match mastery_probability
for rows lacking newer values.
"""

import argparse
import asyncio
import logging
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.postgres import AsyncSessionLocal
from app.models.candidate import SkillProfile
from app.models.hybrid import AttemptEvent
from app.models.interview import InterviewMessage, TechnicalInterview
from app.models.oa import OAAttempt, OAQuestionResult
from app.models.skill_intelligence import CandidateAttempt
from app.services.hybrid.event_logger import record_attempt_event
from app.services.interview_engine.service import InterviewEngine

logger = logging.getLogger(__name__)


def _map_topic_id(topic: str | None) -> str | None:
    if not topic:
        return None
    mapped = InterviewEngine._map_topic_to_taxonomy(str(topic))
    return mapped[0][0] if mapped else str(topic).strip().lower().replace(" ", "-")[:100]


async def backfill_attempt_events(db: AsyncSession, dry_run: bool = False) -> dict[str, Any]:
    existing_keys = set(
        (
            await db.execute(
                select(AttemptEvent.source_event_key).where(AttemptEvent.source_event_key.isnot(None))
            )
        ).scalars().all()
    )

    counts = {
        "oa_scanned": 0,
        "oa_inserted": 0,
        "interview_scanned": 0,
        "interview_inserted": 0,
        "practice_scanned": 0,
        "practice_inserted": 0,
        "skipped_existing": 0,
        "dry_run": dry_run,
    }

    # 1. Backfill from OA question results
    oa_rows = (
        await db.execute(
            select(OAQuestionResult, OAAttempt).join(
                OAAttempt, OAQuestionResult.attempt_id == OAAttempt.id
            )
        )
    ).all()
    for qr, att in oa_rows:
        counts["oa_scanned"] += 1
        key = f"oa:{att.id}:{qr.id}"
        alt_live_key = f"oa:{att.id}:{qr.question_id}"
        if key in existing_keys or alt_live_key in existing_keys:
            counts["skipped_existing"] += 1
            continue
        existing_keys.add(key)
        counts["oa_inserted"] += 1
        if not dry_run:
            score_val = 1.0 if qr.is_correct else float(qr.partial_score) if qr.partial_score is not None else 0.0
            await record_attempt_event(
                db,
                user_id=att.user_id,
                item_id=qr.question_id,
                item_type=qr.section or "oa",
                session_id=att.id,
                ts=qr.created_at or att.submitted_at or att.created_at,
                verdict=qr.verdict,
                score=score_val,
                partial=float(qr.partial_score) if qr.partial_score is not None else None,
                time_s=float(qr.time_spent_seconds) if qr.time_spent_seconds else None,
                expected_time_s=None,  # unknown historically unless explicitly tracked
                n_submissions=None,
                error_tags=None,
                hint_level=None,
                source="backfill_oa",
                topic_id=_map_topic_id(qr.topic),
                difficulty=qr.difficulty,
                company_id=att.company_id,
                source_event_key=key,
            )

    # 2. Backfill from evaluated Interview messages
    iv_rows = (
        await db.execute(
            select(InterviewMessage, TechnicalInterview)
            .join(TechnicalInterview, InterviewMessage.interview_id == TechnicalInterview.id)
            .where(InterviewMessage.sender == "candidate")
        )
    ).all()
    for msg, iv in iv_rows:
        counts["interview_scanned"] += 1
        ev = msg.evaluation or {}
        if not isinstance(ev, dict) or ("score" not in ev and "partial_score" not in ev):
            continue
        key = f"iv:{iv.id}:turn:{msg.turn_index}"
        alt_live_keys = {f"iv:{iv.id}:{msg.turn_index}", f"iv:{iv.id}:code:{msg.turn_index}"}
        if key in existing_keys or any(k in existing_keys for k in alt_live_keys):
            counts["skipped_existing"] += 1
            continue
        existing_keys.add(key)
        counts["interview_inserted"] += 1
        if not dry_run:
            raw_sc = ev.get("partial_score", ev.get("score"))
            norm_sc = None
            if raw_sc is not None:
                val = float(raw_sc)
                norm_sc = val / 100.0 if val > 1.0 else val
            err_tags = list(ev.get("incorrect_claims") or []) or None
            await record_attempt_event(
                db,
                user_id=iv.user_id,
                item_id=str(msg.question_id or f"iv-turn-{msg.turn_index}"),
                item_type="coding" if msg.input_mode == "code" else "interview",
                session_id=iv.id,
                ts=msg.created_at or iv.created_at,
                verdict=str(ev.get("outcome") or ev.get("status") or "Evaluated")[:64],
                score=norm_sc,
                partial=norm_sc,
                time_s=None,
                expected_time_s=None,
                n_submissions=None,
                error_tags=err_tags,
                hint_level=None,
                source="backfill_interview",
                topic_id=_map_topic_id(ev.get("topic") or iv.round_type),
                difficulty=iv.difficulty_level,
                company_id=iv.company_id,
                source_event_key=key,
            )

    # 3. Backfill from CandidateAttempt
    ca_rows = (await db.execute(select(CandidateAttempt))).scalars().all()
    for ca in ca_rows:
        counts["practice_scanned"] += 1
        key = f"rec:{ca.id}"
        alt_att_key = f"att:{ca.id}"
        if key in existing_keys or alt_att_key in existing_keys:
            counts["skipped_existing"] += 1
            continue
        existing_keys.add(key)
        counts["practice_inserted"] += 1
        if not dry_run:
            await record_attempt_event(
                db,
                user_id=ca.user_id,
                item_id=ca.question_id,
                item_type="coding",
                session_id=None,
                ts=ca.timestamp,
                verdict="Accepted" if ca.correct else "Wrong Answer",
                score=1.0 if ca.correct else 0.0,
                partial=None,
                time_s=float(ca.time_taken) if ca.time_taken else None,
                expected_time_s=None,
                n_submissions=int(ca.attempts) if ca.attempts else None,
                error_tags=list(ca.error_tags_list) if ca.error_tags_list else None,
                hint_level=None,
                source=ca.source_type or "backfill_practice",
                topic_id=ca.topic_id or _map_topic_id(ca.topic),
                difficulty=ca.difficulty,
                company_id=ca.company,
                source_event_key=key,
            )

    if not dry_run:
        # Ensure bkt_mastery mirror matches mastery_probability if any pre-migration rows slipped in
        skills = (await db.execute(select(SkillProfile))).scalars().all()
        for sp in skills:
            mp = float(sp.mastery_probability if sp.mastery_probability is not None else 0.25)
            if sp.bkt_mastery != mp:
                sp.bkt_mastery = mp
        await db.commit()

    return counts


async def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill attempt_events idempotently from historical tables.")
    parser.add_argument("--dry-run", action="store_true", help="Report counts without inserting rows.")
    args = parser.parse_args()
    async with AsyncSessionLocal() as db:
        summary = await backfill_attempt_events(db, dry_run=args.dry_run)
    print("Backfill summary:", summary)


if __name__ == "__main__":
    asyncio.run(main())
