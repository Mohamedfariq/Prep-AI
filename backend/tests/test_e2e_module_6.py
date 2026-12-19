import secrets
import unittest
import uuid
from unittest.mock import AsyncMock, patch

import httpx

from app.database.init_db import init_db
from app.main import app


class TestModule6EndToEndAPI(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await init_db()

    async def test_unauthenticated_blocked_and_all_rounds_work(self):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Auth check
            unauth = await client.post("/api/interview/start", json={"company_id": "amazon", "round_number": 2})
            self.assertEqual(unauth.status_code, 401)

            # 2. Register and login an ephemeral test candidate (no hardcoded credentials)
            ephemeral_email = f"e2e-{uuid.uuid4().hex[:10]}@example.com"
            ephemeral_secret = f"E2e-{secrets.token_urlsafe(12)}!9"
            reg_res = await client.post(
                "/api/auth/register",
                json={
                    "name": "E2E Candidate",
                    "email": ephemeral_email,
                    "graduation_year": 2025,
                    "branch": "CSE",
                    "password": ephemeral_secret,
                },
            )
            self.assertEqual(reg_res.status_code, 200, reg_res.text)

            login_res = await client.post(
                "/api/auth/login",
                json={"email": ephemeral_email, "password": ephemeral_secret},
            )
            self.assertEqual(login_res.status_code, 200, login_res.text)
            token = login_res.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}

            with patch(
                "app.services.interview_engine.evaluator.LLMGateway.generate_structured_with_meta",
                new=AsyncMock(return_value=(None, {"provider": "deterministic", "model": "rule_fallback", "prompt_tokens": 0, "completion_tokens": 0, "latency_ms": 0})),
            ):
                # 3. Amazon Round 1 (OA) works
                oa_res = await client.post("/api/oa/start", json={"company_id": "amazon"}, headers=headers)
                self.assertEqual(oa_res.status_code, 200, oa_res.text)
                self.assertIn("attempt_id", oa_res.json())

                # 4. Google Round 1 (Screening Technical Interview) starts in INTRO
                g_res = await client.post(
                    "/api/interview/start",
                    json={"company_id": "google", "round_number": 1, "interaction_mode": "voice"},
                    headers=headers,
                )
                self.assertEqual(g_res.status_code, 200, g_res.text)
                g_data = g_res.json()
                self.assertEqual(g_data["company_id"], "google")
                self.assertEqual(g_data["current_state"], "INTRO")

                # 5. Amazon Round 2 (DSA + Live Coding) -> INTRO -> CONCEPT_Q -> CODING_Q -> PROJECT_Q -> FINAL
                a_res = await client.post(
                    "/api/interview/start",
                    json={"company_id": "amazon", "round_number": 2, "interaction_mode": "voice"},
                    headers=headers,
                )
                self.assertEqual(a_res.status_code, 200)
                a_data = a_res.json()
                sid = a_data["session_id"]
                self.assertEqual(a_data["current_state"], "INTRO")
                self.assertEqual(a_data["question_count"], 0)
                self.assertIsNone(a_data["coding_problem"])

                # Turn 0a: Candidate checks microphone/audio -> MUST stay in INTRO!
                mic_check = await client.post(
                    f"/api/interview/{sid}/respond",
                    json={
                        "answer": "yeah so my name is hello hello am i audible am i audible",
                        "input_mode": "voice",
                        "duration_seconds": 4.0,
                    },
                    headers=headers,
                )
                self.assertEqual(mic_check.status_code, 200, mic_check.text)
                self.assertEqual(mic_check.json()["current_state"], "INTRO")
                self.assertEqual(mic_check.json()["question_count"], 0)
                self.assertIn("hear you", mic_check.json()["messages"][-1]["content"].lower())

                # Turn 0b: Name-only greeting -> MUST stay in INTRO (interactive follow-up for background/project!)
                name_only = await client.post(
                    f"/api/interview/{sid}/respond",
                    json={
                        "answer": "Hi my name is Fariq",
                        "input_mode": "voice",
                        "duration_seconds": 2.5,
                    },
                    headers=headers,
                )
                self.assertEqual(name_only.status_code, 200, name_only.text)
                self.assertEqual(name_only.json()["current_state"], "INTRO")
                self.assertEqual(name_only.json()["question_count"], 0)
                self.assertIsNone(name_only.json()["coding_problem"])

                # Turn 0c: Candidate gives real self-introduction -> DSA Coding Round opens Q1 directly in CODING_Q!
                intro_turn = await client.post(
                    f"/api/interview/{sid}/respond",
                    json={
                        "answer": (
                            "Hi, I am a final-year CSE student experienced with Python, FastAPI, React, and PostgreSQL. "
                            "I built a placement analytics backend using Redis caching."
                        ),
                        "input_mode": "voice",
                        "duration_seconds": 10.0,
                    },
                    headers=headers,
                )
                self.assertEqual(intro_turn.status_code, 200, intro_turn.text)
                self.assertEqual(intro_turn.json()["current_state"], "CODING_Q")
                self.assertEqual(intro_turn.json()["question_count"], 1)
                self.assertIsNotNone(intro_turn.json()["coding_problem"])
                # Verify Question Card prompt is synced with what the interviewer actually asked
                card_prompt = intro_turn.json()["current_question"]["prompt"]
                last_iv_msg = intro_turn.json()["messages"][-1]["content"]
                self.assertIn(card_prompt[:40], last_iv_msg)

                # Ask for a hint on CODING_Q
                hint_res = await client.post(f"/api/interview/{sid}/hint", headers=headers)
                self.assertEqual(hint_res.status_code, 200, hint_res.text)
                self.assertIn("Hint:", hint_res.json()["messages"][-1]["content"])

                # Turn 1: Discuss approach via SSE voice stream during CODING_Q -> keeps Coding Screen open!
                sse_res = await client.post(
                    f"/api/interview/{sid}/respond-stream",
                    json={
                        "answer": (
                            "First clarify edge cases like empty input, duplicates, and constraints. "
                            "I will use an optimal O(N) hash map or linear-time traversal invariant with O(N) space."
                        ),
                        "input_mode": "voice",
                        "duration_seconds": 14.0,
                    },
                    headers=headers,
                )
                self.assertEqual(sse_res.status_code, 200)
                self.assertIn("event: evaluation", sse_res.text)
                self.assertIn("event: state", sse_res.text)

                curr_state = await client.get(f"/api/interview/{sid}", headers=headers)
                self.assertEqual(curr_state.status_code, 200)
                c_json = curr_state.json()
                self.assertEqual(c_json["current_state"], "CODING_Q")
                self.assertIsNotNone(c_json["coding_problem"])

                # Run sample test cases AND custom input -> submit coding -> transitions cleanly to PROJECT_Q (Coding panel hidden!)
                prob_id = c_json["coding_problem"]["id"]
                self.assertGreaterEqual(len(c_json["coding_problem"]["visible_test_cases"]), 1)
                self.assertIn("python", c_json["coding_problem"].get("starter_code", {}))
                run_r = await client.post(
                    f"/api/interview/{sid}/run-code",
                    json={"problem_id": prob_id, "code": "print('0 1')", "language": "python"},
                    headers=headers,
                )
                self.assertEqual(run_r.status_code, 200)

                run_custom = await client.post(
                    f"/api/interview/{sid}/run-code",
                    json={"problem_id": prob_id, "code": "print(input())", "language": "python", "custom_input": "hello-custom"},
                    headers=headers,
                )
                self.assertEqual(run_custom.status_code, 200)
                self.assertTrue(run_custom.json()["is_custom_input"])
                self.assertEqual(run_custom.json()["details"][0]["actual"], "hello-custom")

                sub_r = await client.post(
                    f"/api/interview/{sid}/submit-code",
                    json={"problem_id": prob_id, "code": "print('0 1')", "language": "python", "voice_explanation": "Used O(N) hash map"},
                    headers=headers,
                )
                self.assertEqual(sub_r.status_code, 200, sub_r.text)
                self.assertEqual(sub_r.json()["current_state"], "PROJECT_Q")
                self.assertIsNone(sub_r.json()["coding_problem"])
                # Interviewer must NOT announce test case pass counts when transitioning after coding submit
                post_code_msg = sub_r.json()["messages"][-1]["content"].lower()
                self.assertNotIn("test case", post_code_msg)
                self.assertNotIn("/5 tests", post_code_msg)

                # Finish Amazon R2 & get scorecard + /report + /transcript
                fin = await client.post(f"/api/interview/{sid}/finish", headers=headers)
                self.assertEqual(fin.status_code, 200, fin.text)
                fin_data = fin.json()
                self.assertEqual(fin_data["status"], "completed")
                self.assertIn("summary", fin_data["final_report"])
                self.assertIn("token_efficiency", fin_data["final_report"])
                self.assertIn("dimension_averages", fin_data["final_report"])
                self.assertIn("recommended_next_interview", fin_data["final_report"])

                rep = await client.get(f"/api/interview/{sid}/report", headers=headers)
                self.assertEqual(rep.status_code, 200)
                self.assertIn("report", rep.json())

                trn = await client.get(f"/api/interview/{sid}/transcript", headers=headers)
                self.assertEqual(trn.status_code, 200)
                self.assertGreaterEqual(len(trn.json()["messages"]), 4)

                # Verify Company + Round history filter & SkillProfile updates
                hist = await client.get("/api/interview/sessions?company_id=amazon&round_number=2", headers=headers)
                self.assertEqual(hist.status_code, 200)
                self.assertTrue(any(s["session_id"] == sid and s["status"] == "completed" for s in hist.json()["sessions"]))

                oa_hist = await client.get("/api/oa/attempts?company_id=amazon", headers=headers)
                self.assertEqual(oa_hist.status_code, 200)
                self.assertIn("attempts", oa_hist.json())

                skills_res = await client.get("/api/candidate/skill-profile", headers=headers)
                self.assertEqual(skills_res.status_code, 200)
                skills_body = skills_res.json()
                self.assertTrue(any((sk.get("attempts") or 0) > 0 for sk in skills_body["skills"]))
                self.assertGreater(skills_body["profile"]["overall_mastery"], 0.0)

                # 6. Configured DBMS + Adaptive Interview + REST routes (/answer, /evaluate, /next-question, /end)
                dbms_res = await client.post(
                    "/api/interview/start",
                    json={
                        "company_id": "oracle",
                        "role": "Database Software Engineer",
                        "category": "DBMS",
                        "difficulty": "Adaptive",
                        "duration_minutes": 45,
                        "language": "English",
                        "interaction_mode": "voice",
                    },
                    headers=headers,
                )
                self.assertEqual(dbms_res.status_code, 200, dbms_res.text)
                d_json = dbms_res.json()
                d_sid = d_json["session_id"]
                self.assertEqual(d_json["max_questions"], 6)
                self.assertIn("bkt_mastery", d_json)
                self.assertIn("company_intel", d_json)

                # Intro -> Q1 via /answer
                d_intro = await client.post(
                    f"/api/interview/{d_sid}/answer",
                    json={
                        "answer": "I am a final-year CSE student specializing in backend PostgreSQL and indexing systems.",
                        "input_mode": "voice",
                    },
                    headers=headers,
                )
                self.assertEqual(d_intro.status_code, 200)
                self.assertEqual(d_intro.json()["current_state"], "CONCEPT_Q")

                # /evaluate + /next-question + /end
                eval_only = await client.post(
                    f"/api/interview/{d_sid}/evaluate",
                    json={"answer": "Normalization removes duplicate data to improve storage.", "input_mode": "voice"},
                    headers=headers,
                )
                self.assertEqual(eval_only.status_code, 200)
                self.assertIn("dimensions", eval_only.json())

                nq = await client.post(f"/api/interview/{d_sid}/next-question", headers=headers)
                self.assertEqual(nq.status_code, 200)
                self.assertIn("tts", nq.json())

                end_res = await client.post(f"/api/interview/{d_sid}/end", headers=headers)
                self.assertEqual(end_res.status_code, 200)
                self.assertEqual(end_res.json()["status"], "completed")

                # 7. Microsoft Round 3 (System Design) & Goldman Sachs Round 4 (Behavioral) start in INTRO
                ms_r3 = await client.post(
                    "/api/interview/start",
                    json={"company_id": "microsoft", "round_number": 3, "interaction_mode": "voice"},
                    headers=headers,
                )
                self.assertEqual(ms_r3.status_code, 200)
                self.assertEqual(ms_r3.json()["round_type"], "system_design")
                self.assertEqual(ms_r3.json()["current_state"], "INTRO")

                gs_r4 = await client.post(
                    "/api/interview/start",
                    json={"company_id": "goldman-sachs", "round_number": 4, "interaction_mode": "voice"},
                    headers=headers,
                )
                self.assertEqual(gs_r4.status_code, 200)
                self.assertEqual(gs_r4.json()["round_type"], "behavioral")
                self.assertEqual(gs_r4.json()["current_state"], "INTRO")
