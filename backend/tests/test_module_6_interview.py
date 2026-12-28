import asyncio
import os
import unittest
from unittest.mock import AsyncMock, patch

from app.integrations.stt_client import STTClient
from app.services.collection.curated_companies_data import ALL_100_COMPANIES
from app.services.interview_engine.evaluator import (
    Tier2EvalSchema,
    TieredInterviewEvaluator,
)
from app.services.interview_engine.question_bank import (
    CURATED_INTERVIEW_QUESTIONS,
    InterviewQuestionBank,
)
from app.services.interview_engine.state_machine import (
    InterviewOutcome,
    InterviewState,
    MAX_FOLLOWUP_DEPTH,
    adjust_difficulty,
    compute_next_state,
)


class TestModule17StateMachine(unittest.TestCase):
    def test_strong_weak_vague_reproducible_paths(self):
        # INTRO always advances cleanly to Q1 (CONCEPT_Q)
        q1_state, q1_depth = compute_next_state(
            current_state=InterviewState.INTRO,
            outcome=InterviewOutcome.STRONG,
            round_type="coding",
            depth=0,
            question_count=0,
            max_questions=4,
            time_remaining_sec=1500,
        )
        self.assertEqual(q1_state, InterviewState.CONCEPT_Q)
        self.assertEqual(q1_depth, 0)

        # Strong answer after Q1 advances directly to live CODING_Q and raises difficulty
        next_s, depth = compute_next_state(
            current_state=InterviewState.CONCEPT_Q,
            outcome=InterviewOutcome.STRONG,
            round_type="coding",
            depth=0,
            question_count=1,
            max_questions=4,
            time_remaining_sec=1200,
            coding_completed=False,
        )
        self.assertEqual(next_s, InterviewState.CODING_Q)
        self.assertEqual(depth, 0)
        self.assertEqual(adjust_difficulty("Medium", InterviewOutcome.STRONG), "Hard")

        # Partial/vague answer enters FOLLOWUP depth 1 -> DEEPER_FOLLOWUP depth 2 -> advances to CODING_Q
        s1, d1 = compute_next_state(
            current_state=InterviewState.CONCEPT_Q,
            outcome=InterviewOutcome.PARTIAL,
            round_type="coding",
            depth=0,
            question_count=1,
            max_questions=4,
            time_remaining_sec=1200,
        )
        self.assertEqual(s1, InterviewState.FOLLOWUP)
        self.assertEqual(d1, 1)

        s2, d2 = compute_next_state(
            current_state=s1,
            outcome=InterviewOutcome.WEAK,
            round_type="coding",
            depth=d1,
            question_count=1,
            max_questions=4,
            time_remaining_sec=1200,
        )
        self.assertEqual(s2, InterviewState.DEEPER_FOLLOWUP)
        self.assertEqual(d2, 2)

        # Exiting deeper follow-up moves to CODING_Q after Q1
        s3, d3 = compute_next_state(
            current_state=InterviewState.DEEPER_FOLLOWUP,
            outcome=InterviewOutcome.WEAK,
            round_type="coding",
            depth=d2,
            question_count=1,
            max_questions=4,
            time_remaining_sec=1200,
            coding_completed=False,
        )
        self.assertEqual(s3, InterviewState.CODING_Q)
        self.assertEqual(d3, 0)

    def test_timeout_forces_final(self):
        next_s, depth = compute_next_state(
            current_state=InterviewState.CONCEPT_Q,
            outcome=InterviewOutcome.STRONG,
            round_type="system_design",
            depth=0,
            question_count=1,
            max_questions=5,
            time_remaining_sec=5,
        )
        self.assertEqual(next_s, InterviewState.FINAL)
        self.assertEqual(depth, 0)


