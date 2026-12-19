import asyncio
import sys

from app.database.postgres import AsyncSessionLocal, engine
from app.database.init_db import init_db
from app.models.collection import InterviewExperience
from app.models.oa import OAAttempt
from app.models.user import User
from app.services.collection.experience_service import (
    ExperienceSubmissionRequest,
    ExperienceSubmissionService,
    RoundSubmission,
)
from app.services.oa_engine.evaluator import OAEvaluator, OASubmitPayload, QuestionAnswerSubmission
from app.services.oa_engine.selector import OASelector


async def run_e2e_tests():
    print("--- 1. Initializing DB Schema ---")
    await init_db()
    print("Database initialized.")

    async with AsyncSessionLocal() as session:
        print("\n--- 2. Testing Module 3: Experience Submission & PII Scrubbing ---")
        req = ExperienceSubmissionRequest(
            company_name="Amazon",
            role="Software Development Engineer - 1",
            batch_or_year="2025",
            difficulty_rating="Medium",
            offer_status="Offered",
            experience_summary=(
                "Interview experience at Amazon. Contact me at student.amazon@university.edu or +91 9988776655. "
                "The OA round had 2 questions on arrays and sliding window. Both test cases passed within 40 minutes."
            ),
            rounds=[
                RoundSubmission(
                    round_name="Round 1: Online Assessment",
                    round_type="OA",
                    questions=["Two Sum Target Indices", "Longest Substring Without Repeating Characters"],
                    topics=["Arrays", "Sliding Window"],
                    difficulty="Medium",
                    what_is_asked="Optimal O(N) lookup and space complexity",
                    tips="Cover edge cases like negative numbers and duplicates",
                ),
            ],
        )

        result = await ExperienceSubmissionService.submit_candidate_experience(
            db=session,
            payload=req,
            user_id=None,
        )
        print(f"Submission status: {result['status']}, experience_id: {result['experience_id']}")
        assert result["status"] in ["success", "duplicate_detected"]
        exp_id = result["experience_id"]

        exp = await session.get(InterviewExperience, exp_id)
        assert exp is not None
        assert "student.amazon@university.edu" not in exp.experience_summary
        assert "[REDACTED_EMAIL]" in exp.experience_summary
        print(f"PII scrubbed successfully: '{exp.experience_summary[:80]}...'")

        if exp.status == "pending":
            print("\n--- 3. Testing Module 3: Approval and Incremental Recomputation ---")
            app_res = await ExperienceSubmissionService.approve_experience(session, exp_id)
            print(f"Approval result: {app_res['message']}")
            assert app_res["status"] == "approved"

        print("\n--- 4. Testing Module 4: OA Blueprint & Question Selection ---")
        blueprint = await OASelector.get_company_blueprint(session, "amazon")
        print(f"Amazon OA blueprint: {blueprint}")
        assert blueprint["coding_count"] >= 2
        assert blueprint["aptitude_count"] >= 4
        assert blueprint["cs_mcq_count"] >= 4

        bundle = await OASelector.select_assessment_questions(
            db=session,
            user_id=None,
            company_slug="amazon",
            blueprint=blueprint,
        )
        print(f"Selected questions: Coding={len(bundle['coding_problems'])}, Aptitude={len(bundle['aptitude_questions'])}, CS={len(bundle['cs_mcqs'])}")
        assert len(bundle["coding_problems"]) == blueprint["coding_count"]
        assert len(bundle["aptitude_questions"]) == blueprint["aptitude_count"]
        assert len(bundle["cs_mcqs"]) == blueprint["cs_mcq_count"]

        print("\n--- 5. Testing Module 4: OA Evaluation, Timer & Telemetry ---")
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        
        # Ensure test user exists
        test_user = await session.get(User, "test-oa-user-123")
        if not test_user:
            test_user = User(
                id="test-oa-user-123",
                email="test.candidate@prepai.dev",
                name="OA Test Candidate",
                password_hash="dummy_hash_for_test",
            )
            session.add(test_user)
            await session.commit()

        attempt = OAAttempt(
            user_id="test-oa-user-123",
            company_id="amazon",
            company_name="Amazon",
            blueprint=blueprint,
            start_ts=now,
            deadline=now,
            status="in_progress",
            question_ids=bundle["all_question_ids"],
            integrity_log=[{"event_type": "tab_switch", "timestamp": now.isoformat()}],
        )
        session.add(attempt)
        await session.commit()
        await session.refresh(attempt)

        payload = OASubmitPayload(
            answers=[
                QuestionAnswerSubmission(
                    question_id=bundle["coding_problems"][0].id,
                    section="coding",
                    answer_or_code=bundle["coding_problems"][0].starter_code.get("python", ""),
                    language="python",
                    time_spent_seconds=600,
                ),
                QuestionAnswerSubmission(
                    question_id=bundle["aptitude_questions"][0].id,
                    section="aptitude",
                    answer_or_code="0",
                    time_spent_seconds=45,
                ),
                QuestionAnswerSubmission(
                    question_id=bundle["cs_mcqs"][0].id,
                    section="cs_mcq",
                    answer_or_code=str(bundle["cs_mcqs"][0].correct_index),
                    time_spent_seconds=30,
                ),
            ],
            integrity_events=[],
        )

        eval_res = await OAEvaluator.evaluate_attempt(session, attempt.id, payload)
        print(f"Evaluated Attempt Score: {eval_res['score']} / {eval_res['total_possible']} ({eval_res['accuracy']}% accuracy)")
        print(f"Feedback summary: {eval_res['feedback_summary']}")
        assert "score" in eval_res
        assert "metrics" in eval_res
        assert len(eval_res["feedback_summary"]) > 20
        print("\nAll Module 3 and Module 4 end-to-end tests PASSED successfully!")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run_e2e_tests())
