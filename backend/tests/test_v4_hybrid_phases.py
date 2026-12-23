import asyncio
import os
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import inspect, select, text

from app.config.settings import Settings
from app.database.postgres import AsyncSessionLocal, Base, engine
import app.models  # noqa: F401
from app.models.candidate import SkillProfile
from app.models.user import User


BACKEND_DIR = Path(__file__).resolve().parents[1]


class TestPhase1SafetyRails(unittest.IsolatedAsyncioTestCase):
    async def test_recommender_policy_flag_defaults_and_overrides(self):
        default_settings = Settings(_env_file=None)
        self.assertEqual(default_settings.resolved_recommender_policy, "baseline")

        for valid in ("baseline", "cold_start", "hybrid"):
            s = Settings(_env_file=None, recommender_policy=valid)
            self.assertEqual(s.resolved_recommender_policy, valid)

        invalid = Settings(_env_file=None, recommender_policy="unknown_mode")
        self.assertEqual(invalid.resolved_recommender_policy, "baseline")

    async def test_alembic_0004_upgrade_downgrade_upgrade_preserves_data(self):
        # Verify migration 0004 works cleanly on a clean SQLite database
        db_file = BACKEND_DIR / "_test_phase1_v4.db"
        if db_file.exists():
            db_file.unlink()
        env = dict(os.environ)
        env["ALEMBIC_DATABASE_URL"] = f"sqlite+aiosqlite:///{db_file.as_posix()}"
        env["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_file.as_posix()}"

        try:
            up_head = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=BACKEND_DIR,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(up_head.returncode, 0, up_head.stderr + up_head.stdout)

            # Downgrade cleanly to 0003 to simulate pre-0004 production schema
            down_0003 = subprocess.run(
                [sys.executable, "-m", "alembic", "downgrade", "0003_phase2_phase3_rec_plan"],
                cwd=BACKEND_DIR,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(down_0003.returncode, 0, down_0003.stderr + down_0003.stdout)

            import sqlite3

            con = sqlite3.connect(db_file)
            try:
                con.execute(
                    "INSERT INTO users (id, name, email, password_hash, graduation_year, branch) VALUES (?, ?, ?, ?, ?, ?)",
                    ("u-p1", "Phase1 User", "p1@example.com", "hash", 2025, "CSE"),
                )
                con.execute(
                    "INSERT INTO skill_profiles (id, user_id, topic_id, topic_name, category, self_rating, diagnostic_score, mastery_probability, decay_constant, attempts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    ("sp-p1", "u-p1", "arrays", "Arrays", "DSA", 3.0, 0.7, 0.68, 90.0, 4),
                )
                con.commit()
            finally:
                con.close()

            up_0004 = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=BACKEND_DIR,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(up_0004.returncode, 0, up_0004.stderr + up_0004.stdout)

            con = sqlite3.connect(db_file)
            try:
                row = con.execute(
                    "SELECT mastery_probability, bkt_mastery, proficiency FROM skill_profiles WHERE id='sp-p1'"
                ).fetchone()
                tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            finally:
                con.close()

            self.assertIsNotNone(row)
            self.assertAlmostEqual(row[0], 0.68, places=4)
            self.assertAlmostEqual(row[1], 0.68, places=4)
            self.assertAlmostEqual(row[2], 0.68, places=4)
            for expected_table in (
                "attempt_events",
                "feature_snapshots",
                "error_clusters",
                "user_error_stats",
                "model_registry",
            ):
                self.assertIn(expected_table, tables)

            down = subprocess.run(
                [sys.executable, "-m", "alembic", "downgrade", "-1"],
                cwd=BACKEND_DIR,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(down.returncode, 0, down.stderr + down.stdout)

            up_again = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=BACKEND_DIR,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(up_again.returncode, 0, up_again.stderr + up_again.stdout)
        finally:
            if db_file.exists():
                db_file.unlink()


class TestPhase2EventLogging(unittest.IsolatedAsyncioTestCase):
    async def test_event_logger_idempotency_backfill_and_rec_propensity(self):
        from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
        from app.models.company import Company
        from app.models.hybrid import AttemptEvent
        from app.models.oa import OAAttempt, OAQuestionResult
        from app.models.question import Question
        from app.models.skill_intelligence import CandidateAttempt, Recommendation
        from app.recommendation.service import generate_recommendations_bundle
        from app.services.hybrid.event_logger import record_attempt_event, sync_skill_bkt_fields
        from scripts.backfill_attempt_events import backfill_attempt_events

        engine_local = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine_local.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        SessionLocal = async_sessionmaker(engine_local, class_=AsyncSession, expire_on_commit=False)
        async with SessionLocal() as db:
            user = User(
                id="u-p2",
                name="Phase2 User",
                email="p2@example.com",
                password_hash="h",
                graduation_year=2025,
                branch="CSE",
            )
            sp = SkillProfile(
                id="sp-p2",
                user_id="u-p2",
                topic_id="arrays",
                topic_name="Arrays",
                category="DSA",
                mastery_probability=0.45,
                bkt_mastery=0.45,
                proficiency=0.45,
                attempts=2,
            )
            oa = OAAttempt(
                id="oa-p2",
                user_id="u-p2",
                company_id="amazon",
                company_name="Amazon",
                question_ids=["q-1"],
                status="submitted",
                deadline=datetime.now(timezone.utc) + timedelta(minutes=60),
            )
            qr = OAQuestionResult(
                id="oqr-p2",
                attempt_id="oa-p2",
                question_id="q-1",
                section="coding",
                title="Two Sum",
                topic="Arrays",
                difficulty="Easy",
                is_correct=True,
                partial_score=1.0,
                verdict="Accepted",
                time_spent_seconds=180,
            )
            ca = CandidateAttempt(
                id="ca-p2",
                user_id="u-p2",
                question_id="q-2",
                topic="Arrays",
                topic_id="arrays",
                difficulty="Medium",
                correct=False,
                time_taken=420,
                attempts=2,
                error_tags_list=["wrong_answer"],
            )
            comp = Company(
                id="amazon",
                company_id="amazon",
                name="Amazon",
                topic_profile={"Arrays": 0.6, "Graphs": 0.4},
            )
            q1 = Question(
                id="q-2",
                question_id="q-2",
                question_key="maximum-subarray",
                companies=["amazon"],
                topics=["Arrays"],
                difficulty="Medium",
                title="Maximum Subarray",
                frequency_percent=90.0,
                confidence=0.85,
                has_thirty_days=True,
            )
            q2 = Question(
                id="q-3",
                question_id="q-3",
                question_key="number-of-islands",
                companies=["amazon"],
                topics=["Graphs"],
                difficulty="Medium",
                title="Number of Islands",
                frequency_percent=85.0,
                confidence=0.8,
                has_three_months=True,
            )
            db.add_all([user, sp, oa, qr, ca, comp, q1, q2])
            await db.commit()

            # 1. sync_skill_bkt_fields updates bkt_mastery without clobbering blended proficiency when learned
            sp.proficiency = 0.71
            sync_skill_bkt_fields(sp, 0.55, update_proficiency_if_unlearned=False)
            self.assertAlmostEqual(sp.mastery_probability, 0.55)
            self.assertAlmostEqual(sp.bkt_mastery, 0.55)
            self.assertAlmostEqual(sp.proficiency, 0.71)

            # 2. record_attempt_event is idempotent on source_event_key
            ev1 = await record_attempt_event(
                db,
                user_id="u-p2",
                item_id="q-99",
                item_type="coding",
                source="recommended",
                score=1.0,
                source_event_key="rec:idem-1",
            )
            ev2 = await record_attempt_event(
                db,
                user_id="u-p2",
                item_id="q-99",
                item_type="coding",
                source="recommended",
                score=1.0,
                source_event_key="rec:idem-1",
            )
            self.assertEqual(ev1.id, ev2.id)
            await db.commit()

            # 3. Backfill idempotency & NULL preservation (expected_time_s unknown -> None)
            first_summary = await backfill_attempt_events(db, dry_run=False)
            self.assertEqual(first_summary["oa_inserted"], 1)
            self.assertEqual(first_summary["practice_inserted"], 1)

            second_summary = await backfill_attempt_events(db, dry_run=False)
            self.assertEqual(second_summary["oa_inserted"], 0)
            self.assertEqual(second_summary["practice_inserted"], 0)
            self.assertEqual(second_summary["skipped_existing"], 2)

            oa_ev = (
                await db.execute(select(AttemptEvent).where(AttemptEvent.source_event_key == "oa:oa-p2:oqr-p2"))
            ).scalars().first()
            self.assertIsNotNone(oa_ev)
            self.assertIsNone(oa_ev.expected_time_s)
            self.assertIsNone(oa_ev.hint_level)

            # 4. Persisted baseline recommendation logs propensity, policy & ts
            bundle = await generate_recommendations_bundle(
                db, user_id="u-p2", company_id="amazon", daily_minutes=60, persist=True, policy_override="baseline"
            )
            self.assertGreaterEqual(len(bundle["questions"]), 1)
            rec_rows = (await db.execute(select(Recommendation).where(Recommendation.user_id == "u-p2"))).scalars().all()
            self.assertGreaterEqual(len(rec_rows), 1)
            for r in rec_rows:
                self.assertIsNotNone(r.propensity)
                self.assertEqual(r.policy, "baseline")
                self.assertFalse(r.is_exploration)
                self.assertIsNotNone(r.ts)

        await engine_local.dispose()


class TestPhase3PointInTimeFeatures(unittest.IsolatedAsyncioTestCase):
    async def test_no_future_leakage_in_build_features_and_weakness_embedding(self):
        import app.services.hybrid  # ensures repo root on sys.path for `ml`
        from ml.recommend.features import FEATURE_COLUMNS, build_features, compute_weakness_embedding
        from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
        from app.models.company import Company
        from app.models.hybrid import AttemptEvent
        from app.models.interview import InterviewMessage, TechnicalInterview
        from app.models.question import Question
        import numpy as np

        engine_local = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine_local.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        SessionLocal = async_sessionmaker(engine_local, class_=AsyncSession, expire_on_commit=False)
        as_of = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)

        emb_target = [1.0] + [0.0] * 383
        emb_same = [0.8, 0.6] + [0.0] * 382
        emb_other = [0.0, 0.0, 1.0] + [0.0] * 381

        async with SessionLocal() as db:
            db.add(
                User(
                    id="u-p3",
                    name="Phase3 User",
                    email="p3@example.com",
                    password_hash="h",
                    graduation_year=2025,
                    branch="CSE",
                )
            )
            db.add(
                Company(
                    id="amazon",
                    company_id="amazon",
                    name="Amazon",
                    topic_profile={"Dynamic Programming": 0.7},
                )
            )
            db.add_all([
                Question(
                    id="q-target",
                    question_id="q-target",
                    question_key="coin-change",
                    companies=["amazon"],
                    topics=["Dynamic Programming"],
                    difficulty="Medium",
                    title="Coin Change",
                    frequency_percent=80.0,
                    confidence=0.9,
                    embedding=emb_target,
                ),
                Question(
                    id="q-past-fail",
                    question_id="q-past-fail",
                    question_key="house-robber",
                    companies=["amazon"],
                    topics=["Dynamic Programming"],
                    difficulty="Medium",
                    title="House Robber",
                    frequency_percent=70.0,
                    confidence=0.85,
                    embedding=emb_same,
                ),
                Question(
                    id="q-future",
                    question_id="q-future",
                    question_key="edit-distance",
                    companies=["amazon"],
                    topics=["Dynamic Programming"],
                    difficulty="Hard",
                    title="Edit Distance",
                    frequency_percent=75.0,
                    confidence=0.85,
                    embedding=emb_other,
                ),
            ])
            # Past events (< as_of): 1 solve 10 days ago, 1 fail 2 days ago
            db.add_all([
                AttemptEvent(
                    id="ev-past-1",
                    user_id="u-p3",
                    item_id="q-past-fail",
                    item_type="coding",
                    source="recommended",
                    topic_id="dynamic-programming",
                    difficulty="Medium",
                    verdict="Wrong Answer",
                    score=0.2,
                    time_s=2400.0,
                    expected_time_s=1800.0,
                    error_tags=["wrong_answer", "edge_case"],
                    ts=as_of - timedelta(days=2),
                    source_event_key="p3-1",
                ),
                AttemptEvent(
                    id="ev-past-2",
                    user_id="u-p3",
                    item_id="q-other-old",
                    item_type="coding",
                    source="oa",
                    topic_id="dynamic-programming",
                    difficulty="Easy",
                    verdict="Accepted",
                    score=1.0,
                    time_s=600.0,
                    expected_time_s=900.0,
                    error_tags=[],
                    ts=as_of - timedelta(days=10),
                    source_event_key="p3-2",
                ),
            ])
            await db.commit()

            feats_before = await build_features("u-p3", "q-target", as_of, db=db, company_id="amazon")

            # Verify weakness embedding points toward failed problem (emb_target vs emb_same has positive dot)
            self.assertGreater(feats_before["weakness_emb_sim"], 0.0)
            self.assertEqual(set(feats_before.keys()), set(FEATURE_COLUMNS))

            # Inject boundary (ts == as_of) and future (ts > as_of) events + future interview turn
            db.add_all([
                AttemptEvent(
                    id="ev-eq",
                    user_id="u-p3",
                    item_id="q-target",
                    item_type="coding",
                    source="recommended",
                    topic_id="dynamic-programming",
                    difficulty="Medium",
                    verdict="Accepted",
                    score=1.0,
                    time_s=100.0,
                    expected_time_s=1800.0,
                    error_tags=[],
                    ts=as_of,
                    source_event_key="p3-eq",
                ),
                AttemptEvent(
                    id="ev-future",
                    user_id="u-p3",
                    item_id="q-future",
                    item_type="coding",
                    source="oa",
                    topic_id="dynamic-programming",
                    difficulty="Hard",
                    verdict="Time Limit Exceeded",
                    score=0.0,
                    time_s=3600.0,
                    expected_time_s=1800.0,
                    error_tags=["tle", "dp_state"],
                    ts=as_of + timedelta(hours=3),
                    source_event_key="p3-fut",
                ),
                TechnicalInterview(
                    id="iv-p3",
                    user_id="u-p3",
                    company_id="amazon",
                    company_name="Amazon",
                    round_type="technical_1",
                    status="completed",
                    deadline=as_of + timedelta(minutes=30),
                ),
                InterviewMessage(
                    id="im-p3-fut",
                    interview_id="iv-p3",
                    turn_index=1,
                    sender="candidate",
                    state="CONCEPT_Q",
                    content="future answer",
                    evaluation={"coverage": 0.99, "missing": ["future_gap"]},
                    created_at=as_of + timedelta(minutes=30),
                ),
            ])
            await db.commit()

            feats_after = await build_features("u-p3", "q-target", as_of, db=db, company_id="amazon")
            # STRICT LEAKAGE CHECK: every single feature must be bit-identical
            self.assertEqual(feats_before, feats_after)
            self.assertEqual(feats_after["seen_before"], 0.0)

            # Moving `as_of` forward past the events SHOULD reflect seen_before and updated attempts
            feats_later = await build_features("u-p3", "q-target", as_of + timedelta(days=1), db=db, company_id="amazon")
            self.assertEqual(feats_later["seen_before"], 1.0)
            self.assertGreater(feats_later["topic_attempts_count"], feats_before["topic_attempts_count"])

            # Pure weakness embedding sign check: solving flips contribution negative
            w_solve = compute_weakness_embedding(
                [{"item_id": "q-past-fail", "ts": as_of - timedelta(days=1), "score": 1.0}],
                {"q-past-fail": emb_same},
                as_of=as_of,
            )
            self.assertIsNotNone(w_solve)
            self.assertLess(float(np.dot(w_solve, np.asarray(emb_target))), 0.0)

        await engine_local.dispose()


class TestPhase4ClustersAndPSolve(unittest.IsolatedAsyncioTestCase):
    async def test_error_clusters_insufficient_guard_and_calibrated_p_solve(self):
        import shutil
        import tempfile
        import numpy as np
        import app.services.hybrid
        from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
        from app.models.hybrid import AttemptEvent, ErrorCluster, ModelRegistryEntry, UserErrorStat
        from ml.recommend.error_clusters import build_point_in_time_snapshots, refresh_error_clusters_in_db
        from ml.recommend.train_p_solve import register_model_in_db, train_calibrated_p_solve

        # 1. Insufficient real data refuses to fabricate a model
        tiny_res = train_calibrated_p_solve(
            [{"user_id": "u1", "as_of": datetime.now(timezone.utc), "features": {}, "label_solved": 1}] * 15,
            min_training_rows=120,
        )
        self.assertEqual(tiny_res["status"], "skipped_insufficient_data")
        self.assertEqual(tiny_res["recommended_policy"], "cold_start")

        # 2. Error clustering + user_error_stats in DB
        engine_local = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine_local.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        SessionLocal = async_sessionmaker(engine_local, class_=AsyncSession, expire_on_commit=False)
        base_ts = datetime(2026, 6, 1, 10, 0, 0, tzinfo=timezone.utc)
        rng = np.random.default_rng(42)

        tmp_dir = Path(tempfile.mkdtemp(prefix="p4_art_"))
        try:
            async with SessionLocal() as db:
                # 6 synthetic users x 28 chronological events for clean unit test of training pipeline
                events_raw: list[dict] = []
                for u_idx in range(6):
                    uid = f"u-p4-{u_idx}"
                    db.add(User(id=uid, name=uid, email=f"{uid}@example.com", password_hash="h", graduation_year=2025, branch="CSE"))
                    ability = 0.25 + 0.12 * u_idx
                    for s_idx in range(28):
                        ts_ev = base_ts + timedelta(hours=u_idx * 30 + s_idx * 6)
                        diff = ["Easy", "Medium", "Hard"][s_idx % 3]
                        topic = ["Arrays", "Graphs", "Dynamic Programming"][s_idx % 3]
                        p_true = min(0.95, max(0.05, ability + (0.25 if diff == "Easy" else (-0.2 if diff == "Hard" else 0.0))))
                        solved = bool(rng.random() < p_true)
                        err_tags = [] if solved else (["tle", "complexity"] if s_idx % 2 == 0 else ["edge_case", "wrong_answer"])
                        ev_dict = {
                            "user_id": uid,
                            "item_id": f"q-{topic[:3].lower()}-{s_idx % 5}",
                            "item_type": "coding",
                            "topic_id": topic.lower().replace(" ", "-"),
                            "difficulty": diff,
                            "verdict": "Accepted" if solved else ("Time Limit Exceeded" if "tle" in err_tags else "Wrong Answer"),
                            "score": 1.0 if solved else 0.15,
                            "time_s": 700.0 if solved else 2400.0,
                            "expected_time_s": 1800.0,
                            "error_tags": err_tags,
                            "source": "recommended",
                            "ts": ts_ev,
                        }
                        events_raw.append(ev_dict)
                        db.add(
                            AttemptEvent(
                                id=f"ev-{u_idx}-{s_idx}",
                                user_id=uid,
                                item_id=ev_dict["item_id"],
                                item_type="coding",
                                verdict=ev_dict["verdict"],
                                score=ev_dict["score"],
                                time_s=ev_dict["time_s"],
                                expected_time_s=ev_dict["expected_time_s"],
                                error_tags=err_tags,
                                source="recommended",
                                topic_id=ev_dict["topic_id"],
                                difficulty=diff,
                                ts=ts_ev,
                                source_event_key=f"p4-{u_idx}-{s_idx}",
                            )
                        )
                await db.commit()

                ec_res = await refresh_error_clusters_in_db(db, n_clusters=4, model_version="ec-test-v1")
                self.assertEqual(ec_res["status"], "ok")
                clusters = (await db.execute(select(ErrorCluster))).scalars().all()
                ustats = (await db.execute(select(UserErrorStat))).scalars().all()
                self.assertEqual(len(clusters), 4)
                self.assertGreater(len(ustats), 0)

                centroids = [c.centroid for c in clusters]
                snapshots = build_point_in_time_snapshots(events_raw, items_by_id={}, centroids=centroids, source="test")
                self.assertEqual(len(snapshots), 168)

                train_res = train_calibrated_p_solve(
                    snapshots,
                    min_training_rows=100,
                    artifacts_dir=tmp_dir,
                    source_tag="test",
                )
                self.assertEqual(train_res["status"], "ok", train_res)
                self.assertEqual(train_res["split"]["train_val_user_overlap"], 0)
                self.assertTrue(Path(train_res["artifact_path"]).exists())
                self.assertIn("val_auc", train_res["metrics"])
                self.assertIn("val_log_loss", train_res["metrics"])
                self.assertIsNotNone(train_res["mlflow_run_id"])

                reg_entry = await register_model_in_db(db, train_res, activate=True)
                self.assertIsNotNone(reg_entry)
                rows = (await db.execute(select(ModelRegistryEntry).where(ModelRegistryEntry.is_active.is_(True)))).scalars().all()
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0].version, train_res["version"])
        finally:
            await engine_local.dispose()
            shutil.rmtree(tmp_dir, ignore_errors=True)


