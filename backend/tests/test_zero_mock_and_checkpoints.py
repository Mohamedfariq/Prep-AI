"""
Comprehensive Zero-Mock, Expanded Diagnostic, Voice Interview & 5-Language Coding Tests.
Covers Checkpoints 1-4 end-to-end against an isolated SQLite async database and FastAPI ASGI client.
"""

from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database.postgres import Base, get_db
from app.integrations.voice_service import VoiceService
from app.main import app
from app.models.candidate import CandidateProfile, SkillProfile
from app.models.company import Company
from app.models.hybrid import AttemptEvent
from app.models.interview import TechnicalInterview
from app.models.oa import PerformanceHistory
from app.models.question import Question
from app.models.skill_intelligence import CandidateRating
from app.models.user import User
from app.routers.dependencies import get_current_user
from app.routers.interview import _build_stt_context
from app.services.hybrid.evidence import canonical_topic_id, has_user_skill_evidence
from app.services.interview_engine.question_bank import InterviewQuestionBank
from app.services.interview_engine.service import InterviewEngine
from app.services.oa_engine.coding_bank import CodingBank
from app.services.taxonomy_service import sync_user_taxonomy_skills
from app.utils.security import hash_password


class TestZeroMockAndCheckpoints(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
        self.addAsyncCleanup(self.engine.dispose)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.SessionLocal = async_sessionmaker(self.engine, class_=AsyncSession, expire_on_commit=False)

        async with self.SessionLocal() as db:
            self.user_new = User(
                id="chk-user-new",
                email="newbie@example.com",
                name="Aditi Sharma",
                password_hash=hash_password("Pass123!"),
                branch="CSE",
                graduation_year=2026,
            )
            self.user_arrays_weak = User(
                id="chk-user-a",
                email="usera@example.com",
                name="Rohan Verma",
                password_hash=hash_password("Pass123!"),
                branch="CSE",
                graduation_year=2026,
            )
            self.user_dp_weak = User(
                id="chk-user-b",
                email="userb@example.com",
                name="Karthik Iyer",
                password_hash=hash_password("Pass123!"),
                branch="CSE",
                graduation_year=2026,
            )
            db.add_all([self.user_new, self.user_arrays_weak, self.user_dp_weak])

            db.add(
                CandidateProfile(
                    user_id=self.user_new.id,
                    target_company="Amazon",
                    daily_study_minutes=60,
                    weekly_study_hours=10.0,
                    parsed_education=[{"institution": "NIT Trichy", "degree": "B.Tech CSE"}],
                )
            )
            db.add(
                CandidateProfile(
                    user_id=self.user_arrays_weak.id,
                    target_company="Amazon",
                    daily_study_minutes=90,
                    weekly_study_hours=12.0,
                )
            )
            db.add(
                CandidateProfile(
                    user_id=self.user_dp_weak.id,
                    target_company="Amazon",
                    daily_study_minutes=90,
                    weekly_study_hours=12.0,
                )
            )

            comp = Company(
                company_id="amazon",
                name="Amazon",
                topic_profile={"Arrays": 0.45, "Dynamic Programming": 0.45, "Trees": 0.10},
                hiring_stages=["Online Assessment", "Technical Interview 1"],
                difficulty_profile={"Easy": 0.3, "Medium": 0.5, "Hard": 0.2},
            )
            db.add(comp)

            # Seed realistic questions across raw non-taxonomy topic names (Array, Dynamic Programming)
            qs = [
                Question(
                    id="chk-q-arr-1",
                    question_id="two-sum",
                    question_key="two-sum",
                    title="Two Sum",
                    companies=["amazon", "google"],
                    topics=["Array", "Hash Table"],
                    difficulty="Easy",
                    frequency_percent=95.0,
                    confidence=0.95,
                    has_thirty_days=True,
                ),
                Question(
                    id="chk-q-arr-2",
                    question_id="maximum-subarray",
                    question_key="maximum-subarray",
                    title="Maximum Subarray",
                    companies=["amazon", "microsoft"],
                    topics=["Array"],
                    difficulty="Medium",
                    frequency_percent=90.0,
                    confidence=0.90,
                    has_thirty_days=True,
                ),
                Question(
                    id="chk-q-dp-1",
                    question_id="coin-change",
                    question_key="coin-change",
                    title="Coin Change",
                    companies=["amazon", "uber"],
                    topics=["Dynamic Programming"],
                    difficulty="Medium",
                    frequency_percent=92.0,
                    confidence=0.92,
                    has_thirty_days=True,
                ),
                Question(
                    id="chk-q-dp-2",
                    question_id="longest-increasing-subsequence",
                    question_key="longest-increasing-subsequence",
                    title="Longest Increasing Subsequence",
                    companies=["amazon", "adobe"],
                    topics=["Dynamic Programming"],
                    difficulty="Medium",
                    frequency_percent=88.0,
                    confidence=0.88,
                    has_three_months=True,
                ),
            ]
            db.add_all(qs)
            await db.commit()

            # Initialize taxonomy skills for all 3 users; only A & B get distinct calibrated evidence
            for u in (self.user_new, self.user_arrays_weak, self.user_dp_weak):
                await sync_user_taxonomy_skills(db, u.id)

            for sk in (
                await db.execute(select(SkillProfile).where(SkillProfile.user_id == self.user_arrays_weak.id))
            ).scalars().all():
                if sk.topic_id == "arrays":
                    sk.mastery_probability = 0.14
                    sk.bkt_mastery = 0.14
                    sk.proficiency = 0.14
                    sk.attempts = 6
                    sk.diagnostic_score = 0.15
                elif sk.topic_id == "dynamic-programming":
                    sk.mastery_probability = 0.92
                    sk.bkt_mastery = 0.92
                    sk.proficiency = 0.92
                    sk.attempts = 6
                    sk.diagnostic_score = 0.95

            for sk in (
                await db.execute(select(SkillProfile).where(SkillProfile.user_id == self.user_dp_weak.id))
            ).scalars().all():
                if sk.topic_id == "dynamic-programming":
                    sk.mastery_probability = 0.12
                    sk.bkt_mastery = 0.12
                    sk.proficiency = 0.12
                    sk.attempts = 6
                    sk.diagnostic_score = 0.10
                elif sk.topic_id == "arrays":
                    sk.mastery_probability = 0.94
                    sk.bkt_mastery = 0.94
                    sk.proficiency = 0.94
                    sk.attempts = 6
                    sk.diagnostic_score = 0.95

            await db.commit()

        self.active_user = self.user_new

        async def _override_get_db():
            async with self.SessionLocal() as s:
                yield s

        async def _override_get_current_user():
            return self.active_user

        app.dependency_overrides[get_db] = _override_get_db
        app.dependency_overrides[get_current_user] = _override_get_current_user

    async def asyncTearDown(self):
        app.dependency_overrides.clear()

    async def test_1_unassessed_user_is_gated_no_fake_recs_or_plan(self):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            self.active_user = self.user_new
            rec_res = await client.get("/api/recommendations/personalized?company_id=amazon&limit=10")
            self.assertEqual(rec_res.status_code, 200, rec_res.text)
            rec_data = rec_res.json()
            self.assertTrue(rec_data.get("requires_diagnostic"))
            self.assertEqual(rec_data.get("questions"), [])

            plan_res = await client.get("/api/plans/current?company_id=amazon")
            self.assertEqual(plan_res.status_code, 200, plan_res.text)
            plan_data = plan_res.json()
            self.assertTrue(plan_data.get("requires_diagnostic"))
            self.assertIsNone(plan_data.get("plan"))

    async def test_2_different_skill_levels_produce_different_recs_and_plans(self):
        self.assertEqual(canonical_topic_id("Array"), "arrays")
        self.assertEqual(canonical_topic_id("Hash Table"), "hashing")
        self.assertEqual(canonical_topic_id("Dynamic Programming"), "dynamic-programming")

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            self.active_user = self.user_arrays_weak
            rec_a = (await client.get("/api/recommendations/personalized?company_id=amazon&limit=10")).json()
            plan_a = (await client.post("/api/plans/generate", json={"company_id": "amazon", "weekly_hours": 10.0})).json()

            self.active_user = self.user_dp_weak
            rec_b = (await client.get("/api/recommendations/personalized?company_id=amazon&limit=10")).json()
            plan_b = (await client.post("/api/plans/generate", json={"company_id": "amazon", "weekly_hours": 10.0})).json()

            self.assertFalse(rec_a.get("requires_diagnostic", False))
            self.assertFalse(rec_b.get("requires_diagnostic", False))
            top_a = rec_a["questions"][0]["topic_id"]
            top_b = rec_b["questions"][0]["topic_id"]
            self.assertEqual(top_a, "arrays")
            self.assertEqual(top_b, "dynamic-programming")

            alloc_a = {a["topic_id"]: a["allocated_hours"] for a in plan_a["topic_allocations"]}
            alloc_b = {a["topic_id"]: a["allocated_hours"] for a in plan_b["topic_allocations"]}
            self.assertGreater(alloc_a["arrays"], alloc_b["arrays"])
            self.assertGreater(alloc_b["dynamic-programming"], alloc_a["dynamic-programming"])

    async def test_3_expanded_diagnostic_32_mcqs_plus_5lang_coding_and_grading(self):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            self.active_user = self.user_new
            bundle_res = await client.get("/api/candidate/diagnostic/bundle")
            self.assertEqual(bundle_res.status_code, 200, bundle_res.text)
            bundle = bundle_res.json()

            mcqs = bundle["mcq_questions"]
            coding = bundle["coding_questions"]
            self.assertEqual(len(mcqs), 32)
            self.assertEqual(len(coding), 2)
            topic_ids = {m["topic_id"] for m in mcqs}
            self.assertIn("arrays", topic_ids)
            self.assertIn("operating-systems", topic_ids)
            self.assertIn("python-lang", topic_ids)
            self.assertIn("java-lang", topic_ids)
            self.assertIn("cpp-lang", topic_ids)
            self.assertIn("sql-queries", topic_ids)

            for cp in coding:
                self.assertEqual(set(cp["starter_code"].keys()), {"python", "javascript", "java", "cpp", "c"})
                self.assertGreaterEqual(len(cp["visible_test_cases"]), 1)

            two_sum_code = (
                "import sys\n"
                "def solve():\n"
                "    tokens = sys.stdin.read().split()\n"
                "    target = int(tokens[0])\n"
                "    nums = [int(x) for x in tokens[1:]]\n"
                "    seen = {}\n"
                "    for i, v in enumerate(nums):\n"
                "        if target - v in seen:\n"
                "            print(seen[target - v], i)\n"
                "            return\n"
                "        seen[v] = i\n"
                "solve()\n"
            )
            submit_res = await client.post(
                "/api/candidate/diagnostic/submit",
                json={
                    "answers": [{"question_id": m["id"], "selected_index": 0} for m in mcqs],
                    "coding_answers": [{"question_id": "code-two-sum", "language": "python", "code": two_sum_code}],
                },
            )
            self.assertEqual(submit_res.status_code, 200, submit_res.text)
            sub_data = submit_res.json()
            self.assertGreaterEqual(len(sub_data["coding_results"]), 1)
            self.assertTrue(sub_data["coding_results"][0]["passed"])

            async with self.SessionLocal() as db:
                self.assertTrue(await has_user_skill_evidence(db, self.user_new.id))
                evs = (await db.execute(select(AttemptEvent).where(AttemptEvent.user_id == self.user_new.id))).scalars().all()
                self.assertGreaterEqual(len(evs), 33)
                elo_rows = (await db.execute(select(CandidateRating).where(CandidateRating.user_id == self.user_new.id))).scalars().all()
                self.assertGreaterEqual(len(elo_rows), 1)

    async def test_4_interview_tts_stt_context_5lang_coding_and_skill_update(self):
        # 1. TTS payload preparation
        tts_meta = VoiceService.prepare_tts_payload("Target O(N log N) and use a stack -> return index.")
        self.assertIn("O of N log N", tts_meta["text"])
        self.assertNotIn("->", tts_meta["text"])

        # 2. Coding bank + interview pick_coding_problem supply all 5 languages & sample test cases
        cb_two_sum = CodingBank.get_by_id("code-two-sum")
        self.assertIsNotNone(cb_two_sum)
        self.assertEqual(set(cb_two_sum.starter_code.keys()), {"python", "javascript", "java", "cpp", "c"})

        iv_coding = InterviewQuestionBank.pick_coding_problem(
            company_id="amazon", topics=["Arrays"], difficulty="Easy"
        )
        self.assertEqual(set(iv_coding["starter_code"].keys()), {"python", "javascript", "java", "cpp", "c"})
        self.assertGreaterEqual(len(iv_coding["visible_test_cases"]), 1)

        async with self.SessionLocal() as db:
            iv = TechnicalInterview(
                id="chk-iv-1",
                user_id=self.user_new.id,
                company_id="amazon",
                company_name="Amazon",
                role="SDE-1",
                round_number=2,
                round_name="Technical Interview 1",
                round_type="coding",
                current_state="CODING_Q",
                difficulty_level="Easy",
                question_count=2,
                max_questions=5,
                duration_minutes=30,
                start_ts=datetime.now(timezone.utc),
                deadline=datetime.now(timezone.utc) + timedelta(minutes=30),
                session_state={
                    "asked_question_ids": ["intro"],
                    "question_pool": InterviewQuestionBank.build_company_round_pool(
                        company_id="amazon",
                        company_name="Amazon",
                        round_info={"round_type": "coding", "topics": ["Arrays", "Dynamic Programming"]},
                    ),
                    "current_coding_problem": {
                        "id": "code-two-sum",
                        "title": "Two Sum Target Indices",
                        "topics": ["Arrays"],
                        "difficulty": "Easy",
                    },
                },
            )
            db.add(iv)
            await db.commit()

            ctx = await _build_stt_context(db, self.user_new, iv)
            self.assertIn("Aditi Sharma", ctx)
            self.assertIn("NIT Trichy", ctx)
            self.assertIn("Amazon", ctx)

            # Submit real coding answer during interview and verify multi-aspect skill/Elo/Event update
            two_sum_code = (
                "import sys\n"
                "def solve():\n"
                "    tokens = sys.stdin.read().split()\n"
                "    target = int(tokens[0])\n"
                "    nums = [int(x) for x in tokens[1:]]\n"
                "    seen = {}\n"
                "    for i, v in enumerate(nums):\n"
                "        if target - v in seen:\n"
                "            print(seen[target - v], i)\n"
                "            return\n"
                "        seen[v] = i\n"
                "solve()\n"
            )
            with patch(
                "app.services.interview_engine.evaluator.LLMGateway.generate_structured_with_meta",
                new=AsyncMock(return_value=(None, {"provider": "deterministic"})),
            ):
                updated_sess = await InterviewEngine.submit_coding_turn(
                    db=db,
                    session_id=iv.id,
                    user_id=self.user_new.id,
                    problem_id="code-two-sum",
                    code=two_sum_code,
                    language="python",
                    voice_explanation="Using a hash map for O(N) lookup.",
                )
            self.assertNotEqual(updated_sess.get("current_state"), "CODING_Q")
            db_iv = await db.get(TechnicalInterview, iv.id)
            self.assertTrue((db_iv.session_state or {}).get("coding_completed"))
            arr_sk = (
                await db.execute(
                    select(SkillProfile).where(
                        SkillProfile.user_id == self.user_new.id,
                        SkillProfile.topic_id == "arrays",
                    )
                )
            ).scalars().first()
            self.assertGreaterEqual(arr_sk.attempts, 1)

        # 3. Verify POST /api/interview/{id}/tts endpoint returns audio/mpeg and 204 fallback cleanly
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            self.active_user = self.user_new
            with patch("app.routers.interview.VoiceService.synthesize_neural_speech", new=AsyncMock(return_value=b"ID3MOCKMP3DATA")):
                tts_ok = await client.post("/api/interview/chk-iv-1/tts", json={"text": "Tell me about your project."})
                self.assertEqual(tts_ok.status_code, 200)
                self.assertEqual(tts_ok.headers.get("content-type"), "audio/mpeg")
                self.assertEqual(tts_ok.content, b"ID3MOCKMP3DATA")

            with patch("app.routers.interview.VoiceService.synthesize_neural_speech", new=AsyncMock(return_value=None)):
                tts_fb = await client.post("/api/interview/chk-iv-1/tts", json={"text": "Tell me about your project."})
                self.assertEqual(tts_fb.status_code, 204)

    async def test_5_topic_wise_3_per_topic_multidomain_and_mcq_solver(self):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Unassessed user has empty topic_wise_suggestions
            self.active_user = self.user_new
            new_res = (await client.get("/api/recommendations/personalized?company_id=all")).json()
            self.assertTrue(new_res.get("requires_diagnostic"))
            self.assertEqual(new_res.get("topic_wise_suggestions"), [])

            # 2. Assessed user gets topic-wise suggestions (3 per topic) across DSA, CS Fundamentals, & Languages
            self.active_user = self.user_arrays_weak
            rec_res = await client.get("/api/recommendations/personalized?company_id=all")
            self.assertEqual(rec_res.status_code, 200, rec_res.text)
            tw = rec_res.json().get("topic_wise_suggestions") or []
            cats = {g["category"] for g in tw}
            self.assertIn("DSA", cats)
            self.assertIn("CS Fundamentals", cats)
            self.assertIn("Languages", cats)

            # Every CS/Language curated topic with >=3 items has 3 suggestions
            by_tid = {g["topic_id"]: g for g in tw}
            for non_dsa_tid in ("operating-systems", "concurrency-sync", "computer-networks", "python-lang", "java-lang", "sql-queries"):
                self.assertIn(non_dsa_tid, by_tid)
                self.assertEqual(len(by_tid[non_dsa_tid]["questions"]), 3)

            # Weakness ordering: arrays (0.14) appears well before dynamic-programming (0.92)
            tid_order = [g["topic_id"] for g in tw]
            self.assertLess(tid_order.index("arrays"), tid_order.index("dynamic-programming"))

            # 3. Solve a non-DSA MCQ (`lang-py-gil`) via /problem & /submit-attempt and verify skill update
            prob_res = await client.get("/api/recommendations/lang-py-gil/problem")
            self.assertEqual(prob_res.status_code, 200, prob_res.text)
            prob_data = prob_res.json()
            self.assertEqual(prob_data["question_type"], "mcq")
            self.assertGreaterEqual(len(prob_data["options"]), 4)

            sub_res = await client.post(
                "/api/recommendations/lang-py-gil/submit-attempt",
                json={"selected_index": 0, "time_spent_seconds": 35},
            )
            self.assertEqual(sub_res.status_code, 200, sub_res.text)
            sub_data = sub_res.json()
            self.assertTrue(sub_data["correct"])
            self.assertEqual(sub_data["question_type"], "mcq")
            self.assertIsNotNone(sub_data["mcq_feedback"]["explanation"])
            self.assertEqual(sub_data["updated_skills"][0]["topic_id"], "python-lang")
            self.assertGreater(
                sub_data["updated_skills"][0]["new_mastery"],
                sub_data["updated_skills"][0]["prior_mastery"],
            )
