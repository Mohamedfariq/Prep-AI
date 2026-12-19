"""
Phase 1 (B3): Idempotent MongoDB -> PostgreSQL Data Migration Utility.
Features:
- `--dry-run` mode (reads and validates without committing writes)
- `--batch-size` batched commits
- Duplicate detection (skips/upserts cleanly)
- Missing/malformed field handling & referential integrity mapping
- Retains all original MongoDB documents (never deletes source data)

Usage:
    python scripts/migrate_mongo_to_postgres.py --dry-run
    python scripts/migrate_mongo_to_postgres.py --batch-size 100
"""

import argparse
import asyncio
from datetime import datetime, timezone
import logging
from pathlib import Path
import sys
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from motor.motor_asyncio import AsyncIOMotorClient
from sqlalchemy import select

from app.config.settings import get_settings
from app.database.postgres import AsyncSessionLocal
from app.models.skill_intelligence import CandidateAttempt, LegacyAssessment, Recommendation
from app.models.user import User
from app.utils.security import hash_password

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("mongo_to_pg_migration")


def _parse_dt(val: Any) -> datetime:
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    if isinstance(val, str):
        try:
            dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            pass
    return datetime.now(timezone.utc)


async def run_migration(dry_run: bool = True, batch_size: int = 100) -> dict[str, Any]:
    settings = get_settings()
    mongo_client = AsyncIOMotorClient(settings.mongodb_uri, serverSelectionTimeoutMS=4000)
    mdb = mongo_client[settings.database_name]
    await mdb.command("ping")

    summary: dict[str, Any] = {
        "dry_run": dry_run,
        "collections": {},
        "errors": [],
    }

    async with AsyncSessionLocal() as pg:
        # Build User lookup map (both Postgres ID and lowercase email -> Postgres User ID)
        pg_users = (await pg.execute(select(User))).scalars().all()
        valid_user_ids = {u.id for u in pg_users}
        email_to_pg_id = {u.email.lower(): u.id for u in pg_users}
        default_user_id = pg_users[0].id if pg_users else None

        # 1. Migrate Mongo `users` -> map IDs safely
        mongo_uid_to_pg: dict[str, str] = {}
        u_stats = {"total": 0, "migrated": 0, "skipped_duplicates": 0, "errors": 0}
        async for doc in mdb.users.find({}):
            u_stats["total"] += 1
            try:
                m_uid = str(doc.get("_id"))
                email = str(doc.get("email") or "").strip().lower()
                if not email:
                    raise ValueError("Missing email")
                if email in email_to_pg_id:
                    mongo_uid_to_pg[m_uid] = email_to_pg_id[email]
                    u_stats["skipped_duplicates"] += 1
                else:
                    new_u = User(
                        name=str(doc.get("name") or "Migrated Candidate")[:120],
                        email=email,
                        password_hash=str(doc.get("password_hash") or hash_password("Migrated@123")),
                        graduation_year=doc.get("graduation_year"),
                        branch=doc.get("branch"),
                    )
                    if not dry_run:
                        pg.add(new_u)
                        await pg.flush()
                    mongo_uid_to_pg[m_uid] = new_u.id
                    valid_user_ids.add(new_u.id)
                    email_to_pg_id[email] = new_u.id
                    u_stats["migrated"] += 1
            except Exception as err:
                u_stats["errors"] += 1
                summary["errors"].append(f"users:{doc.get('_id')}: {err}")
        summary["collections"]["users"] = u_stats

        def _resolve_uid(raw_uid: Any) -> str | None:
            key = str(raw_uid or "")
            if key in valid_user_ids:
                return key
            if key in mongo_uid_to_pg:
                return mongo_uid_to_pg[key]
            return default_user_id

        # 2. Migrate `assessments` -> `legacy_assessments`
        existing_assess_ids = set((await pg.execute(select(LegacyAssessment.id))).scalars().all())
        a_stats = {"total": 0, "migrated": 0, "skipped_duplicates": 0, "errors": 0}
        pending = 0
        async for doc in mdb.assessments.find({}):
            a_stats["total"] += 1
            try:
                doc_id = str(doc.get("_id"))
                if doc_id in existing_assess_ids:
                    a_stats["skipped_duplicates"] += 1
                    continue
                target_uid = _resolve_uid(doc.get("user_id"))
                if not target_uid:
                    raise ValueError("No valid user_id mapping available")
                row = LegacyAssessment(
                    id=doc_id,
                    user_id=target_uid,
                    company_id=doc.get("company_id"),
                    duration_minutes=int(doc.get("duration_minutes") or 45),
                    question_ids=list(doc.get("question_ids") or []),
                    answers=list(doc.get("answers") or []),
                    status=str(doc.get("status") or "in_progress"),
                    score=int(doc.get("score") or 0),
                    accuracy=float(doc.get("accuracy") or 0.0),
                    created_at=_parse_dt(doc.get("created_at")),
                    submitted_at=_parse_dt(doc.get("submitted_at")) if doc.get("submitted_at") else None,
                )
                if not dry_run:
                    pg.add(row)
                    pending += 1
                    if pending >= batch_size:
                        await pg.commit()
                        pending = 0
                existing_assess_ids.add(doc_id)
                a_stats["migrated"] += 1
            except Exception as err:
                a_stats["errors"] += 1
                summary["errors"].append(f"assessments:{doc.get('_id')}: {err}")
        summary["collections"]["assessments"] = a_stats

        # 3. Migrate `candidate_attempts` -> `candidate_attempts`
        existing_att_ids = set((await pg.execute(select(CandidateAttempt.id))).scalars().all())
        c_stats = {"total": 0, "migrated": 0, "skipped_duplicates": 0, "errors": 0}
        async for doc in mdb.candidate_attempts.find({}):
            c_stats["total"] += 1
            try:
                doc_id = str(doc.get("_id"))
                if doc_id in existing_att_ids:
                    c_stats["skipped_duplicates"] += 1
                    continue
                target_uid = _resolve_uid(doc.get("user_id"))
                if not target_uid:
                    raise ValueError("No valid user_id mapping available")
                topic_str = str(doc.get("topic") or "General")
                row = CandidateAttempt(
                    id=doc_id,
                    user_id=target_uid,
                    question_id=str(doc.get("question_id") or doc_id),
                    company=doc.get("company"),
                    topic=topic_str,
                    topic_id=topic_str.lower().replace(" ", "-"),
                    difficulty=str(doc.get("difficulty") or "Medium"),
                    correct=bool(doc.get("correct", False)),
                    time_taken=max(0.0, float(doc.get("time_taken") or 0.0)),
                    attempts=max(1, int(doc.get("attempts") or 1)),
                    source_type="practice",
                    timestamp=_parse_dt(doc.get("timestamp")),
                )
                if not dry_run:
                    pg.add(row)
                    pending += 1
                    if pending >= batch_size:
                        await pg.commit()
                        pending = 0
                existing_att_ids.add(doc_id)
                c_stats["migrated"] += 1
            except Exception as err:
                c_stats["errors"] += 1
                summary["errors"].append(f"candidate_attempts:{doc.get('_id')}: {err}")
        summary["collections"]["candidate_attempts"] = c_stats

        # 4. Migrate `recommendations` -> `recommendations`
        existing_rec_ids = set((await pg.execute(select(Recommendation.id))).scalars().all())
        r_stats = {"total": 0, "migrated": 0, "skipped_duplicates": 0, "errors": 0}
        async for doc in mdb.recommendations.find({}):
            r_stats["total"] += 1
            try:
                doc_id = str(doc.get("_id"))
                if doc_id in existing_rec_ids:
                    r_stats["skipped_duplicates"] += 1
                    continue
                target_uid = _resolve_uid(doc.get("user_id"))
                if not target_uid:
                    raise ValueError("No valid user_id mapping available")
                topic_str = str(doc.get("topic") or "Arrays")
                reason_str = str(doc.get("reason") or f"Recommended practice in {topic_str}")
                row = Recommendation(
                    id=doc_id,
                    user_id=target_uid,
                    question_id=str(doc.get("question_id") or doc_id),
                    question_key=doc.get("question_key"),
                    title=str(doc.get("title") or "Practice Question")[:500],
                    topic=topic_str,
                    topic_id=topic_str.lower().replace(" ", "-"),
                    difficulty=str(doc.get("difficulty") or "Medium"),
                    company=doc.get("company"),
                    company_relevance=float(doc.get("company_relevance") or 0.0),
                    score=float(doc.get("score") or 0.0),
                    reason=reason_str,
                    reasons=[reason_str],
                    status=str(doc.get("status") or "new"),
                    generated_at=_parse_dt(doc.get("generated_at")),
                )
                if not dry_run:
                    pg.add(row)
                    pending += 1
                    if pending >= batch_size:
                        await pg.commit()
                        pending = 0
                existing_rec_ids.add(doc_id)
                r_stats["migrated"] += 1
            except Exception as err:
                r_stats["errors"] += 1
                summary["errors"].append(f"recommendations:{doc.get('_id')}: {err}")
        summary["collections"]["recommendations"] = r_stats

        if dry_run:
            await pg.rollback()
        else:
            await pg.commit()

    mongo_client.close()
    logger.info("Migration summary: %s", summary)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Migrate legacy MongoDB collections to PostgreSQL")
    parser.add_argument("--dry-run", action="store_true", help="Validate without committing writes to PostgreSQL")
    parser.add_argument("--batch-size", type=int, default=100, help="Commit batch size")
    args = parser.parse_args()
    asyncio.run(run_migration(dry_run=args.dry_run, batch_size=args.batch_size))
