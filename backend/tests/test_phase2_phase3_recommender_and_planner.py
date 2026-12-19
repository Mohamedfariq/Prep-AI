"""
Phase 2 & Phase 3 Automated Test Suite (Modules 9, 10, & 18)
Tests:
- Phase 2: Candidate exclusion (solved & duplicates), 6-factor scoring, Elo difficulty fit,
  pgvector/metadata MMR diversity, greedy knapsack daily budget enforcement, deterministic reasons,
  YAML config + personalize(user, company), all 7 ablation configurations, and cold-start behavior.
- Phase 3: Readiness Ready(c) calculation, exact weekly hour normalization, 1.3x stalled-topic boosting,
  strong-topic (>0.85) time lending with min share preservation, immutable plan versioning,
  version-diff accuracy, mock & weekly regeneration triggers, task toggles, and candidate ownership/401/404.
"""

from datetime import datetime, timedelta, timezone
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database.postgres import Base, get_db
from app.main import app
from app.models.candidate import CandidateProfile, SkillProfile
from app.models.company import Company
from app.models.oa import OAAttempt, OAQuestionResult
from app.models.planner import PreparationPlan
from app.models.question import Question
from app.models.skill_intelligence import CandidateAttempt, CandidateRating, ErrorTag
from app.models.user import User
from app.recommendation.service import (
    generate_recommendations_bundle,
    greedy_knapsack_select,
    mmr_rerank,
)
from app.routers.dependencies import get_current_user
from app.services.personalization.ablation import run_ablation_comparison
from app.services.personalization.config_loader import (
    get_ablation_modes,
    load_personalization_config,
)
from app.services.personalization.engine import personalize
from app.services.planner.service import (
    PreparationPlanService,
    allocate_weekly_topics,
    compute_company_readiness,
)
from app.services.skill_model.prerequisite_graph import ensure_default_prerequisites
from app.utils.security import hash_password


BACKEND_DIR = Path(__file__).resolve().parents[1]