class TestPhase5Simulator(unittest.TestCase):
    def test_fixed_config_simulation_runs_all_7_policies_and_labels_simulation(self):
        import shutil
        import tempfile
        import app.services.hybrid
        from ml.simulator.run import compare_policies_in_simulation, load_simulator_config

        cfg = load_simulator_config()
        # Use smaller cohort inside unit test for speed while preserving all 7 policies
        test_cfg = dict(cfg)
        test_cfg["learners"] = {
            **(cfg.get("learners") or {}),
            "n_bootstrap_learners": 12,
            "n_eval_learners": 8,
            "steps_per_learner": 16,
        }
        tmp_dir = Path(tempfile.mkdtemp(prefix="p5_sim_"))
        try:
            report = compare_policies_in_simulation(test_cfg, artifacts_dir=tmp_dir)
            self.assertEqual(report["label"], "simulation")
            expected_policies = {
                "random",
                "weakest_topic_first",
                "company_frequency_first",
                "difficulty_ladder",
                "bkt_linear_baseline",
                "ml_without_bkt",
                "hybrid_ranker",
            }
            self.assertEqual(set(report["policies"].keys()), expected_policies)
            for pol, metrics in report["policies"].items():
                self.assertEqual(metrics["label"], "simulation", f"{pol} missing simulation label")
                self.assertIsInstance(metrics["mean_gain_per_hour"], float)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


