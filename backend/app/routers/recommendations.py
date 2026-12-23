"""
Module 9 + Module 18: PostgreSQL-Backed Recommendations & Personalization Router.
Preserves `GET /api/recommendations` list contract (`_id` alias) while exposing
full personalized bundle, refresh, budget tuning, and ablation evaluation endpoints.
"""

from datetime import datetime, timezone
from typing import Any
import uuid
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import APIRouter, Depends, HTTPException, Query

from app.bkt.service import DEFAULT_BKT, update_mastery
from app.database.postgres import get_db
from app.integrations.judge0_client import Judge0Client, TestCase
from app.models.candidate import CandidateProfile, SkillProfile
from app.models.oa import PerformanceHistory
from app.models.question import Question
from app.models.skill_intelligence import CandidateAttempt, Recommendation
from app.models.user import User
from app.recommendation.service import (
    generate_recommendations,
    generate_recommendations_bundle,
    recommendation_to_dict,
)
from app.routers.dependencies import get_current_user
from app.schemas.recommendations import RecommendationAction
from app.services.interview_engine.service import InterviewEngine
from app.services.oa_engine.coding_bank import CodingBank
from app.services.oa_engine.cs_mcq_bank import CSMCQBank
from app.services.personalization.ablation import run_ablation_comparison
from app.services.personalization.engine import personalize
from app.services.planner.service import PreparationPlanService
from app.services.skill_model.analytics import SkillAnalyticsService
from app.services.skill_model.elo import EloCalibrationService
from app.services.taxonomy_service import sync_user_taxonomy_skills
from app.services.hybrid.event_logger import record_attempt_event, sync_skill_bkt_fields
from app.services.hybrid.evidence import has_user_skill_evidence

router = APIRouter(prefix="/api/recommendations", tags=["recommendations"])


class RecommendationRefreshRequest(BaseModel):
    company_id: str | None = None
    topic: str | None = None
    difficulty: str | None = None
    daily_minutes: int | None = Field(default=None, ge=15, le=360)
    limit: int = Field(default=10, ge=1, le=30)
    ablation_mode: str | None = None


class SampleTestCasePayload(BaseModel):
    input: str = ""
    expected_output: str = ""


class RecommendationRunCodeRequest(BaseModel):
    question_id: str
    code: str
    language: str = "python"
    custom_stdin: str | None = None
    custom_test_cases: list[SampleTestCasePayload] | None = None


class RecommendationSubmitRequest(BaseModel):
    code: str = ""
    language: str = "python"
    selected_index: int | None = None
    time_spent_seconds: int = Field(default=60, ge=0, le=14400)
    marked_solved: bool | None = None
    error_tags: list[str] = Field(default_factory=list)
    plan_id: str | None = None
    plan_item_id: str | None = None


def _default_starter_code(title: str) -> dict[str, str]:
    safe_title = title.replace('"', "'")
    return {
        "python": (
            f"# Solution for: {safe_title}\n"
            "import sys\n\n"
            "def solve():\n"
            "    data = sys.stdin.read().strip().splitlines()\n"
            "    # Implement your solution here\n"
            "    pass\n\n"
            "if __name__ == '__main__':\n"
            "    solve()\n"
        ),
        "javascript": (
            f"// Solution for: {safe_title}\n"
            "const fs = require('fs');\n"
            "const input = fs.readFileSync(0, 'utf8').trim();\n"
            "// Implement your solution here\n"
        ),
        "c": (
            f"// Solution for: {safe_title}\n"
            "#include <stdio.h>\n"
            "#include <stdlib.h>\n"
            "#include <string.h>\n\n"
            "int main(void) {\n"
            "    // Read input from stdin and print output to stdout\n"
            "    return 0;\n"
            "}\n"
        ),
        "cpp": (
            f"// Solution for: {safe_title}\n"
            "#include <bits/stdc++.h>\n"
            "using namespace std;\n\n"
            "int main() {\n"
            "    ios::sync_with_stdio(false);\n"
            "    cin.tie(nullptr);\n"
            "    // Read input from stdin and print output to stdout\n"
            "    return 0;\n"
            "}\n"
        ),
        "java": (
            f"// Solution for: {safe_title}\n"
            "import java.io.*;\n"
            "import java.util.*;\n\n"
            "public class Main {\n"
            "    public static void main(String[] args) throws Exception {\n"
            "        BufferedReader br = new BufferedReader(new InputStreamReader(System.in));\n"
            "        // Read input from br and print output with System.out.println\n"
            "    }\n"
            "}\n"
        ),
    }