class TestPhase2And3UnitLogic(unittest.TestCase):
    def test_yaml_config_and_ablation_modes_present(self):
        cfg = load_personalization_config()
        self.assertIn("recommendation", cfg)
        self.assertIn("planner", cfg)
        self.assertIn("ablation", cfg)
        modes = get_ablation_modes()
        for req_mode in (
            "full",
            "no_company_relevance",
            "no_skill_gap",
            "no_difficulty_fit",
            "no_frequency_recency",
            "no_mmr",
            "simple_baseline",
        ):
            self.assertIn(req_mode, modes)

    def test_mmr_improves_diversity_using_embeddings_and_metadata(self):
        # First 2 questions share nearly identical embeddings + same topic; 3rd is distinct topic/vector
        v_dup1 = [1.0, 0.0, 0.0] + [0.0] * 381
        v_dup2 = [0.99, 0.14, 0.0] + [0.0] * 381
        v_other = [0.0, 0.0, 1.0] + [0.0] * 381

        items = [
            {"question_id": "q1", "score": 0.90, "difficulty": "Medium", "_topics_all": ["Arrays"], "_companies_all": ["amazon"], "_embedding": v_dup1},
            {"question_id": "q2", "score": 0.89, "difficulty": "Medium", "_topics_all": ["Arrays"], "_companies_all": ["amazon"], "_embedding": v_dup2},
            {"question_id": "q3", "score": 0.85, "difficulty": "Medium", "_topics_all": ["Graphs"], "_companies_all": ["amazon"], "_embedding": v_other},
        ]
        # Without MMR top-2 picks q1 & q2 (duplicate Arrays); with MMR (lambda=0.55) picks q1 & q3!
        picked = mmr_rerank(items, limit=2, lambda_mult=0.55)
        self.assertEqual([x["question_id"] for x in picked], ["q1", "q3"])

    def test_greedy_knapsack_respects_daily_budget(self):
        ranked = [
            {"question_id": "q1", "score": 0.95, "estimated_minutes": 50},
            {"question_id": "q2", "score": 0.88, "estimated_minutes": 30},
            {"question_id": "q3", "score": 0.82, "estimated_minutes": 15},
            {"question_id": "q4", "score": 0.80, "estimated_minutes": 15},
        ]
        chosen, total_mins = greedy_knapsack_select(ranked, daily_budget_minutes=45, max_items=5)
        self.assertLessEqual(total_mins, 45)
        self.assertGreater(len(chosen), 0)
        self.assertEqual(sum(x["estimated_minutes"] for x in chosen), total_mins)

    def test_readiness_formula_stalled_boost_and_strong_lending(self):
        # Exact readiness check: 0.5*0.90 + 0.5*0.40 = 0.65 -> 65.0
        skills = [
            {"topic": "Arrays", "topic_id": "arrays", "prerequisite_adjusted_mastery": 0.90},
            {"topic": "Graphs", "topic_id": "graphs", "prerequisite_adjusted_mastery": 0.40},
        ]
        res = compute_company_readiness(
            company_weights={"Arrays": 0.5, "Graphs": 0.5},
            skill_items=skills,
            stalled_topic_ids={"graphs"},
            strong_threshold=0.85,
            weak_threshold=0.55,
        )
        self.assertAlmostEqual(res["readiness_score"], 65.0, places=2)
        self.assertEqual(res["strong_topics"], ["Arrays"])
        self.assertEqual(res["stalled_topics"], ["Graphs"])

        # Stalled topic vs non-stalled comparison & exact weekly budget sum
        planner_cfg = load_personalization_config()["planner"]
        alloc_stalled = allocate_weekly_topics(res["contributions"], weekly_budget_hours=12.0, planner_cfg=planner_cfg)
        self.assertAlmostEqual(sum(a["allocated_hours"] for a in alloc_stalled), 12.0, places=2)

        by_topic = {a["topic"]: a for a in alloc_stalled}
        # Strong topic Arrays (>0.85) lent hours (<0 delta) while keeping min practice > 0
        self.assertLess(by_topic["Arrays"]["borrowed_delta_hours"], 0.0)
        self.assertGreater(by_topic["Arrays"]["allocated_hours"], 0.0)
        self.assertGreater(by_topic["Graphs"]["borrowed_delta_hours"], 0.0)
        self.assertTrue(by_topic["Graphs"]["stalled_boosted"])

        # Same contributions WITHOUT stalled flag -> Graphs should receive <= hours than when boosted
        un_stalled = compute_company_readiness({"Arrays": 0.5, "Graphs": 0.5}, skills, stalled_topic_ids=set())
        alloc_normal = allocate_weekly_topics(un_stalled["contributions"], weekly_budget_hours=12.0, planner_cfg=planner_cfg)
        normal_graphs = {a["topic"]: a for a in alloc_normal}["Graphs"]["allocated_hours"]
        # With only 1 needy topic both normalize to same surplus; add 3rd weak topic so 1.3x shifts relative share!
        skills_3 = [
            {"topic": "Arrays", "topic_id": "arrays", "prerequisite_adjusted_mastery": 0.90},
            {"topic": "Graphs", "topic_id": "graphs", "prerequisite_adjusted_mastery": 0.40},
            {"topic": "Dynamic Programming", "topic_id": "dp", "prerequisite_adjusted_mastery": 0.40},
        ]
        r3_stalled = compute_company_readiness({"Arrays": 0.4, "Graphs": 0.3, "Dynamic Programming": 0.3}, skills_3, stalled_topic_ids={"graphs"})
        r3_plain = compute_company_readiness({"Arrays": 0.4, "Graphs": 0.3, "Dynamic Programming": 0.3}, skills_3, stalled_topic_ids=set())
        a3_stalled = {a["topic"]: a for a in allocate_weekly_topics(r3_stalled["contributions"], 12.0, planner_cfg)}
        a3_plain = {a["topic"]: a for a in allocate_weekly_topics(r3_plain["contributions"], 12.0, planner_cfg)}
        self.assertGreater(a3_stalled["Graphs"]["allocated_hours"], a3_plain["Graphs"]["allocated_hours"])
        self.assertGreater(normal_graphs, 0.0)


