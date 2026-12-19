"""
Phase 1 Comprehensive Automated Test Suite (Modules 14 & 8)
Covers:
- Alembic clean DB upgrade / downgrade / re-upgrade & existing PostgreSQL HNSW schema verification
- Live PostgreSQL pgvector insertion, cosine similarity search, & HNSW index plan check
- MongoDB -> PostgreSQL idempotent migration utility (dry-run, batching, duplicate detection)
- Forgetting decay edge cases (0d, 30d, 180d, missing timestamp, naive/UTC TZ, no repeated decay)
- Prerequisite graph DAG (single/multiple prereqs, weak cap, strong no-cap, cycle rejection, independent)
- Elo difficulty calibration (correct/incorrect, expected score formula, duplicate attempt guard, history)
- SQL analytics (repeated mistakes >= 3 vs < 3, topic grouping, date range filters, time benchmarks & outlier/invalid exclusion)
- End-to-end API & downstream integration (assessments, attempts, recommendations, skills, ratings, oa_selector, auth ownership)
"""

from datetime import datetime, timedelta, timezone
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid

import httpx
from sqlalchemy import inspect as sa_inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.bkt.service import update_mastery
from app.config.settings import get_settings
from app.database.postgres import Base, get_db
from app.main import app
from app.models.candidate import CandidateProfile, SkillProfile
from app.models.company import Company
from app.models.oa import OAAttempt, OAQuestionResult
from app.models.question import Question
from app.models.skill_intelligence import (
    CandidateAttempt,
    CandidateRating,
    ErrorTag,
    LegacyAssessment,
    QuestionRating,
    RatingHistory,
    Recommendation,
    TopicPrerequisite,
)
from app.models.user import User
from app.routers.dependencies import get_current_user
from app.services.oa_engine.selector import OASelector
from app.services.skill_model.analytics import SkillAnalyticsService, normalize_error_tag
from app.services.skill_model.elo import (
    DEFAULT_CANDIDATE_RATING,
    EloCalibrationService,
    compute_new_rating,
    expected_probability,
)
from app.services.skill_model.forgetting import (
    compute_decayed_mastery,
    normalize_utc,
    resolve_decay_constant,
)
from app.services.skill_model.prerequisite_graph import (
    DEFAULT_PREREQUISITE_EDGES,
    apply_prerequisite_capping,
    ensure_default_prerequisites,
    validate_dag,
)
from app.services.skill_model.profile_service import SkillIntelligenceService
from app.utils.security import hash_password


BACKEND_DIR = Path(__file__).resolve().parents[1]


class TestPhase1ForgettingDecay(unittest.TestCase):
    def test_zero_short_long_elapsed_and_no_cumulative_decay(self):
        now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
        # No elapsed time
        m_zero, d_zero = compute_decayed_mastery(0.80, now, decay_constant=90.0, now=now)
        self.assertEqual(m_zero, 0.80)
        self.assertEqual(d_zero, 0.0)

        # Short elapsed (30 days)
        t_30 = now - timedelta(days=30)
        m_30, d_30 = compute_decayed_mastery(0.80, t_30, decay_constant=90.0, now=now)
        self.assertAlmostEqual(m_30, 0.80 * math.exp(-30.0 / 90.0), places=4)
        self.assertAlmostEqual(d_30, 30.0, places=3)

        # Long elapsed (180 days)
        t_180 = now - timedelta(days=180)
        m_180, _ = compute_decayed_mastery(0.80, t_180, decay_constant=90.0, now=now)
        self.assertAlmostEqual(m_180, 0.80 * math.exp(-180.0 / 90.0), places=4)
        self.assertLess(m_180, m_30)

        # Calling repeatedly against raw m0 does NOT compound decay
        m_30_again, _ = compute_decayed_mastery(0.80, t_30, decay_constant=90.0, now=now)
        self.assertEqual(m_30, m_30_again)

    def test_missing_timestamp_and_timezone_normalization(self):
        now_utc = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
        m_missing, d_missing = compute_decayed_mastery(0.72, None, decay_constant=90.0, now=now_utc)
        self.assertEqual(m_missing, 0.72)
        self.assertEqual(d_missing, 0.0)

        naive_past = datetime(2026, 5, 2, 12, 0)
        aware_past = datetime(2026, 5, 2, 12, 0, tzinfo=timezone.utc)
        m_naive, _ = compute_decayed_mastery(0.75, naive_past, decay_constant=90.0, now=now_utc)
        m_aware, _ = compute_decayed_mastery(0.75, aware_past, decay_constant=90.0, now=now_utc)
        self.assertEqual(m_naive, m_aware)
        self.assertEqual(normalize_utc(naive_past), aware_past)

        # Category & topic decay resolution
        self.assertEqual(resolve_decay_constant("unknown-topic", "DSA", None), 90.0)
        self.assertEqual(resolve_decay_constant("arrays", "DSA", None), 110.0)
        self.assertEqual(resolve_decay_constant("dbms-core", "CS Fundamentals", None), 120.0)
        self.assertEqual(resolve_decay_constant("arrays", "DSA", 45.0), 45.0)