def _match_coding_bank(question_id: str, title: str | None = None):
    cb = CodingBank.get_by_id(question_id)
    if cb:
        return cb
    exact_id_map = {
        "1": "code-two-sum",
        "3": "code-longest-substring",
        "56": "code-merge-intervals",
        "53": "code-max-subarray",
        "560": "code-subarray-sum-k",
        "200": "code-number-of-islands",
        "669": "code-bst-range-trim",
        "33": "code-rotated-search",
        "20": "code-valid-parentheses",
        "198": "code-house-robber-dp",
        "322": "code-coin-change-dp",
        "207": "code-course-schedule",
        "70": "code-climbing-stairs",
        "121": "code-best-time-stock",
        "238": "code-product-except-self",
        "242": "code-valid-anagram",
        "3226": "code-bit-changes",
        "796": "code-rotate-string",
        "1598": "code-crawler-log",
        "2278": "code-percentage-letter",
        "1725": "code-largest-square-rect",
        "2085": "code-common-words-once",
        "2133": "code-check-matrix-all-nums",
        "1694": "code-reformat-phone",
        "1271": "code-hexspeak",
        "1030": "code-matrix-cells-dist",
        "2434": "code-robot-lex-smallest",
    }
    raw_qid = str(question_id or "").strip()
    if raw_qid in exact_id_map:
        matched = CodingBank.get_by_id(exact_id_map[raw_qid])
        if matched:
            return matched

    slug_map = {
        "two-sum": "code-two-sum",
        "longest-substring": "code-longest-substring",
        "merge-intervals": "code-merge-intervals",
        "maximum-subarray": "code-max-subarray",
        "max-subarray": "code-max-subarray",
        "subarray-sum": "code-subarray-sum-k",
        "number-of-islands": "code-number-of-islands",
        "trim-a-binary-search-tree": "code-bst-range-trim",
        "range-sum-of-bst": "code-bst-range-trim",
        "rotated-sorted-array": "code-rotated-search",
        "valid-parentheses": "code-valid-parentheses",
        "house-robber": "code-house-robber-dp",
        "coin-change": "code-coin-change-dp",
        "course-schedule": "code-course-schedule",
        "climbing-stairs": "code-climbing-stairs",
        "best-time-to-buy": "code-best-time-stock",
        "product-of-array": "code-product-except-self",
        "valid-anagram": "code-valid-anagram",
        "bit-changes": "code-bit-changes",
        "rotate-string": "code-rotate-string",
        "crawler-log": "code-crawler-log",
        "percentage-of-letter": "code-percentage-letter",
        "largest-square": "code-largest-square-rect",
        "common-words-with-one-occurrence": "code-common-words-once",
        "every-row-and-column": "code-check-matrix-all-nums",
        "reformat-phone": "code-reformat-phone",
        "hexspeak": "code-hexspeak",
        "matrix-cells-in-distance-order": "code-matrix-cells-dist",
        "lexicographically-smallest-string": "code-robot-lex-smallest",
    }
    low_qid = raw_qid.lower()
    low_title = (title or "").strip().lower()
    for kw, cb_id in slug_map.items():
        if kw in low_qid or kw.replace("-", " ") in low_title:
            matched = CodingBank.get_by_id(cb_id)
            if matched:
                return matched
    if low_title:
        for item in CodingBank.get_all():
            if item.title.lower() == low_title or low_title in item.title.lower():
                return item
    return None