class TestPhase2And3EndToEndDBAndAPIs(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
        self.addAsyncCleanup(self.engine.dispose)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.SessionLocal = async_sessionmaker(bind=self.engine, class_=AsyncSession, expire_on_commit=False)

        async with self.SessionLocal() as db:
            now = datetime.now(timezone.utc)
            self.user_a = User(id="p23-user-a", name="Alice", email="alice@p23.local", password_hash=hash_password("Pass123!"))
            self.user_b = User(id="p23-user-b", name="Bob", email="bob@p23.local", password_hash=hash_password("Pass123!"))
            self.cold_user = User(id="p23-user-cold", name="Cold Start", email="cold@p23.local", password_hash=hash_password("Pass123!"))
            db.add_all([self.user_a, self.user_b, self.cold_user])
            db.add_all([
                CandidateProfile(user_id="p23-user-a", target_company="Amazon", daily_study_minutes=60, weekly_study_hours=12.0),
                CandidateProfile(user_id="p23-user-b", target_company="Google", daily_study_minutes=45, weekly_study_hours=8.0),
                CandidateProfile(user_id="p23-user-cold", target_company="Amazon", daily_study_minutes=60, weekly_study_hours=10.0),
            ])
            # Candidate A skills: Arrays strong (0.90), DP weak/forgotten (0.45 -> decayed ~0.35) + stalled
            db.add_all([
                SkillProfile(
                    user_id="p23-user-a", topic_id="arrays", topic_name="Arrays", category="DSA",
                    mastery_probability=0.90, attempts=6, decay_constant=90.0, updated_at=now,
                ),
                SkillProfile(
                    user_id="p23-user-a", topic_id="dynamic-programming", topic_name="Dynamic Programming", category="DSA",
                    mastery_probability=0.45, attempts=5, decay_constant=75.0, updated_at=now - timedelta(days=20),
                ),
                SkillProfile(
                    user_id="p23-user-a", topic_id="graphs", topic_name="Graphs", category="DSA",
                    mastery_probability=0.38, attempts=4, decay_constant=80.0, updated_at=now - timedelta(days=10),
                ),
                SkillProfile(
                    user_id="p23-user-a", topic_id="trees", topic_name="Trees", category="DSA",
                    mastery_probability=0.72, attempts=4, decay_constant=90.0, updated_at=now,
                ),
            ])
            db.add(CandidateRating(user_id="p23-user-a", topic_id=None, rating=1230.0, attempts_rated=8))

            # Company with topic_profile weights
            db.add(
                Company(
                    id="comp-amz",
                    company_id="amazon",
                    name="Amazon",
                    topic_profile={
                        "Dynamic Programming": {"percentage": 35.0},
                        "Graphs": {"percentage": 25.0},
                        "Arrays": {"percentage": 20.0},
                        "Trees": {"percentage": 20.0},
                    },
                )
            )

            # Questions: solved one (q-solved-1), duplicate key (q-dup-2a/b), varied topics & embeddings
            db.add_all([
                Question(
                    id="q-solved-1", question_id="q-solved-1", question_key="two-sum", title="Two Sum",
                    difficulty="Easy", topics=["Arrays"], companies=["amazon"], frequency_percent=95.0, has_thirty_days=True,
                ),
                Question(
                    id="q-dup-a", question_id="q-dup-a", question_key="coin-change", title="Coin Change",
                    difficulty="Medium", topics=["Dynamic Programming"], companies=["amazon"], frequency_percent=88.0, has_thirty_days=True,
                    embedding=[0.9, 0.1, 0.0] + [0.0] * 381,
                ),
                Question(
                    id="q-dup-b", question_id="q-dup-b", question_key="coin-change", title="Coin Change Duplicate",
                    difficulty="Medium", topics=["Dynamic Programming"], companies=["amazon"], frequency_percent=88.0, has_thirty_days=True,
                    embedding=[0.9, 0.1, 0.0] + [0.0] * 381,
                ),
                Question(
                    id="q-dp-2", question_id="q-dp-2", question_key="knapsack-01", title="0/1 Knapsack",
                    difficulty="Hard", topics=["Dynamic Programming"], companies=["amazon"], frequency_percent=70.0, has_three_months=True,
                    embedding=[0.88, 0.15, 0.0] + [0.0] * 381,
                ),
                Question(
                    id="q-graph-1", question_id="q-graph-1", question_key="course-schedule", title="Course Schedule",
                    difficulty="Medium", topics=["Graphs"], companies=["amazon"], frequency_percent=84.0, has_thirty_days=True,
                    embedding=[0.1, 0.9, 0.0] + [0.0] * 381,
                ),
                Question(
                    id="q-tree-1", question_id="q-tree-1", question_key="lca-bt", title="Lowest Common Ancestor",
                    difficulty="Medium", topics=["Trees"], companies=["amazon"], frequency_percent=76.0, has_six_months=True,
                    embedding=[0.0, 0.1, 0.9] + [0.0] * 381,
                ),
                Question(
                    id="q-arr-cold", question_id="q-arr-cold", question_key="max-subarray", title="Maximum Subarray",
                    difficulty="Easy", topics=["Arrays"], companies=["amazon"], frequency_percent=80.0, has_thirty_days=True,
                    embedding=[0.0, 0.0, 0.1, 0.9] + [0.0] * 380,
                ),
                Question(
                    id="q-google-1", question_id="q-google-1", question_key="word-ladder", title="Word Ladder",
                    difficulty="Medium", topics=["Graphs"], companies=["google", "microsoft"], frequency_percent=92.0, has_thirty_days=True,
                    embedding=[0.0, 0.2, 0.8, 0.0] + [0.0] * 380,
                ),
            ])
            # Candidate A already solved q-solved-1, struggled on Dynamic Programming (stalled + repeated errors)
            db.add(CandidateAttempt(user_id="p23-user-a", question_id="q-solved-1", topic="Arrays", topic_id="arrays", difficulty="Easy", correct=True, time_taken=120.0))
            db.add(CandidateAttempt(user_id="p23-user-a", question_id="q-dup-a", topic="Dynamic Programming", topic_id="dynamic-programming", difficulty="Medium", correct=False, time_taken=300.0))
            db.add(CandidateAttempt(user_id="p23-user-a", question_id="q-dp-2", topic="Dynamic Programming", topic_id="dynamic-programming", difficulty="Hard", correct=False, time_taken=450.0))
            for idx in range(3):
                db.add(ErrorTag(attempt_id=f"e-{idx}", user_id="p23-user-a", question_id="q-dup-a", topic_id="dynamic-programming", tag="wrong transition"))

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

    async def test_phase2_recommender_ablation_personalize_and_cold_start(self):
        async with self.SessionLocal() as db:
            # 1. Personalized bundle excludes solved & duplicates and fits daily budget
            bundle = await generate_recommendations_bundle(
                db=db, user_id="p23-user-a", company_id="amazon", daily_minutes=60, limit=10, persist=False
            )
            q_ids = [q["question_id"] for q in bundle["questions"]]
            q_keys = [q["question_key"] for q in bundle["questions"]]
            self.assertNotIn("q-solved-1", q_ids)
            self.assertEqual(len(q_keys), len(set(q_keys)))  # duplicate coin-change excluded
            self.assertLessEqual(bundle["summary"]["total_estimated_minutes"], 60)
            for q in bundle["questions"]:
                self.assertIn("score_breakdown", q)
                self.assertGreater(len(q["reasons"]), 0)

            # 2. Ablation comparison covers all 7 modes
            abl = await run_ablation_comparison(db=db, user_id="p23-user-a", company_id="amazon", daily_minutes=90, limit=6)
            self.assertEqual(len(abl["experiments"]), 7)
            full_exp = next(e for e in abl["experiments"] if e["mode"] == "full")
            no_mmr_exp = next(e for e in abl["experiments"] if e["mode"] == "no_mmr")
            self.assertGreaterEqual(full_exp["diversity_score"], no_mmr_exp["diversity_score"] - 0.01)

            # 3. Unified personalize(user, company)
            pers = await personalize(db=db, user=self.user_a, company="amazon", daily_minutes=60, persist=False)
            for key in ("questions", "plan_weights", "mock_blueprint", "reasons"):
                self.assertIn(key, pers)
            self.assertGreater(len(pers["questions"]), 0)

            # 4. Cold-start user receives foundational Easy problems
            cold_pers = await personalize(db=db, user=self.cold_user, company="amazon", daily_minutes=45, persist=False)
            self.assertTrue(cold_pers["summary"]["is_cold_start"])
            self.assertGreater(len(cold_pers["questions"]), 0)
            self.assertEqual(cold_pers["questions"][0]["difficulty"], "Easy")

    async def test_phase3_plans_versioning_diff_regeneration_and_apis(self):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Auth required check
            saved_auth = app.dependency_overrides.pop(get_current_user)
            try:
                unauth = await client.get("/api/plans/current")
                self.assertEqual(unauth.status_code, 401)
            finally:
                app.dependency_overrides[get_current_user] = saved_auth

            # 2. Generate v1 plan + check exact hours sum + readiness + stalled boost
            v1_res = await client.post("/api/plans/generate", json={"company_id": "amazon", "weekly_hours": 12.0, "plan_weeks": 4})
            self.assertEqual(v1_res.status_code, 200, v1_res.text)
            v1 = v1_res.json()
            self.assertEqual(v1["version"], 1)
            self.assertAlmostEqual(sum(a["allocated_hours"] for a in v1["topic_allocations"]), 12.0, places=2)
            self.assertIn("Dynamic Programming", v1["readiness_breakdown"]["stalled_topics"])

            # 3. Generate v2 with updated hours -> v1 must stay immutable in history
            v2_res = await client.post(
                "/api/plans/generate",
                json={"company_id": "amazon", "weekly_hours": 16.0, "plan_weeks": 4, "trigger_reason": "budget_changed"},
            )
            self.assertEqual(v2_res.status_code, 200, v2_res.text)
            v2 = v2_res.json()
            self.assertEqual(v2["version"], 2)
            self.assertEqual(v2["previous_version_id"], v1["id"])

            hist_res = await client.get("/api/plans/history?company_id=amazon")
            self.assertEqual(hist_res.status_code, 200)
            versions = hist_res.json()["versions"]
            self.assertEqual(len(versions), 2)
            v1_stored = next(x for x in versions if x["version"] == 1)
            self.assertFalse(v1_stored["is_current"])
            self.assertEqual(v1_stored["weekly_study_hours"], 12.0)

            # 4. Compare v1 vs v2 diff endpoint
            cmp_res = await client.get(f"/api/plans/compare?from_id={v1['id']}&to_id={v2['id']}")
            self.assertEqual(cmp_res.status_code, 200, cmp_res.text)
            cmp_data = cmp_res.json()
            self.assertEqual(cmp_data["diff"]["budget_delta_hours"], 4.0)
            self.assertGreater(len(cmp_data["change_reasons"]), 0)

            # 5. Toggle task completion on v2 & verify Candidate B ownership isolation
            task_id = v2["weekly_roadmap"][0]["days"][0]["task_id"]
            tog_res = await client.post(f"/api/plans/{v2['id']}/tasks/{task_id}/toggle")
            self.assertEqual(tog_res.status_code, 200)
            self.assertTrue(tog_res.json()["completed"])

            self.active_user = self.user_b
            forbidden_plan = await client.get(f"/api/plans/{v2['id']}")
            self.assertEqual(forbidden_plan.status_code, 404)
            self.active_user = self.user_a

            # 6. Simulate material mastery jump across Recursion + Dynamic Programming -> mock_oa_completed creates v3!
            async with self.SessionLocal() as db:
                rec_skill = (
                    await db.execute(
                        select(SkillProfile).where(
                            SkillProfile.user_id == "p23-user-a",
                            SkillProfile.topic_id == "recursion",
                        )
                    )
                ).scalars().first()
                if rec_skill:
                    rec_skill.mastery_probability = 0.85
                    rec_skill.updated_at = datetime.now(timezone.utc)
                dp_skill = (
                    await db.execute(
                        select(SkillProfile).where(
                            SkillProfile.user_id == "p23-user-a",
                            SkillProfile.topic_id == "dynamic-programming",
                        )
                    )
                ).scalars().first()
                dp_skill.mastery_probability = 0.88
                dp_skill.updated_at = datetime.now(timezone.utc)
                await db.commit()

                v3 = await PreparationPlanService.maybe_regenerate_after_event(
                    db=db, user_id="p23-user-a", company_id="amazon", trigger_reason="mock_oa_completed"
                )
                self.assertIsNotNone(v3)
                self.assertEqual(v3["version"], 3)
                self.assertGreater(v3["readiness_score"], v2["readiness_score"])

                # Simulate weekly regeneration when age >= 7 days
                p3 = (
                    await db.execute(select(PreparationPlan).where(PreparationPlan.id == v3["id"]))
                ).scalars().first()
                p3.created_at = datetime.now(timezone.utc) - timedelta(days=9)
                await db.commit()

                v4 = await PreparationPlanService.maybe_regenerate_after_event(
                    db=db, user_id="p23-user-a", company_id="amazon", trigger_reason="weekly_schedule"
                )
                self.assertIsNotNone(v4)
                self.assertEqual(v4["version"], 4)

            # 7. Endpoints: /api/recommendations/personalized (multi-company all), problem solver, & /api/candidate/performance
            multi_res = await client.get("/api/recommendations/personalized?company_id=all&daily_minutes=180")
            self.assertEqual(multi_res.status_code, 200, multi_res.text)
            multi_qs = multi_res.json()["questions"]
            self.assertGreater(len({q["company"] for q in multi_qs}), 1)

            # Verify CodingBank executable problem sample testcases + Python sandbox PASS/FAIL output
            cb_prob_res = await client.get("/api/recommendations/code-two-sum/problem")
            self.assertEqual(cb_prob_res.status_code, 200, cb_prob_res.text)
            self.assertTrue(cb_prob_res.json()["has_executable_tests"])
            self.assertGreaterEqual(len(cb_prob_res.json()["visible_test_cases"]), 2)

            two_sum_py = (
                "import sys\n"
                "data = list(map(int, sys.stdin.read().split()))\n"
                "target, nums = data[0], data[1:]\n"
                "seen = {}\n"
                "for i, v in enumerate(nums):\n"
                "    if target - v in seen:\n"
                "        print(seen[target - v], i)\n"
                "        break\n"
                "    seen[v] = i\n"
            )
            cb_run_res = await client.post(
                "/api/recommendations/run-code",
                json={"question_id": "code-two-sum", "code": two_sum_py, "language": "python"},
            )
            self.assertEqual(cb_run_res.status_code, 200, cb_run_res.text)
            self.assertEqual(cb_run_res.json()["status"], "Accepted")
            self.assertEqual(cb_run_res.json()["test_cases_passed"], cb_run_res.json()["total_test_cases"])

            # Verify PreparationPlan days contain structured attemptable items (coding_problem, mcq_quiz, mock_oa, mock_interview)
            d1_items = v4["weekly_roadmap"][0]["days"][0]["items"]
            self.assertTrue(any(i["type"] == "coding_problem" for i in d1_items))
            self.assertTrue(any(i["type"] == "mcq_quiz" for i in d1_items))
            d6_items = v4["weekly_roadmap"][0]["days"][5]["items"]
            self.assertTrue(any(i["type"] == "mock_oa" for i in d6_items))
            d7_items = v4["weekly_roadmap"][0]["days"][6]["items"]
            self.assertTrue(any(i["type"] == "mock_interview" for i in d7_items))

            # Attempt Plan Day 1 Coding Problem via ProblemSolverModal endpoint & mark item complete
            d1_coding = next(i for i in d1_items if i["type"] == "coding_problem")
            plan_solve_res = await client.post(
                f"/api/recommendations/{d1_coding['question_id']}/submit-attempt",
                json={
                    "code": two_sum_py if d1_coding["question_id"] == "code-two-sum" else "",
                    "language": "python",
                    "time_spent_seconds": 85,
                    "marked_solved": True,
                    "plan_id": v4["id"],
                    "plan_item_id": d1_coding["item_id"],
                },
            )
            self.assertEqual(plan_solve_res.status_code, 200, plan_solve_res.text)
            self.assertTrue(plan_solve_res.json()["correct"])

            # Attempt Plan Day 1 MCQ Quiz & verify BKT update
            mcq_get = await client.get(f"/api/plans/{v4['id']}/days/w1-d1/mcq")
            self.assertEqual(mcq_get.status_code, 200, mcq_get.text)
            mcq_qs = mcq_get.json()["questions"]
            self.assertGreater(len(mcq_qs), 0)
            mcq_sub = await client.post(
                f"/api/plans/{v4['id']}/days/w1-d1/mcq/submit",
                json={
                    "item_id": mcq_get.json()["item_id"],
                    "time_spent_seconds": 60,
                    "answers": [{"question_id": q["question_id"], "selected_index": 0} for q in mcq_qs],
                },
            )
            self.assertEqual(mcq_sub.status_code, 200, mcq_sub.text)
            self.assertGreater(len(mcq_sub.json()["updated_skills"]), 0)

            prob_res = await client.get("/api/recommendations/q-graph-1/problem")
            self.assertEqual(prob_res.status_code, 200, prob_res.text)
            self.assertIn("starter_code", prob_res.json())

            run_res = await client.post(
                "/api/recommendations/run-code",
                json={"question_id": "q-graph-1", "code": "print('ok')", "language": "python", "custom_stdin": ""},
            )
            self.assertEqual(run_res.status_code, 200, run_res.text)

            solve_res = await client.post(
                "/api/recommendations/q-graph-1/submit-attempt",
                json={"code": "print('solved')", "language": "python", "time_spent_seconds": 95, "marked_solved": True},
            )
            self.assertEqual(solve_res.status_code, 200, solve_res.text)
            self.assertTrue(solve_res.json()["correct"])
            self.assertGreater(
                solve_res.json()["updated_skills"][0]["new_mastery"],
                solve_res.json()["updated_skills"][0]["prior_mastery"],
            )

            perf_res = await client.get("/api/candidate/performance")
            self.assertEqual(perf_res.status_code, 200, perf_res.text)
            perf = perf_res.json()
            self.assertGreater(perf["summary"]["attempts"], 0)
            self.assertIn("Graphs", perf["topic_accuracy"])
            self.assertGreater(len(perf["score_trend"]), 0)
            self.assertGreater(len(perf["recent_attempts"]), 0)

            pers_res = await client.get("/api/personalize?company_id=amazon&daily_minutes=60")
            self.assertEqual(pers_res.status_code, 200, pers_res.text)
            self.assertIn("mock_blueprint", pers_res.json())

            abl_res = await client.get("/api/recommendations/ablation?company_id=amazon&daily_minutes=60")
            self.assertEqual(abl_res.status_code, 200, abl_res.text)
            self.assertEqual(len(abl_res.json()["experiments"]), 7)

    def test_alembic_0003_upgrade_downgrade_cycle(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "phase23_alembic.db"
            env = dict(os.environ)
            env["ALEMBIC_DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path.as_posix()}"
            for args in (
                ["upgrade", "head"],
                ["downgrade", "-1"],
                ["upgrade", "head"],
            ):
                res = subprocess.run(
                    [sys.executable, "-m", "alembic", *args],
                    cwd=str(BACKEND_DIR),
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(res.returncode, 0, res.stdout + "\n" + res.stderr)


if __name__ == "__main__":
    unittest.main()