class TestPhase1PrerequisiteGraph(unittest.TestCase):
    def test_dag_validation_and_cycle_rejection(self):
        order = validate_dag(DEFAULT_PREREQUISITE_EDGES)
        self.assertIn("arrays", order)
        self.assertIn("graphs", order)
        self.assertLess(order.index("recursion"), order.index("trees"))
        self.assertLess(order.index("trees"), order.index("graphs"))

        cyclic = [
            ("Arrays", "Trees"),
            ("Trees", "Graph Algorithms"),
            ("Graph Algorithms", "Arrays"),
        ]
        with self.assertRaises(ValueError):
            validate_dag(cyclic)

    def test_single_multi_weak_strong_and_independent_capping(self):
        masteries = {
            "Arrays": 0.85,
            "Recursion": 0.30,  # Weak prereq for Trees & Backtracking
            "Trees": 0.80,
            "Graph Algorithms": 0.90,
            "Hashing": 0.78,    # Strong prereq
            "DBMS": 0.74,       # Independent topic
        }
        edges = [
            ("Recursion", "Trees"),
            ("Arrays", "Trees"),
            ("Trees", "Graph Algorithms"),
            ("Hashing", "Graphs"),
        ]
        adjusted, caps = apply_prerequisite_capping(masteries, edges=edges, strategy="soft_min_margin", margin=0.15)
        # Trees effective <= min(0.80, 0.30 + 0.15) = 0.45
        self.assertAlmostEqual(adjusted["Trees"], 0.45, places=4)
        self.assertAlmostEqual(masteries["Trees"], 0.80, places=4)  # input non-destructively untouched
        # Graph Algorithms depends on Trees (now effective 0.45) -> capped at 0.45 + 0.15 = 0.60
        self.assertAlmostEqual(adjusted["Graph Algorithms"], 0.60, places=4)
        self.assertIn("Trees", caps)
        self.assertEqual(adjusted["DBMS"], 0.74)

        # Strong prerequisite does not suppress weaker or equal child
        strong_masteries = {"Arrays": 0.95, "Binary Search": 0.60}
        adj2, caps2 = apply_prerequisite_capping(
            strong_masteries, edges=[("Arrays", "Binary Search")], strategy="soft_min_margin", margin=0.15
        )
        self.assertEqual(adj2["Binary Search"], 0.60)
        self.assertFalse(caps2["Binary Search"]["capped"])