@router.get("")
async def recommendations(
    company_id: str | None = None,
    daily_minutes: int | None = Query(default=None, ge=15, le=360),
    ablation_mode: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not await has_user_skill_evidence(db, user.id):
        return []
    rows = (
        await db.execute(
            select(Recommendation)
            .where(
                Recommendation.user_id == user.id,
                Recommendation.status.in_(["new", "saved"]),
            )
            .order_by(desc(Recommendation.generated_at), desc(Recommendation.score))
            .limit(20)
        )
    ).scalars().all()
    if not rows or company_id or daily_minutes or ablation_mode:
        try:
            return await generate_recommendations(
                db=db,
                user_id=user.id,
                company_id=company_id,
                daily_minutes=daily_minutes,
                ablation_mode=ablation_mode,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return [recommendation_to_dict(r) for r in rows]


@router.get("/personalized")
async def get_personalized_recommendations(
    company_id: str | None = "all",
    topic: str | None = None,
    difficulty: str | None = None,
    daily_minutes: int | None = Query(default=None, ge=15, le=360),
    limit: int = Query(default=12, ge=1, le=30),
    ablation_mode: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns rich Module 9 + Module 18 bundle: questions, budget telemetry, weak/forgotten topics, and plan weights."""
    try:
        return await personalize(
            db=db,
            user=user,
            company=company_id,
            daily_minutes=daily_minutes,
            limit=limit,
            ablation_mode=ablation_mode,
            persist=not (topic or difficulty),
            require_evidence=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/refresh")
async def refresh_recommendations(
    payload: RecommendationRefreshRequest | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Regenerates personalized recommendations and persists the updated daily knapsack set."""
    req = payload or RecommendationRefreshRequest()
    try:
        return await generate_recommendations_bundle(
            db=db,
            user_id=user.id,
            company_id=req.company_id,
            topic=req.topic,
            difficulty=req.difficulty,
            daily_minutes=req.daily_minutes,
            limit=req.limit,
            ablation_mode=req.ablation_mode,
            persist=True,
            require_evidence=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/ablation")
async def compare_recommendation_ablations(
    company_id: str | None = None,
    daily_minutes: int = Query(default=60, ge=15, le=360),
    limit: int = Query(default=10, ge=1, le=20),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Runs non-destructive Module 18 ablation comparison across configured recommendation policies."""
    return await run_ablation_comparison(
        db=db,
        user_id=user.id,
        company_id=company_id,
        daily_minutes=daily_minutes,
        limit=limit,
    )


@router.get("/{question_id}/problem")
async def get_recommended_problem_detail(
    question_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns full coding prompt, sample cases, starter code, or curated MCQ details for solving."""
    mcq = CSMCQBank.get_by_id(question_id)
    if mcq:
        return {
            "question_id": mcq.id,
            "question_type": "mcq",
            "title": f"{mcq.topic} Concept Check",
            "difficulty": mcq.difficulty,
            "topics": [mcq.topic],
            "companies": [f"{mcq.category} Fundamentals"],
            "leetcode_url": None,
            "has_executable_tests": False,
            "description": mcq.question,
            "constraints": [
                "Select the best single-choice option and submit to update your skill profile.",
                "Instant technical explanation is revealed immediately after submission.",
            ],
            "options": mcq.options,
            "starter_code": {},
            "visible_test_cases": [],
        }

    q_row = (
        await db.execute(
            select(Question).where(
                or_(Question.question_id == question_id, Question.question_key == question_id)
            )
        )
    ).scalars().first()
    rec_row = (
        await db.execute(
            select(Recommendation).where(
                Recommendation.user_id == user.id,
                or_(Recommendation.question_id == question_id, Recommendation.id == question_id),
            )
        )
    ).scalars().first()

    title = (q_row.title if q_row else None) or (rec_row.title if rec_row else None)
    cb = _match_coding_bank(q_row.question_id if q_row else question_id, title=title)
    if not q_row and not rec_row and not cb:
        raise HTTPException(status_code=404, detail="Problem not found")

    final_title = (cb.title if cb else None) or title or question_id
    topics = (q_row.topics if q_row and q_row.topics else None) or (cb.topics if cb else None) or ([rec_row.topic] if rec_row else ["Algorithms"])
    difficulty = (q_row.difficulty if q_row else None) or (cb.difficulty if cb else None) or (rec_row.difficulty if rec_row else "Medium")
    companies = (q_row.companies if q_row and q_row.companies else None) or (cb.companies if cb else None) or ([rec_row.company] if rec_row and rec_row.company else [])

    merged_starter = {**_default_starter_code(final_title), **(cb.starter_code if cb and cb.starter_code else {})}

    # Build rich statement & constraints even for long-tail catalog questions
    if cb:
        description_text = cb.description
        constraints_list = cb.constraints
    else:
        kp_lines = [str(k).strip() for k in (getattr(q_row, "key_points", None) or []) if str(k).strip()]
        kp_section = ("\n\nInterview Context:\n- " + "\n- ".join(kp_lines)) if kp_lines else ""
        acc_note = (
            f"\nHistorical Acceptance Rate: {round(float(q_row.acceptance_rate_percent), 1)}%"
            if q_row and q_row.acceptance_rate_percent
            else ""
        )
        description_text = (
            f"Problem: {final_title} ({difficulty})\n"
            f"Core Topics: {', '.join(topics[:5])}\n\n"
            f"Objective:\n"
            f"Implement an optimal algorithm in Python, JavaScript, Java, C++, or C reading inputs from Standard Input (stdin) "
            f"and printing results cleanly to Standard Output (stdout).{kp_section}{acc_note}\n\n"
            f"Note: Use the LeetCode link (if attached) for full multi-paragraph examples, or add your own sample input/output below to test directly in the sandbox."
        )
        constraints_list = [
            "Analyze time complexity and edge cases (empty/single inputs, bounds).",
            "Read from stdin and print answer to stdout matching expected format.",
        ]

    return {
        "question_id": q_row.question_id if q_row else (cb.id if cb else question_id),
        "question_type": "coding",
        "title": final_title,
        "difficulty": difficulty,
        "topics": topics,
        "companies": companies,
        "leetcode_url": q_row.leetcode_url if q_row else None,
        "frequency_percent": q_row.frequency_percent if q_row else None,
        "acceptance_rate_percent": q_row.acceptance_rate_percent if q_row else None,
        "has_executable_tests": bool(cb),
        "description": description_text,
        "constraints": constraints_list,
        "starter_code": merged_starter,
        "visible_test_cases": (
            [{"input": tc.input, "expected_output": tc.expected_output} for tc in cb.visible_test_cases]
            if cb
            else [{"input": "", "expected_output": ""}]
        ),
    }


@router.post("/run-code")
async def run_recommended_problem_code(
    payload: RecommendationRunCodeRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Executes candidate code safely in isolated Judge0Client sandbox."""
    q_row = (
        await db.execute(select(Question).where(Question.question_id == payload.question_id))
    ).scalars().first()
    cb = _match_coding_bank(payload.question_id, title=q_row.title if q_row else None)

    if payload.custom_test_cases:
        tcs = [
            TestCase(input=tc.input, expected_output=tc.expected_output, is_hidden=False, weight=1.0)
            for tc in payload.custom_test_cases
        ]
        res = await Judge0Client.execute_code(
            code=payload.code,
            language=payload.language,
            test_cases=tcs,
        )
        return {
            "mode": "sample_tests",
            "status": res.status,
            "test_cases_passed": res.test_cases_passed,
            "total_test_cases": res.total_test_cases,
            "partial_score": res.partial_score,
            "execution_time_ms": res.execution_time_ms,
            "details": res.details,
        }

    if payload.custom_stdin is not None or not cb:
        tcs = [TestCase(input=payload.custom_stdin or "", expected_output="")]
        res = await Judge0Client.execute_code(
            code=payload.code,
            language=payload.language,
            test_cases=tcs,
        )
        return {
            "mode": "custom_stdin",
            "status": res.status,
            "test_cases_passed": res.test_cases_passed,
            "total_test_cases": res.total_test_cases,
            "execution_time_ms": res.execution_time_ms,
            "details": res.details,
        }

    res = await Judge0Client.execute_code(
        code=payload.code,
        language=payload.language,
        test_cases=cb.visible_test_cases,
    )
    return {
        "mode": "sample_tests",
        "status": res.status,
        "test_cases_passed": res.test_cases_passed,
        "total_test_cases": res.total_test_cases,
        "partial_score": res.partial_score,
        "execution_time_ms": res.execution_time_ms,
        "details": res.details,
    }


@router.post("/{question_id}/submit-attempt")
async def submit_recommended_problem_attempt(
    question_id: str,
    payload: RecommendationSubmitRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Grades or records a recommended problem attempt and deterministically updates:
    - CandidateAttempt & PerformanceHistory
    - BKT SkillProfile mastery across the problem's taxonomy topics
    - Elo CandidateRating, QuestionRating, & RatingHistory
    - ErrorTag records on failed attempts
    - CandidateProfile totals & marks Recommendation status = 'completed'
    """
    now = datetime.now(timezone.utc)
    mcq = CSMCQBank.get_by_id(question_id)
    q_row = (
        await db.execute(
            select(Question).where(
                or_(Question.question_id == question_id, Question.question_key == question_id)
            )
        )
    ).scalars().first()
    rec_rows = (
        await db.execute(
            select(Recommendation).where(
                Recommendation.user_id == user.id,
                or_(Recommendation.question_id == question_id, Recommendation.id == question_id),
            )
        )
    ).scalars().all()
    rec_first = rec_rows[0] if rec_rows else None
    title = (mcq.topic if mcq else None) or (q_row.title if q_row else None) or (rec_first.title if rec_first else None)
    cb = None if mcq else _match_coding_bank(q_row.question_id if q_row else question_id, title=title)

    if not mcq and not q_row and not rec_first and not cb:
        raise HTTPException(status_code=404, detail="Recommended problem not found")

    topics = (
        ([mcq.topic] if mcq else None)
        or (q_row.topics if q_row and q_row.topics else None)
        or (cb.topics if cb else None)
        or ([rec_first.topic] if rec_first else ["Algorithms"])
    )
    difficulty = (
        (mcq.difficulty if mcq else None)
        or (q_row.difficulty if q_row else None)
        or (cb.difficulty if cb else None)
        or (rec_first.difficulty if rec_first else "Medium")
    )
    primary_topic_name = str(topics[0] if topics else "Arrays")
    companies = (
        (q_row.companies if q_row and q_row.companies else None)
        or (cb.companies if cb else None)
        or ([rec_first.company] if rec_first and rec_first.company else [])
    )
    company_name = str(companies[0]) if companies else None

    exec_summary: dict[str, Any] | None = None
    mcq_feedback: dict[str, Any] | None = None
    if mcq and payload.selected_index is not None:
        is_correct = int(payload.selected_index) == int(mcq.correct_index)
        observed_score = 1.0 if is_correct else 0.0
        verdict = "Accepted" if is_correct else "Wrong Answer"
        mcq_feedback = {
            "selected_index": int(payload.selected_index),
            "correct_index": int(mcq.correct_index),
            "explanation": mcq.explanation,
        }
    elif cb and payload.code.strip() and payload.marked_solved is None:
        all_cases = list(cb.visible_test_cases) + list(cb.hidden_test_cases)
        exec_res = await Judge0Client.execute_code(
            code=payload.code,
            language=payload.language,
            test_cases=all_cases,
        )
        is_correct = exec_res.test_cases_passed == exec_res.total_test_cases and exec_res.total_test_cases > 0
        observed_score = float(exec_res.partial_score)
        verdict = exec_res.status
        exec_summary = {
            "status": exec_res.status,
            "test_cases_passed": exec_res.test_cases_passed,
            "total_test_cases": exec_res.total_test_cases,
            "partial_score": exec_res.partial_score,
            "execution_time_ms": exec_res.execution_time_ms,
        }
    else:
        if payload.marked_solved is None:
            raise HTTPException(
                status_code=400,
                detail="Provide code for test-case grading or specify marked_solved=true/false.",
            )
        is_correct = bool(payload.marked_solved)
        observed_score = 1.0 if is_correct else 0.0
        verdict = "Accepted" if is_correct else "Needs Practice"

    mapped = InterviewEngine._map_topic_to_taxonomy(primary_topic_name)
    canonical_tid = mapped[0][0] if mapped else primary_topic_name.lower().replace(" ", "-")
    canonical_tname = mapped[0][1] if mapped else primary_topic_name
    canonical_cat = mapped[0][2] if mapped else "DSA"

    attempt_id = str(uuid.uuid4())
    resolved_qid = mcq.id if mcq else (q_row.question_id if q_row else (cb.id if cb else question_id))
    attempt = CandidateAttempt(
        id=attempt_id,
        user_id=user.id,
        question_id=resolved_qid,
        company=company_name,
        topic=primary_topic_name,
        topic_id=canonical_tid,
        difficulty=difficulty,
        correct=is_correct,
        time_taken=float(payload.time_spent_seconds),
        attempts=1,
        error_tags_list=payload.error_tags or ([] if is_correct else [verdict]),
        source_type="recommendation_solver",
        timestamp=now,
    )
    db.add(attempt)

    # Update BKT skill mastery across matched taxonomy topics
    await sync_user_taxonomy_skills(db, user.id)
    updated_skills: list[dict[str, Any]] = []
    seen_tids: set[str] = set()
    for t_str in topics[:3]:
        t_maps = InterviewEngine._map_topic_to_taxonomy(str(t_str))
        tid_i, tname_i, cat_i = t_maps[0] if t_maps else (canonical_tid, canonical_tname, canonical_cat)
        if tid_i in seen_tids:
            continue
        seen_tids.add(tid_i)
        sp = (
            await db.execute(
                select(SkillProfile).where(SkillProfile.user_id == user.id, SkillProfile.topic_id == tid_i)
            )
        ).scalars().first()
        prior = float(sp.mastery_probability or 0.35) if sp else 0.35
        post = update_mastery(prior, is_correct, DEFAULT_BKT)
        if sp:
            sync_skill_bkt_fields(sp, post)
            sp.attempts = int(sp.attempts or 0) + 1
            sp.updated_at = now
        else:
            db.add(
                SkillProfile(
                    user_id=user.id,
                    topic_id=tid_i,
                    topic_name=tname_i,
                    category=cat_i,
                    mastery_probability=post,
                    bkt_mastery=post,
                    proficiency=post,
                    attempts=1,
                    updated_at=now,
                )
            )
        updated_skills.append({
            "topic_id": tid_i,
            "topic": tname_i,
            "prior_mastery": round(prior, 4),
            "new_mastery": round(post, 4),
        })

    # Elo rating update + duplicate attempt guard
    elo_update = await EloCalibrationService.record_attempt_elo(
        db=db,
        user_id=user.id,
        question_id=resolved_qid,
        attempt_id=attempt_id,
        observed_score=observed_score,
        difficulty=difficulty,
        topic_id=canonical_tid,
    )

    # ErrorTag logging for repeated mistake analytics
    err_tags_rec: list[str] = []
    if not is_correct:
        err_tags_rec = list(payload.error_tags or [verdict or "wrong_answer"])
        await SkillAnalyticsService.log_error_tags(
            db=db,
            user_id=user.id,
            attempt_id=attempt_id,
            question_id=resolved_qid,
            topic_id=canonical_tid,
            tags=err_tags_rec,
        )

    await record_attempt_event(
        db,
        user_id=user.id,
        item_id=resolved_qid,
        item_type="cs_mcq" if mcq else "coding",
        source="recommended",
        session_id=payload.plan_id,
        ts=now,
        verdict=verdict,
        score=observed_score,
        partial=observed_score,
        time_s=float(payload.time_spent_seconds) if payload.time_spent_seconds else None,
        n_submissions=1,
        error_tags=err_tags_rec,
        topic_id=canonical_tid,
        difficulty=difficulty,
        company_id=company_name,
        source_event_key=f"rec:{attempt_id}",
    )

    from app.config.settings import get_settings as _get_app_settings
    if _get_app_settings().resolved_recommender_policy != "baseline":
        from app.services.hybrid.recommender import refresh_user_proficiencies
        await refresh_user_proficiencies(db, user.id, company_id=company_name)

    # Unified PerformanceHistory log
    db.add(
        PerformanceHistory(
            user_id=user.id,
            event_type="practice_problem",
            reference_id=attempt_id,
            company_id=company_name,
            topic_id=canonical_tid,
            score=round(observed_score * 100.0, 2),
            accuracy=round(observed_score * 100.0, 2),
            time_spent_seconds=int(payload.time_spent_seconds),
            details={
                "question_id": resolved_qid,
                "title": title or resolved_qid,
                "difficulty": difficulty,
                "topic": primary_topic_name,
                "verdict": verdict,
                "correct": is_correct,
            },
            ts=now,
        )
    )

    # CandidateProfile SQL aggregate update
    agg_row = (
        await db.execute(
            select(
                func.count(CandidateAttempt.id).label("total"),
                func.sum(case((CandidateAttempt.correct.is_(True), 1), else_=0)).label("solved"),
                func.avg(CandidateAttempt.time_taken).label("avg_time"),
            ).where(CandidateAttempt.user_id == user.id)
        )
    ).first()
    total_cnt = int(agg_row.total or 0) + 1
    solved_cnt = int(agg_row.solved or 0) + (1 if is_correct else 0)

    prof = (
        await db.execute(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
    ).scalars().first()
    if not prof:
        prof = CandidateProfile(user_id=user.id)
        db.add(prof)
    prof.questions_attempted = max(int(prof.questions_attempted or 0) + 1, total_cnt)
    prof.questions_solved = max(int(prof.questions_solved or 0) + (1 if is_correct else 0), solved_cnt)
    prof.accuracy = round((prof.questions_solved / prof.questions_attempted) * 100.0, 2) if prof.questions_attempted else 0.0
    prof.updated_at = now

    # Mark matching active recommendation rows completed when solved
    if is_correct:
        for rr in rec_rows:
            rr.status = "completed"

    # Also mark PreparationPlan item & parent day complete when launched from Weekly Roadmap
    if payload.plan_id and payload.plan_item_id:
        from sqlalchemy.orm.attributes import flag_modified
        from app.models.planner import PreparationPlan

        plan = (
            await db.execute(
                select(PreparationPlan).where(
                    PreparationPlan.id == payload.plan_id,
                    PreparationPlan.user_id == user.id,
                )
            )
        ).scalars().first()
        if plan:
            done_set = set(plan.completed_tasks or [])
            if is_correct:
                done_set.add(payload.plan_item_id)
            roadmap = list(plan.weekly_roadmap or [])
            for week in roadmap:
                for day in week.get("days") or []:
                    day_items = day.get("items") or []
                    for di in day_items:
                        if di.get("item_id") == payload.plan_item_id and is_correct:
                            di["completed"] = True
                            di["last_verdict"] = verdict
                    if day_items and all(di.get("completed") for di in day_items):
                        day["completed"] = True
                        if day.get("task_id"):
                            done_set.add(day["task_id"])
            plan.completed_tasks = sorted(done_set)
            plan.weekly_roadmap = roadmap
            flag_modified(plan, "weekly_roadmap")

    await db.commit()

    # Non-blocking plan regeneration check if mastery moved materially
    try:
        await PreparationPlanService.maybe_regenerate_after_event(
            db=db,
            user_id=user.id,
            company_id=company_name,
            trigger_reason="practice_problem_solved",
        )
    except Exception:
        pass

    return {
        "attempt_id": attempt_id,
        "question_id": resolved_qid,
        "question_type": "mcq" if mcq else "coding",
        "correct": is_correct,
        "verdict": verdict,
        "observed_score": observed_score,
        "execution": exec_summary,
        "mcq_feedback": mcq_feedback,
        "updated_skills": updated_skills,
        "elo_update": elo_update,
    }


@router.post("/{recommendation_id}/dismiss")
async def dismiss(
    recommendation_id: str,
    payload: RecommendationAction | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rec = (
        await db.execute(
            select(Recommendation).where(
                Recommendation.id == recommendation_id,
                Recommendation.user_id == user.id,
            )
        )
    ).scalars().first()
    if not rec:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    rec.status = "dismissed"
    await db.commit()
    return {"status": "dismissed"}


@router.post("/{recommendation_id}/save")
async def save(
    recommendation_id: str,
    payload: RecommendationAction | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rec = (
        await db.execute(
            select(Recommendation).where(
                Recommendation.id == recommendation_id,
                Recommendation.user_id == user.id,
            )
        )
    ).scalars().first()
    if not rec:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    rec.status = "saved"
    await db.commit()
    return {"status": "saved"}