class TestModule6TieredEvaluatorAndSTT(unittest.TestCase):
    def test_tier1_strong_and_weak_skip_llm(self):
        q = CURATED_INTERVIEW_QUESTIONS[0]  # BFS shortest path
        strong_ans = (
            "BFS explores nodes level by level so it guarantees the shortest path in unweighted graphs. "
            "We maintain a queue and a visited set to avoid cycles in O(V + E) time. "
            "Weighted edges break BFS optimality because fewer hops can have larger total weight, "
            "so for positive edge weights we switch to Dijkstra's algorithm with a min-heap priority queue."
        )
        weak_ans = "i don't know"

        with patch("app.services.interview_engine.evaluator.LLMGateway.generate_structured_with_meta", new_callable=AsyncMock) as mock_llm:
            res_strong, meta_strong = asyncio.run(
                TieredInterviewEvaluator.evaluate_answer(q["id"], q["prompt"], q["key_points"], strong_ans)
            )
            res_weak, meta_weak = asyncio.run(
                TieredInterviewEvaluator.evaluate_answer(q["id"], q["prompt"], q["key_points"], weak_ans)
            )
            self.assertEqual(mock_llm.call_count, 0)
            self.assertEqual(res_strong["outcome"], InterviewOutcome.STRONG)
            self.assertIsNone(meta_strong)
            self.assertEqual(res_weak["outcome"], InterviewOutcome.WEAK)
            self.assertIsNone(meta_weak)

    def test_tier2_mocked_llm_for_ambiguous_answer(self):
        q = CURATED_INTERVIEW_QUESTIONS[0]
        # Covers roughly half the key points -> triggers ambiguous band (0.4 - 0.7)
        vague_ans = (
            "BFS explores level by level in unweighted graphs using a queue and visited set "
            "to avoid revisiting nodes in cycles."
        )
        mock_schema = Tier2EvalSchema(
            covered=[q["key_points"][0], q["key_points"][1]],
            missing=[q["key_points"][2], q["key_points"][3]],
            incorrect_claims=[],
            score=0.52,
            one_line_summary="Covered BFS unweighted case; missed weighted edges and Dijkstra.",
        )
        mock_meta = {"provider": "ollama", "model": "qwen2.5:3b", "prompt_tokens": 110, "completion_tokens": 45, "latency_ms": 120}

        with patch(
            "app.services.interview_engine.evaluator.LLMGateway.generate_structured_with_meta",
            new=AsyncMock(return_value=(mock_schema, mock_meta)),
        ) as mock_llm:
            res, meta = asyncio.run(
                TieredInterviewEvaluator.evaluate_answer(q["id"], q["prompt"], q["key_points"], vague_ans)
            )
            self.assertEqual(mock_llm.call_count, 1)
            self.assertEqual(res["outcome"], InterviewOutcome.PARTIAL)
            self.assertEqual(res["tier_used"], "interactive_ollama")
            self.assertEqual(meta["model"], "qwen2.5:3b")

            # Follow-up tree matches missing concept without calling LLM
            fu = TieredInterviewEvaluator.match_followup_tree(q["follow_up_tree"], res["missing"], depth=1)
            self.assertIsNotNone(fu)
            self.assertIn("Dijkstra", fu)

    def test_stt_delivery_proxy_metrics(self):
        transcript = "Um, basically I would use a hash map and, uh, maintain two pointers for sliding window."
        delivery = STTClient.analyze_delivery(transcript, duration_seconds=7.5, pause_count=1)
        self.assertTrue(delivery["is_proxy"])
        self.assertEqual(delivery["filler_count"], 3)
        self.assertGreater(delivery["wpm"], 80)

    def test_all_100_companies_all_rounds_supported(self):
        """Verifies every round of all 100 curated companies builds valid interactive questions without company-frequency leaks."""
        self.assertEqual(len(ALL_100_COMPANIES), 100)
        for comp in ALL_100_COMPANIES:
            rounds = comp.get("rounds", [])
            self.assertGreaterEqual(len(rounds), 4, f"{comp['company_id']} has fewer than 4 rounds")
            for r in rounds:
                pool = InterviewQuestionBank.build_company_round_pool(
                    company_id=comp["company_id"],
                    company_name=comp["name"],
                    round_info=r,
                )
                self.assertGreater(len(pool), 0)
                first = pool[0]
                self.assertTrue(len(first["key_points"]) >= 3)
                self.assertTrue(len(first["follow_up_tree"]) >= 2)
                self.assertNotIn("often discussed at", first["prompt"].lower())
                self.assertNotIn("most asked", first["prompt"].lower())

    def test_stt_clean_transcript_and_context_prompt(self):
        self.assertEqual(STTClient._clean_transcript("Thank you for watching."), "")
        self.assertEqual(
            STTClient._clean_transcript("Use a hash map for O(N) time complexity. Thank you."),
            "Use a hash map for O(N) time complexity.",
        )
        prompt = STTClient._build_prompt("DBMS Normalization 2NF 3NF")
        self.assertIn("DBMS Normalization 2NF 3NF", prompt)
        self.assertIn("Big-O", prompt)

    def test_deterministic_company_and_bkt_problem_selection(self):
        # Verify coding problem selection is deterministic (Company + BKT mastery driven, not random)
        bkt_weak_dp = {"Dynamic Programming": 0.18, "Arrays": 0.90, "Trees": 0.88}
        p1 = InterviewQuestionBank.pick_coding_problem(
            company_id="amazon",
            topics=["Dynamic Programming", "Arrays"],
            difficulty="Medium",
            bkt_mastery=bkt_weak_dp,
        )
        p2 = InterviewQuestionBank.pick_coding_problem(
            company_id="amazon",
            topics=["Dynamic Programming", "Arrays"],
            difficulty="Medium",
            bkt_mastery=bkt_weak_dp,
        )
        self.assertEqual(p1["id"], p2["id"])
        self.assertIn("Dynamic Programming", p1["topics"])

    def test_stt_name_and_tech_entity_alignment(self):
        entities = {"user_name": "Mohamed Fariq", "college_acronyms": ["PSG"]}
        aligned_intro = STTClient.align_known_entities(
            "Hi, my name is Mohammad Tariq from BST College and I used post gray ql and fast api.",
            entities,
        )
        self.assertIn("my name is Mohamed Fariq", aligned_intro)
        self.assertIn("PSG College", aligned_intro)
        self.assertIn("PostgreSQL", aligned_intro)
        self.assertIn("FastAPI", aligned_intro)

        # Even if DB only captured "Norman Fariq" or "Mohammad Farid", align cleanly while keeping DSA "BST" untouched
        norman_fix = STTClient.align_known_entities(
            "My name is Norman Fariq and I implemented a BST for range queries.",
            entities,
        )
        self.assertIn("My name is Mohamed Fariq", norman_fix)
        self.assertIn("a BST for range queries", norman_fix)

        # Ensure non-name words right after "I am" are never mistakenly overwritten
        non_name = STTClient.align_known_entities(
            "I am currently a final year software engineering student using big oh notation.",
            entities,
        )
        self.assertIn("I am currently a final year software engineering student", non_name)
        self.assertIn("Big-O", non_name)

    def test_deepgram_nova3_primary_and_keyterms(self):
        captured: dict = {}

        class _FakeResp:
            status_code = 200
            text = ""

            def json(self):
                return {
                    "metadata": {"duration": 4.2},
                    "results": {
                        "channels": [{
                            "alternatives": [{
                                "transcript": "Hi, my name is Mohamed Fariq and I prefer PostgreSQL and FastAPI."
                            }]
                        }],
                        "utterances": [{
                            "start": 0.1,
                            "end": 4.0,
                            "transcript": "Hi, my name is Mohamed Fariq and I prefer PostgreSQL and FastAPI.",
                        }],
                    },
                }

        class _FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def post(self, url, headers=None, params=None, content=None):
                captured["url"] = url
                captured["headers"] = headers
                captured["params"] = params
                captured["content_len"] = len(content or b"")
                return _FakeResp()

        orig_env = os.environ.get("DEEPGRAM_API_KEY")
        orig_exh = STTClient._deepgram_exhausted
        try:
            os.environ["DEEPGRAM_API_KEY"] = "dg_test_key_123"
            STTClient._deepgram_exhausted = False
            with patch("app.integrations.stt_client.httpx.Client", _FakeClient):
                res = STTClient.transcribe_bytes(
                    b"\x00\x01\x02\x03" * 200,
                    suffix=".webm",
                    duration_seconds=4.2,
                    context_prompt="Hi, I am Mohamed Fariq",
                    mode="final",
                    known_entities={"user_name": "Mohamed Fariq", "keyterms": ["Anna University", "Dynamic Programming"]},
                )
            self.assertTrue(res["available"])
            self.assertEqual(res["engine"], "deepgram-nova-3")
            self.assertIn("Mohamed Fariq", res["transcript"])
            self.assertEqual(captured["url"], "https://api.deepgram.com/v1/listen")
            self.assertEqual(captured["headers"]["Authorization"], "Token dg_test_key_123")
            keyterms_sent = [v for k, v in captured["params"] if k == "keyterm"]
            self.assertIn("Mohamed Fariq", keyterms_sent)
            self.assertIn("Anna University", keyterms_sent)
            self.assertIn(("model", "nova-3"), captured["params"])
        finally:
            STTClient._deepgram_exhausted = orig_exh
            if orig_env is None:
                os.environ.pop("DEEPGRAM_API_KEY", None)
            else:
                os.environ["DEEPGRAM_API_KEY"] = orig_env