class TestPhase1EloAndAnalyticsAndDB(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
        self.addAsyncCleanup(self.engine.dispose)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.SessionLocal = async_sessionmaker(bind=self.engine, class_=AsyncSession, expire_on_commit=False)

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def test_elo_calibration_and_duplicate_protection_and_fk(self):
        async with self.SessionLocal() as db:
            u1 = User(
                id="user-elo-1",
                name="Elo Tester",
                email="elo1@test.local",
                password_hash=hash_password("Secret123!"),
            )
            db.add(u1)
            await db.commit()

            # Expected probability sanity
            self.assertAlmostEqual(expected_probability(1200.0, 1200.0), 0.5, places=6)
            self.assertAlmostEqual(compute_new_rating(1200.0, 0.5, 1.0, k_factor=32.0), 1216.0, places=4)

            # Correct answer on Hard (1500) problem
            res1 = await EloCalibrationService.record_attempt_elo(
                db=db,
                user_id="user-elo-1",
                question_id="q-hard-1",
                observed_score=1.0,
                attempt_id="att-dup-check-1",
                topic_id="top-dp",
                difficulty="Hard",
            )
            await db.commit()
            self.assertFalse(res1["overall"]["duplicate_skipped"])
            self.assertGreater(res1["overall"]["new_rating"], DEFAULT_CANDIDATE_RATING)
            first_new_rating = res1["overall"]["new_rating"]

            # Duplicate attempt protection (same attempt_id)
            res_dup = await EloCalibrationService.record_attempt_elo(
                db=db,
                user_id="user-elo-1",
                question_id="q-hard-1",
                observed_score=0.0,
                attempt_id="att-dup-check-1",
                topic_id="top-dp",
                difficulty="Hard",
            )
            self.assertTrue(res_dup["overall"]["duplicate_skipped"])
            self.assertEqual(res_dup["overall"]["new_rating"], first_new_rating)

            # Incorrect answer lowers rating
            res2 = await EloCalibrationService.record_attempt_elo(
                db=db,
                user_id="user-elo-1",
                question_id="q-easy-1",
                observed_score=0.0,
                attempt_id="att-2",
                topic_id="top-dp",
                difficulty="Easy",
            )
            await db.commit()
            self.assertLess(res2["overall"]["new_rating"], first_new_rating)

            hist = (await db.execute(select(RatingHistory).where(RatingHistory.user_id == "user-elo-1"))).scalars().all()
            self.assertEqual(len(hist), 4)  # 2 attempts * (overall + topic scope)

            # FK / constraint check: missing user violates FK on CandidateRating if PRAGMA foreign_keys=ON or duplicate unique pair
            db.add(CandidateRating(user_id="user-elo-1", topic_id="top-dp", rating=1100.0))
            with self.assertRaises(IntegrityError):
                await db.commit()
            await db.rollback()

    async def test_sql_analytics_repeated_mistakes_and_time_benchmarks(self):
        async with self.SessionLocal() as db:
            now = datetime.now(timezone.utc)
            u = User(id="user-ana-1", name="Ana User", email="ana@test.local", password_hash=hash_password("Pass123!"))
            u_other = User(id="user-ana-2", name="Other User", email="ana2@test.local", password_hash=hash_password("Pass123!"))
            db.add_all([u, u_other])
            await db.flush()

            # Repeated mistakes: 4 DP transition errors (>=3), 2 edge_case (<3)
            for i in range(4):
                await SkillAnalyticsService.log_error_tags(
                    db=db,
                    user_id="user-ana-1",
                    attempt_id=f"a-dp-{i}",
                    question_id=f"q-dp-{i % 2}",
                    topic_id="Dynamic Programming",
                    tags=["Incorrect State Transition"],
                )
            # Adjust created_at for 2 older Arrays errors so date filtering separates them
            for i in range(2):
                db.add(
                    ErrorTag(
                        attempt_id=f"a-arr-{i}",
                        user_id="user-ana-1",
                        question_id=f"q-arr-{i}",
                        topic_id="Arrays",
                        tag=normalize_error_tag("Missing Edge Case"),
                        created_at=now - timedelta(days=20 + i),
                    )
                )

            # Time benchmarks: completed, outlier (>3600s), incomplete OA attempt, & negative OA duration excluded
            attempts_seed = [
                CandidateAttempt(user_id="user-ana-1", question_id="q1", topic="Arrays", topic_id="Arrays", difficulty="Easy", correct=True, time_taken=100.0, timestamp=now - timedelta(days=1)),
                CandidateAttempt(user_id="user-ana-1", question_id="q2", topic="Arrays", topic_id="Arrays", difficulty="Medium", correct=True, time_taken=200.0, timestamp=now - timedelta(days=1)),
                CandidateAttempt(user_id="user-ana-1", question_id="q3", topic="Dynamic Programming", topic_id="Dynamic Programming", difficulty="Hard", correct=False, time_taken=300.0, timestamp=now - timedelta(days=1)),
                CandidateAttempt(user_id="user-ana-1", question_id="q6", topic="Arrays", topic_id="Arrays", difficulty="Hard", correct=True, time_taken=5500.0, timestamp=now - timedelta(days=1)),  # outlier excluded (>3600s)
                # Baseline peer attempt (must not leak PII)
                CandidateAttempt(user_id="user-ana-2", question_id="q1", topic="Arrays", topic_id="Arrays", difficulty="Medium", correct=True, time_taken=400.0, timestamp=now - timedelta(days=1)),
            ]
            # Add an in_progress OA + negative-duration OA item (both excluded)
            incomp_oa = OAAttempt(id="oa-inc-1", user_id="user-ana-1", status="in_progress", deadline=now + timedelta(hours=1))
            done_oa = OAAttempt(id="oa-done-1", user_id="user-ana-1", status="submitted", deadline=now + timedelta(hours=1))
            db.add_all([incomp_oa, done_oa])
            await db.flush()
            db.add_all([
                OAQuestionResult(attempt_id="oa-inc-1", question_id="q7", section="coding", title="Incomplete", topic="Arrays", difficulty="Medium", time_spent_seconds=900),
                OAQuestionResult(attempt_id="oa-done-1", question_id="q8", section="coding", title="Neg", topic="Arrays", difficulty="Easy", time_spent_seconds=-20),
            ])
            db.add_all(attempts_seed)
            await db.commit()

            # Repeated mistakes threshold >= 3
            rep_3 = await SkillAnalyticsService.get_repeated_mistakes(db, "user-ana-1", min_occurrences=3)
            self.assertEqual(len(rep_3), 1)
            self.assertEqual(rep_3[0]["error_tag"], "incorrect state transition")
            self.assertEqual(rep_3[0]["occurrence_count"], 4)
            self.assertEqual(rep_3[0]["topic_id"], "Dynamic Programming")

            # Date filter excludes older Arrays errors
            rep_recent = await SkillAnalyticsService.get_repeated_mistakes(
                db, "user-ana-1", start_date=now - timedelta(days=10), min_occurrences=1
            )
            self.assertEqual([r["topic_id"] for r in rep_recent], ["Dynamic Programming"])

            # Time benchmarks (valid values for user-ana-1: 100, 200, 300 -> avg 200, median 200, min 100, max 300)
            bench = await SkillAnalyticsService.get_time_benchmarks(db, "user-ana-1")
            self.assertEqual(bench["completed_attempts_count"], 3)
            self.assertEqual(bench["average_time_seconds"], 200.0)
            self.assertEqual(bench["median_time_seconds"], 200.0)
            self.assertEqual(bench["min_time_seconds"], 100.0)
            self.assertEqual(bench["max_time_seconds"], 300.0)
            # Peer baseline aggregated anonymously without exposing user-ana-2 identity
            self.assertNotIn("user-ana-2", str(bench))
            self.assertGreater(bench["historical_baseline_seconds"], 0.0)

    async def test_mongo_migration_utility_dry_run_and_idempotency(self):
        from scripts.migrate_mongo_to_postgres import run_migration

        sample_user_id = "user-mig-1"
        async with self.SessionLocal() as db:
            db.add(User(id=sample_user_id, name="Mig User", email="mig@test.local", password_hash=hash_password("Pass123!")))
            await db.commit()

        class FakeCursor:
            def __init__(self, docs):
                self._docs = list(docs)
                self._idx = 0

            async def to_list(self, length=None):
                return list(self._docs)

            def __aiter__(self):
                self._idx = 0
                return self

            async def __anext__(self):
                if self._idx >= len(self._docs):
                    raise StopAsyncIteration
                item = self._docs[self._idx]
                self._idx += 1
                return item

        class FakeCollection:
            def __init__(self, docs):
                self._docs = docs

            def find(self, *args, **kwargs):
                return FakeCursor(self._docs)

        class FakeMongoDB:
            def __init__(self):
                self._cols = {
                    "assessments": [
                        {
                            "_id": "507f1f77bcf86cd799439011",
                            "user_id": sample_user_id,
                            "target_company": "Amazon",
                            "assessment_type": "mixed",
                            "question_ids": ["q1", "q2"],
                            "status": "completed",
                            "total_score": 85.0,
                        }
                    ],
                    "recommendations": [
                        {
                            "_id": "507f1f77bcf86cd799439012",
                            "user_id": sample_user_id,
                            "target_company": "Amazon",
                            "question_id": "q1",
                            "title": "Two Sum",
                            "topic": "Arrays",
                            "difficulty": "Easy",
                            "score": 0.91,
                            "reason": "Weakness in Arrays",
                            "status": "pending",
                        }
                    ],
                }

            async def command(self, *args, **kwargs):
                return {"ok": 1}

            def __getitem__(self, name):
                return FakeCollection(self._cols.get(name, []))

            def __getattr__(self, name):
                return self[name]

        class FakeMongoClient:
            def __init__(self, *args, **kwargs):
                self._db = FakeMongoDB()

            def __getitem__(self, name):
                return self._db

            def close(self):
                pass

        with (
            patch("scripts.migrate_mongo_to_postgres.AsyncIOMotorClient", FakeMongoClient),
            patch("scripts.migrate_mongo_to_postgres.AsyncSessionLocal", self.SessionLocal),
        ):
            # Dry run
            dry_summary = await run_migration(dry_run=True, batch_size=50)
            self.assertEqual(dry_summary["collections"]["assessments"]["migrated"], 1)
            self.assertEqual(dry_summary["collections"]["recommendations"]["migrated"], 1)

            async with self.SessionLocal() as db:
                count_after_dry = len((await db.execute(select(LegacyAssessment))).scalars().all())
                self.assertEqual(count_after_dry, 0)

            # First real run
            run1 = await run_migration(dry_run=False, batch_size=50)
            self.assertEqual(run1["collections"]["assessments"]["migrated"], 1)
            self.assertEqual(run1["collections"]["recommendations"]["migrated"], 1)
            self.assertEqual(run1["errors"], [])

            # Second run -> skips duplicates idempotently
            run2 = await run_migration(dry_run=False, batch_size=50)
            self.assertEqual(run2["collections"]["assessments"]["skipped_duplicates"], 1)
            self.assertEqual(run2["collections"]["recommendations"]["skipped_duplicates"], 1)
            self.assertEqual(run2["collections"]["assessments"]["migrated"], 0)


class TestPhase1AlembicAndLivePgVector(unittest.IsolatedAsyncioTestCase):
    def test_alembic_clean_db_upgrade_downgrade_cycle(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "alembic_clean.db"
            env = dict(os.environ)
            env["ALEMBIC_DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path.as_posix()}"

            res_up = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=str(BACKEND_DIR),
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res_up.returncode, 0, res_up.stdout + "\n" + res_up.stderr)

            res_down = subprocess.run(
                [sys.executable, "-m", "alembic", "downgrade", "-1"],
                cwd=str(BACKEND_DIR),
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res_down.returncode, 0, res_down.stdout + "\n" + res_down.stderr)

            res_reup = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=str(BACKEND_DIR),
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res_reup.returncode, 0, res_reup.stdout + "\n" + res_reup.stderr)

    async def test_live_postgres_pgvector_hnsw_similarity_and_explain(self):
        settings = get_settings()
        if not settings.database_url or "postgres" not in settings.database_url:
            self.skipTest("PostgreSQL DATABASE_URL not configured")

        pg_engine = create_async_engine(settings.async_database_url, echo=False)
        test_qid = f"phase1-vec-{uuid.uuid4().hex[:8]}"
        sample_vec = [0.0] * 384
        sample_vec[0] = 0.8
        sample_vec[1] = 0.6

        try:
            async with pg_engine.begin() as conn:
                # 1. Verify pgvector extension & HNSW index exist
                ext_res = await conn.execute(text("SELECT extname FROM pg_extension WHERE extname = 'vector'"))
                self.assertEqual(ext_res.scalar(), "vector")

                idx_res = await conn.execute(
                    text("SELECT indexdef FROM pg_indexes WHERE tablename = 'questions' AND indexname = 'ix_questions_embedding_hnsw'")
                )
                idx_def = idx_res.scalar() or ""
                self.assertIn("USING hnsw", idx_def)
                self.assertIn("vector_cosine_ops", idx_def)

                # 2. Insert synthetic vectorized question & run cosine similarity + EXPLAIN
                await conn.execute(
                    text(
                        "INSERT INTO questions (id, question_id, question_key, title, difficulty, embedding) "
                        "VALUES (:id, :qid, :qkey, :title, 'Medium', CAST(:emb AS vector))"
                    ),
                    {
                        "id": test_qid,
                        "qid": test_qid,
                        "qkey": test_qid,
                        "title": "Phase 1 Vector Sanity Graph Traversal",
                        "emb": "[" + ",".join(str(x) for x in sample_vec) + "]",
                    },
                )
                vec_str = "[" + ",".join(str(x) for x in sample_vec) + "]"
                sim_res = await conn.execute(
                    text(
                        "SELECT id, (embedding <=> CAST(:qvec AS vector)) AS dist "
                        "FROM questions WHERE embedding IS NOT NULL "
                        "ORDER BY embedding <=> CAST(:qvec AS vector) LIMIT 3"
                    ),
                    {"qvec": vec_str},
                )
                rows = sim_res.fetchall()
                self.assertGreaterEqual(len(rows), 1)
                self.assertEqual(rows[0][0], test_qid)
                self.assertAlmostEqual(float(rows[0][1]), 0.0, places=4)

                # Verify HNSW Index Scan plan with enable_seqscan=off
                await conn.execute(text("SET LOCAL enable_seqscan = off"))
                plan_res = await conn.execute(
                    text(
                        "EXPLAIN SELECT id FROM questions WHERE embedding IS NOT NULL "
                        "ORDER BY embedding <=> CAST(:qvec AS vector) LIMIT 3"
                    ),
                    {"qvec": vec_str},
                )
                plan_txt = "\n".join(r[0] for r in plan_res.fetchall())
                self.assertIn("ix_questions_embedding_hnsw", plan_txt)

                # Cleanup synthetic row inside same transaction before commit by deleting explicitly
                await conn.execute(text("DELETE FROM questions WHERE id = :id"), {"id": test_qid})
        finally:
            await pg_engine.dispose()


class TestPhase1APIsAndDownstreamIntegration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
        self.addAsyncCleanup(self.engine.dispose)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.SessionLocal = async_sessionmaker(bind=self.engine, class_=AsyncSession, expire_on_commit=False)

        async with self.SessionLocal() as db:
            now = datetime.now(timezone.utc)
            self.user_a = User(
                id="user-api-a",
                name="Candidate A",
                email="canda@test.local",
                password_hash=hash_password("Pass123!"),
            )
            self.user_b = User(
                id="user-api-b",
                name="Candidate B",
                email="candb@test.local",
                password_hash=hash_password("Pass123!"),
            )
            db.add_all([self.user_a, self.user_b])
            db.add_all([
                CandidateProfile(user_id="user-api-a", target_company="Amazon", bio="SDE-1"),
                CandidateProfile(user_id="user-api-b", target_company="Google", bio="SDE-1"),
            ])
            # Recursion weak (0.30, recent) -> caps Trees (raw 0.85, old 30d -> decayed ~0.61 -> capped at 0.45)
            db.add_all([
                SkillProfile(
                    user_id="user-api-a",
                    topic_id="recursion",
                    topic_name="Recursion",
                    category="DSA",
                    mastery_probability=0.30,
                    attempts=4,
                    decay_constant=90.0,
                    updated_at=now,
                ),
                SkillProfile(
                    user_id="user-api-a",
                    topic_id="trees",
                    topic_name="Trees",
                    category="DSA",
                    mastery_probability=0.85,
                    attempts=5,
                    decay_constant=90.0,
                    updated_at=now - timedelta(days=30),
                ),
                SkillProfile(
                    user_id="user-api-a",
                    topic_id="dynamic-programming",
                    topic_name="Dynamic Programming",
                    category="DSA",
                    mastery_probability=0.25,
                    attempts=3,
                    decay_constant=90.0,
                    updated_at=now - timedelta(days=10),
                ),
            ])
            # Company + Question rows
            db.add(Company(id="comp-amazon", company_id="amazon", name="Amazon"))
            for i in range(4):
                db.add(
                    Question(
                        id=f"q-rec-{i}",
                        question_id=f"q-rec-{i}",
                        question_key=f"q-rec-{i}",
                        title=f"Sample Problem {i}",
                        difficulty="Easy" if i == 0 else ("Medium" if i < 3 else "Hard"),
                        topics=["Trees" if i % 2 == 0 else "Dynamic Programming"],
                        companies=["Amazon"],
                        frequency_percent=85.0 - i * 10,
                        embedding=[0.5 if j == 0 else 0.0 for j in range(384)] if i == 0 else None,
                    )
                )
            for k in range(3):
                db.add(
                    ErrorTag(
                        attempt_id=f"seed-err-{k}",
                        user_id="user-api-a",
                        question_id="q-rec-1",
                        topic_id="dynamic-programming",
                        tag=normalize_error_tag("Incorrect Base Case"),
                        created_at=now - timedelta(hours=k + 1),
                    )
                )
            await ensure_default_prerequisites(db)
            await db.commit()

        self.active_user = self.user_a

        async def _override_get_db():
            async with self.SessionLocal() as session:
                try:
                    yield session
                    await session.commit()
                except Exception:
                    await session.rollback()
                    raise

        async def _override_get_current_user():
            return self.active_user

        app.dependency_overrides[get_db] = _override_get_db
        app.dependency_overrides[get_current_user] = _override_get_current_user

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.engine.dispose()

    async def test_skills_ratings_attempts_assessments_recommendations_and_auth(self):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Auth required check without override
            saved = app.dependency_overrides.pop(get_current_user)
            try:
                unauth = await client.get("/api/skills/profile")
                self.assertEqual(unauth.status_code, 401)
            finally:
                app.dependency_overrides[get_current_user] = saved

            # 2. Skill Profile + Decay + Prerequisite Cap
            prof_res = await client.get("/api/skills/profile")
            self.assertEqual(prof_res.status_code, 200, prof_res.text)
            pdata = prof_res.json()
            skills_by_name = {s["topic"]: s for s in pdata["skills"]}
            self.assertEqual(skills_by_name["Trees"]["raw_mastery_probability"], 0.85)
            self.assertLess(skills_by_name["Trees"]["effective_mastery"], 0.85)
            self.assertLessEqual(skills_by_name["Trees"]["prerequisite_adjusted_mastery"], 0.45)

            # 3. Weak topics + specific topic detail + repeated mistakes
            weak_res = await client.get("/api/skills/weak-topics")
            self.assertEqual(weak_res.status_code, 200)
            self.assertGreaterEqual(weak_res.json()["count"], 2)

            topic_res = await client.get("/api/skills/trees")
            self.assertEqual(topic_res.status_code, 200)
            self.assertEqual(topic_res.json()["skill"]["topic_id"], "trees")

            rep_res = await client.get("/api/skills/repeated-mistakes?min_occurrences=3")
            self.assertEqual(rep_res.status_code, 200)
            self.assertEqual(rep_res.json()["repeated_mistakes"][0]["error_tag"], "incorrect base case")

            # 4. Log attempt -> updates BKT + Elo + Time Benchmarks
            att_res = await client.post(
                "/api/attempts",
                json={
                    "question_id": "q-rec-0",
                    "company": "Amazon",
                    "topic": "Trees",
                    "difficulty": "Easy",
                    "correct": True,
                    "time_taken": 145.0,
                    "attempts": 1,
                },
            )
            self.assertEqual(att_res.status_code, 200, att_res.text)
            self.assertGreater(att_res.json()["elo_update"]["overall"]["new_rating"], DEFAULT_CANDIDATE_RATING)

            bench_res = await client.get("/api/skills/time-benchmarks")
            self.assertEqual(bench_res.status_code, 200)
            self.assertEqual(bench_res.json()["average_time_seconds"], 145.0)

            rat_res = await client.get("/api/ratings/profile")
            self.assertEqual(rat_res.status_code, 200)
            self.assertGreater(len(rat_res.json()["recent_history"]), 0)

            # 5. Start & Submit Legacy Assessment + verify ownership isolation
            start_asmt = await client.post("/api/assessments/start", json={"company_id": "Amazon", "question_count": 3})
            self.assertEqual(start_asmt.status_code, 200, start_asmt.text)
            asmt_id = start_asmt.json()["assessment"]["id"]
            self.assertGreater(len(start_asmt.json()["questions"]), 0)

            sub_asmt = await client.post(
                f"/api/assessments/{asmt_id}/submit",
                json={
                    "answers": [
                        {
                            "question_id": start_asmt.json()["questions"][0]["question_id"],
                            "topic": "Dynamic Programming",
                            "difficulty": "Medium",
                            "correct": False,
                            "time_spent_seconds": 210,
                        }
                    ]
                },
            )
            self.assertEqual(sub_asmt.status_code, 200, sub_asmt.text)
            self.assertEqual(sub_asmt.json()["status"], "submitted")

            # Candidate B cannot view Candidate A's assessment
            self.active_user = self.user_b
            forbidden_asmt = await client.get(f"/api/assessments/{asmt_id}")
            self.assertEqual(forbidden_asmt.status_code, 404)
            self.active_user = self.user_a

            # 6. Recommendations + OA Selector integration
            rec_res = await client.get("/api/recommendations")
            self.assertEqual(rec_res.status_code, 200, rec_res.text)
            recs = rec_res.json()
            self.assertGreater(len(recs), 0)
            self.assertIn("_id", recs[0])
            self.assertTrue(any("Dynamic Programming" in r["topic"] or "Trees" in r["topic"] for r in recs))

            async with self.SessionLocal() as db:
                oa_bundle = await OASelector.select_assessment_questions(
                    db=db,
                    user_id="user-api-a",
                    company_slug="amazon",
                    blueprint={"coding_count": 2, "aptitude_count": 2, "cs_mcq_count": 2},
                )
                self.assertEqual(len(oa_bundle["coding_problems"]), 2)

            # 7. Vector search endpoint (works via cosine fallback on SQLite & pgvector on Postgres)
            sim_res = await client.get("/api/questions/similar?query=trees+traversal&limit=2")
            self.assertEqual(sim_res.status_code, 200, sim_res.text)
            self.assertGreaterEqual(sim_res.json()["count"], 1)


if __name__ == "__main__":
    unittest.main()