class TestPhase6GainHeadRankerAndProficiency(unittest.IsolatedAsyncioTestCase):
    async def test_gain_head_shap_reasons_prof_t_blend_and_hybrid_ranker(self):
        import shutil
        import tempfile
        import numpy as np
        import app.services.hybrid
        from unittest.mock import patch
        from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
        from app.config.settings import get_settings
        from app.models.company import Company
        from app.models.hybrid import AttemptEvent
        from app.models.question import Question
        from app.models.skill_intelligence import Recommendation
        from app.recommendation.service import generate_recommendations_bundle
        from app.services.hybrid.recommender import LearningGainRecommender, compute_topic_proficiency
        from app.services.skill_model.profile_service import SkillIntelligenceService
        from ml.recommend.error_clusters import build_point_in_time_snapshots
        from ml.recommend.train_gain import generate_shap_reasons, train_gain_regressor
        from ml.recommend.train_p_solve import register_model_in_db, train_calibrated_p_solve

        # 1. Exact alpha_u = min(1, n / 20) blend verification
        p0, a0 = compute_topic_proficiency(0.40, 0, [0.90, 0.90])
        self.assertAlmostEqual(a0, 0.0, places=4)
        self.assertAlmostEqual(p0, 0.40, places=4)

        p10, a10 = compute_topic_proficiency(0.40, 10, [0.80, 0.80])
        self.assertAlmostEqual(a10, 0.5, places=4)
        self.assertAlmostEqual(p10, 0.60, places=4)

        p25, a25 = compute_topic_proficiency(0.40, 25, [0.82, 0.78])
        self.assertAlmostEqual(a25, 1.0, places=4)
        self.assertAlmostEqual(p25, 0.80, places=4)

        # 2. Gain head insufficient guard
        tiny_gain = train_gain_regressor([], min_training_rows=80)
        self.assertEqual(tiny_gain["status"], "skipped_insufficient_data")

        # 3. Build synthetic snapshots, train p_solve + gain, test SHAP & LearningGainRecommender + fallbacks
        tmp_dir = Path(tempfile.mkdtemp(prefix="p6_art_"))
        engine_local = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine_local.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        SessionLocal = async_sessionmaker(engine_local, class_=AsyncSession, expire_on_commit=False)

        base_ts = datetime(2026, 6, 1, 9, 0, 0, tzinfo=timezone.utc)
        rng = np.random.default_rng(7)
        try:
            async with SessionLocal() as db:
                events_raw: list[dict] = []
                for u_idx in range(6):
                    uid = f"u-p6-{u_idx}"
                    db.add(User(id=uid, name=uid, email=f"{uid}@example.com", password_hash="h", graduation_year=2025, branch="CSE"))
                    for s_idx in range(28):
                        ts_ev = base_ts + timedelta(hours=u_idx * 40 + s_idx * 6)
                        topic = ["arrays", "graphs", "dynamic-programming"][s_idx % 3]
                        diff = ["Easy", "Medium", "Hard"][s_idx % 3]
                        sc = 1.0 if (u_idx + s_idx) % 2 == 0 else 0.15
                        events_raw.append({
                            "user_id": uid,
                            "item_id": f"q-p6-{topic}-{s_idx % 4}",
                            "item_type": "coding",
                            "topic_id": topic,
                            "difficulty": diff,
                            "verdict": "Accepted" if sc >= 0.7 else "Wrong Answer",
                            "score": sc,
                            "time_s": 800.0 if sc >= 0.7 else 2200.0,
                            "expected_time_s": 1800.0,
                            "error_tags": [] if sc >= 0.7 else ["wrong_answer"],
                            "propensity": 0.25 if s_idx % 5 == 0 else 0.85,
                            "ts": ts_ev,
                        })

                db.add(Company(id="amazon", company_id="amazon", name="Amazon", topic_profile={"Arrays": 0.4, "Graphs": 0.35, "Dynamic Programming": 0.25}))
                topics_cycle = ["Arrays", "Graphs", "Dynamic Programming"]
                diffs_cycle = ["Easy", "Medium", "Hard"]
                for i in range(18):
                    t_name = topics_cycle[i % 3]
                    d_name = diffs_cycle[(i // 3) % 3]
                    emb = [0.0] * 384
                    emb[i % 3] = 1.0
                    db.add(
                        Question(
                            id=f"q-p6-{i}",
                            question_id=f"q-p6-{i}",
                            question_key=f"p6-prob-{i}",
                            companies=["amazon"],
                            topics=[t_name],
                            difficulty=d_name,
                            title=f"{t_name} Problem {i}",
                            frequency_percent=85.0 - i,
                            confidence=0.9,
                            embedding=emb,
                        )
                    )
                # Give user 0 past events (22 attempts in Arrays so alpha_u = 1.0)
                for k in range(22):
                    db.add(
                        AttemptEvent(
                            id=f"u0-ev-{k}",
                            user_id="u-p6-0",
                            item_id=f"q-p6-old-{k}",
                            item_type="coding",
                            source="recommended",
                            topic_id="arrays",
                            difficulty="Easy",
                            verdict="Accepted" if k % 3 != 0 else "Wrong Answer",
                            score=1.0 if k % 3 != 0 else 0.1,
                            time_s=700.0,
                            expected_time_s=900.0,
                            error_tags=[] if k % 3 != 0 else ["edge_case"],
                            ts=base_ts + timedelta(hours=k),
                            source_event_key=f"u0-k-{k}",
                        )
                    )
                db.add(
                    SkillProfile(
                        id="sp-p6-arr",
                        user_id="u-p6-0",
                        topic_id="arrays",
                        topic_name="Arrays",
                        category="DSA",
                        mastery_probability=0.42,
                        bkt_mastery=0.42,
                        proficiency=0.42,
                        attempts=22,
                    )
                )
                await db.commit()

                # Fallback check: hybrid with NO registered model falls back cleanly to cold_start
                cs_fallback_bundle = await generate_recommendations_bundle(
                    db, user_id="u-p6-0", company_id="amazon", daily_minutes=180, limit=10, persist=True, policy_override="hybrid"
                )
                self.assertEqual(cs_fallback_bundle["summary"]["policy"], "cold_start")
                self.assertIsNotNone(cs_fallback_bundle["summary"].get("fallback"))
                self.assertGreaterEqual(len(cs_fallback_bundle["questions"]), 3)
                self.assertGreaterEqual(cs_fallback_bundle["summary"]["exploration_count"], 1)

                # Train p_solve & gain models from snapshots & register in DB
                snaps = build_point_in_time_snapshots(events_raw, items_by_id={}, source="test")
                p_res = train_calibrated_p_solve(snaps, min_training_rows=80, artifacts_dir=tmp_dir, source_tag="p6")
                g_res = train_gain_regressor(snaps, min_training_rows=60, artifacts_dir=tmp_dir, source_tag="p6")
                self.assertEqual(p_res["status"], "ok")
                self.assertEqual(g_res["status"], "ok")
                await register_model_in_db(db, p_res, activate=True)
                await register_model_in_db(db, g_res, activate=True)

                # Verify SHAP template reasons directly on trained regressor
                import pickle
                with open(g_res["artifact_path"], "rb") as f:
                    g_bundle = pickle.load(f)
                shap_r = generate_shap_reasons([snaps[0]["features"]], tree_model=g_bundle.model, feature_names=g_bundle.feature_names, top_k=3)
                self.assertEqual(len(shap_r), 1)
                self.assertGreaterEqual(len(shap_r[0]), 2)

                # Hybrid ranker with registered models active
                hyb_bundle = await generate_recommendations_bundle(
                    db, user_id="u-p6-0", company_id="amazon", daily_minutes=210, limit=10, persist=True, policy_override="hybrid"
                )
                self.assertEqual(hyb_bundle["summary"]["policy"], "ranker")
                self.assertIsNotNone(hyb_bundle["summary"]["model_version"])
                self.assertGreaterEqual(sum(1 for q in hyb_bundle["questions"] if q.get("is_exploration")), 1)
                for q in hyb_bundle["questions"]:
                    self.assertIsNotNone(q.get("p_solve"))
                    self.assertIsNotNone(q.get("gain_pred"))
                    self.assertIsNotNone(q.get("propensity"))
                    self.assertGreaterEqual(len(q.get("reasons") or []), 1)

                # Verify persisted SkillProfile kept raw bkt_mastery=0.42 AND updated proficiency (`prof_t`),
                # and SkillIntelligenceService reads `prof_t` when policy != baseline
                sp_refreshed = (await db.execute(select(SkillProfile).where(SkillProfile.id == "sp-p6-arr"))).scalars().first()
                self.assertAlmostEqual(sp_refreshed.bkt_mastery, 0.42, places=4)
                self.assertIsNotNone(sp_refreshed.proficiency)

                with patch.object(get_settings(), "recommender_policy", "hybrid"):
                    skill_prof = await SkillIntelligenceService.get_enhanced_skill_profile(db, "u-p6-0")
                    from app.services.personalization.engine import personalize
                    pers_bundle = await personalize(db, user="u-p6-0", company="amazon", daily_minutes=180, limit=10, persist=False)
                self.assertEqual(pers_bundle["summary"]["policy"], "ranker")
                self.assertEqual(pers_bundle["questions"][0]["policy"], "ranker")
                arr_row = next(s for s in skill_prof["skills"] if s["topic_id"] == "arrays")
                self.assertAlmostEqual(arr_row["bkt_mastery"], 0.42, places=4)
                self.assertIn("proficiency", arr_row)
                self.assertEqual(arr_row["alpha_u"], 1.0)

        finally:
            await engine_local.dispose()
            shutil.rmtree(tmp_dir, ignore_errors=True)


class TestPhase8EvaluationSuite(unittest.TestCase):
    def test_evaluation_metrics_ips_dr_bootstrap_and_ablations(self):
        import shutil
        import tempfile
        import app.services.hybrid
        from ml.evaluation.offline_eval import (
            bootstrap_confidence_interval,
            compute_ndcg_at_k,
            ips_and_doubly_robust_value,
            run_full_offline_evaluation,
        )
        from ml.simulator.run import load_simulator_config

        # 1. Exact nDCG, IPS/DR & bootstrap sanity
        self.assertAlmostEqual(compute_ndcg_at_k([0.5, 0.3, 0.1], k=3), 1.0, places=4)
        self.assertLess(compute_ndcg_at_k([0.1, 0.3, 0.5], k=3), 1.0)
        ope = ips_and_doubly_robust_value([1.0, 0.0], [0.5, 0.5], [0.8, 0.2])
        self.assertAlmostEqual(ope["ips_value"], 1.0, places=4)
        self.assertAlmostEqual(ope["doubly_robust_value"], 0.5, places=4)
        ci = bootstrap_confidence_interval([0.1, 0.2, 0.3, 0.4])
        self.assertLessEqual(ci["ci_low"], ci["mean"])
        self.assertGreaterEqual(ci["ci_high"], ci["mean"])

        # 2. Full Phase 8 offline evaluation pipeline on simulator cohort
        tmp_dir = Path(tempfile.mkdtemp(prefix="p8_eval_"))
        tmp_cfg_path = tmp_dir / "sim_test.yaml"
        cfg = load_simulator_config()
        cfg["learners"] = {
            **(cfg.get("learners") or {}),
            "n_bootstrap_learners": 12,
            "n_eval_learners": 8,
            "steps_per_learner": 16,
        }
        import yaml
        tmp_cfg_path.write_text(yaml.safe_dump(cfg), encoding="utf-8")

        try:
            report = run_full_offline_evaluation(tmp_cfg_path, artifacts_dir=tmp_dir)
            self.assertEqual(report["label"], "simulation")
            self.assertIn("bkt_only", report["next_attempt_comparison"])
            self.assertIn("ml_only_no_bkt", report["next_attempt_comparison"])
            self.assertIn("hybrid", report["next_attempt_comparison"])
            self.assertIn("ips_value", report["off_policy_exploration_estimates"])
            self.assertIn("doubly_robust_value", report["off_policy_exploration_estimates"])
            self.assertEqual(len(report["simulation_policy_gain_per_hour"]), 7)
            for ab_name in (
                "full_hybrid",
                "minus_bkt_feature",
                "minus_mistake_clusters",
                "minus_gain_head",
                "minus_exploration",
                "minus_embeddings",
                "minus_decay",
            ):
                self.assertIn(ab_name, report["ablations"])
                self.assertEqual(report["ablations"][ab_name]["label"], "simulation")
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
