"""
Module 4: Realistic Online Assessment (OA) Simulation Router.
Adhering to AGENTS.md Section 5.6 and Implementation_Plan.md Module 4:
- Server-authoritative timer (start_ts, deadline, late submission rejection)
- Dynamic blueprint based on company hiring intelligence
- Coding execution sandbox (Judge0 CE client with isolated fallback)
- Parametric guaranteed-correct aptitude bank
- Curated CS fundamentals MCQs
- Anti-cheat integrity event logging (tab switches, paste)
- SQL telemetry metrics & BKT skill profile updates
"""

from datetime import datetime, timedelta, timezone
import logging
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.postgres import get_db
from app.integrations.judge0_client import Judge0Client
from app.models.company import Company
from app.models.oa import OAAttempt, OAQuestionResult
from app.models.user import User
from app.routers.dependencies import get_current_user
from app.services.collection.company_mapper import CompanyMapper
from app.services.oa_engine.aptitude_bank import AptitudeBank
from app.services.oa_engine.coding_bank import CodingBank
from app.services.oa_engine.cs_mcq_bank import CSMCQBank
from app.services.oa_engine.evaluator import OAEvaluator, OASubmitPayload
from app.services.oa_engine.selector import OASelector
from app.services.planner.service import PreparationPlanService

logger = logging.getLogger("uvicorn")

router = APIRouter(prefix="/api/oa", tags=["Module 4 - Realistic OA Simulation"])


class OAStartRequest(BaseModel):
    company_id: str | None = Field(None, description="Target company slug (e.g. 'amazon', 'google')")
    coding_count: int | None = Field(None, ge=1, le=5)
    aptitude_count: int | None = Field(None, ge=0, le=20)
    cs_mcq_count: int | None = Field(None, ge=0, le=20)
    duration_minutes: int | None = Field(None, ge=15, le=180)


class RunCodeRequest(BaseModel):
    question_id: str
    code: str
    language: str = "python"


class IntegrityEventRequest(BaseModel):
    event_type: str = Field(..., description="'tab_switch', 'window_blur', 'paste_event'")
    details: str | None = None


@router.post("/start")
async def start_oa_assessment(
    payload: OAStartRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Starts a new personalized OA simulation.
    Configures company-specific blueprint, selects questions via scoring formula + MMR,
    and sets server-authoritative start_ts and deadline.
    """
    user_id = user["id"]
    company_slug = payload.company_id

    # Resolve company name
    company_name = None
    if company_slug:
        norm_name, norm_slug = CompanyMapper.map_company_name(company_slug)
        company_slug = norm_slug
        company_name = norm_name

    # 1. Blueprint resolution
    blueprint = await OASelector.get_company_blueprint(db, company_slug)
    if payload.coding_count is not None:
        blueprint["coding_count"] = payload.coding_count
    if payload.aptitude_count is not None:
        blueprint["aptitude_count"] = payload.aptitude_count
    if payload.cs_mcq_count is not None:
        blueprint["cs_mcq_count"] = payload.cs_mcq_count
    if payload.duration_minutes is not None:
        blueprint["duration_minutes"] = payload.duration_minutes

    duration_mins = blueprint.get("duration_minutes", 60)

    # 2. Question selection
    selected_bundle = await OASelector.select_assessment_questions(
        db=db,
        user_id=user_id,
        company_slug=company_slug,
        blueprint=blueprint,
    )

    # 3. Server-authoritative timer setup
    now = datetime.now(timezone.utc)
    deadline = now + timedelta(minutes=duration_mins)

    attempt = OAAttempt(
        user_id=user_id,
        company_id=company_slug,
        company_name=company_name or (company_slug.title() if company_slug else "Standard Technical Mock"),
        blueprint=blueprint,
        start_ts=now,
        deadline=deadline,
        status="in_progress",
        question_ids=selected_bundle["all_question_ids"],
        integrity_log=[],
    )
    db.add(attempt)
    await db.commit()
    await db.refresh(attempt)

    return {
        "attempt_id": attempt.id,
        "company_id": attempt.company_id,
        "company_name": attempt.company_name,
        "blueprint": blueprint,
        "start_ts": now.isoformat(),
        "deadline": deadline.isoformat(),
        "duration_minutes": duration_mins,
        "server_now": now.isoformat(),
        "total_questions": len(selected_bundle["all_question_ids"]),
    }


@router.get("/attempts")
async def list_oa_attempts(
    company_id: str | None = None,
    limit: int = 25,
    user: Any = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Lists stored Online Assessment attempts (optionally filtered by company_id) for company round history."""
    uid = user["id"] if isinstance(user, dict) else user.id
    stmt = select(OAAttempt).where(OAAttempt.user_id == uid)
    if company_id:
        stmt = stmt.where(OAAttempt.company_id == company_id.lower())
    rows = (await db.execute(stmt.order_by(OAAttempt.created_at.desc()).limit(min(50, max(1, limit))))).scalars().all()
    return {
        "attempts": [
            {
                "attempt_id": a.id,
                "company_id": a.company_id,
                "company_name": a.company_name,
                "status": a.status,
                "score": round(float(a.score or 0.0), 1),
                "total_possible": round(float(a.total_possible_score or 100.0), 1),
                "accuracy": round(float(a.accuracy or 0.0), 1),
                "time_spent_seconds": a.time_spent_seconds or 0,
                "created_at": a.created_at.isoformat() if a.created_at else None,
                "submitted_at": a.submitted_at.isoformat() if a.submitted_at else None,
            }
            for a in rows
        ]
    }


@router.get("/{attempt_id}")
async def get_oa_assessment(
    attempt_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Retrieves the assessment questions for the candidate room.
    Omites hidden test cases and answer keys to protect assessment integrity.
    """
    attempt = await db.get(OAAttempt, attempt_id)
    if not attempt or attempt.user_id != user["id"]:
        raise HTTPException(status_code=404, detail="Assessment attempt not found.")

    now = datetime.now(timezone.utc)
    server_deadline = attempt.deadline.replace(tzinfo=timezone.utc) if attempt.deadline.tzinfo is None else attempt.deadline
    time_remaining_sec = max(0, int((server_deadline - now).total_seconds()))

    # Build sanitized question list
    coding_list: list[dict[str, Any]] = []
    aptitude_list: list[dict[str, Any]] = []
    cs_mcq_list: list[dict[str, Any]] = []

    for q_id in (attempt.question_ids or []):
        # 1. Coding Problem
        if q_id.startswith("code-"):
            prob = CodingBank.get_by_id(q_id)
            if prob:
                from app.routers.recommendations import _default_starter_code

                merged_starter = {**_default_starter_code(prob.title), **(prob.starter_code or {})}
                coding_list.append({
                    "id": prob.id,
                    "section": "coding",
                    "title": prob.title,
                    "difficulty": prob.difficulty,
                    "topics": prob.topics,
                    "description": prob.description,
                    "constraints": prob.constraints,
                    "starter_code": merged_starter,
                    "visible_test_cases": [
                        {"input": tc.input, "expected_output": tc.expected_output}
                        for tc in prob.visible_test_cases
                    ],
                })

        # 2. Aptitude Question
        elif q_id.startswith("apt-"):
            # Reconstruct or generate deterministic options
            apt_sample = AptitudeBank.sample_aptitude_set(count=10, seed=42)
            matched_apt = next((a for a in apt_sample if a.id == q_id), None)
            if not matched_apt:
                matched_apt = AptitudeBank.generate_work_and_time(seed=abs(hash(q_id)) % 10000)
            aptitude_list.append({
                "id": q_id,
                "section": "aptitude",
                "topic": matched_apt.topic,
                "subtopic": matched_apt.subtopic,
                "difficulty": matched_apt.difficulty,
                "question": matched_apt.question,
                "options": matched_apt.options,
                # Note: correct_index is withheld during the assessment!
            })

        # 3. CS MCQ Question
        elif q_id.startswith("cs-"):
            cs_q = next((c for c in CSMCQBank.get_all_questions() if c.id == q_id), None)
            if cs_q:
                cs_mcq_list.append({
                    "id": cs_q.id,
                    "section": "cs_mcq",
                    "topic": cs_q.topic,
                    "difficulty": cs_q.difficulty,
                    "question": cs_q.question,
                    "options": cs_q.options,
                    # Note: correct_index is withheld during the assessment!
                })

    return {
        "attempt_id": attempt.id,
        "company_id": attempt.company_id,
        "company_name": attempt.company_name,
        "blueprint": attempt.blueprint,
        "status": attempt.status,
        "start_ts": attempt.start_ts.isoformat(),
        "deadline": server_deadline.isoformat(),
        "server_now": now.isoformat(),
        "time_remaining_seconds": time_remaining_sec,
        "sections": {
            "coding": coding_list,
            "aptitude": aptitude_list,
            "cs_mcq": cs_mcq_list,
        },
    }


@router.post("/{attempt_id}/run-code")
async def run_code_against_visible_tests(
    attempt_id: str,
    payload: RunCodeRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Executes code inside the candidate editor against visible test cases.
    """
    attempt = await db.get(OAAttempt, attempt_id)
    if not attempt or attempt.user_id != user["id"]:
        raise HTTPException(status_code=404, detail="Assessment attempt not found.")

    prob = CodingBank.get_by_id(payload.question_id)
    if not prob:
        raise HTTPException(status_code=404, detail="Coding problem not found.")

    res = await Judge0Client.execute_code(
        code=payload.code,
        language=payload.language,
        test_cases=prob.visible_test_cases,
    )
    return {
        "status": res.status,
        "test_cases_passed": res.test_cases_passed,
        "total_test_cases": res.total_test_cases,
        "partial_score": res.partial_score,
        "execution_time_ms": res.execution_time_ms,
        "details": res.details,
    }


@router.post("/{attempt_id}/log-integrity")
async def log_integrity_event(
    attempt_id: str,
    payload: IntegrityEventRequest,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Logs browser integrity telemetry (tab switches, focus loss, paste events).
    Adheres to Module 4: Log only, no auto-fail.
    """
    attempt = await db.get(OAAttempt, attempt_id)
    if not attempt or attempt.user_id != user["id"]:
        raise HTTPException(status_code=404, detail="Assessment attempt not found.")

    event = {
        "event_type": payload.event_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "details": payload.details or "",
    }
    current_log = list(attempt.integrity_log or [])
    current_log.append(event)
    attempt.integrity_log = current_log
    await db.commit()

    return {"status": "logged", "total_events": len(current_log)}


@router.post("/{attempt_id}/submit")
async def submit_oa_assessment(
    attempt_id: str,
    payload: OASubmitPayload,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Submits the assessment for auto-evaluation.
    Enforces server timer, evaluates test cases, computes SQL metrics,
    applies BKT updates, and logs to performance_history.
    """
    attempt = await db.get(OAAttempt, attempt_id)
    if not attempt or attempt.user_id != user["id"]:
        raise HTTPException(status_code=404, detail="Assessment attempt not found.")

    try:
        evaluation = await OAEvaluator.evaluate_attempt(db, attempt_id, payload)
        try:
            await PreparationPlanService.maybe_regenerate_after_event(
                db=db,
                user_id=user["id"],
                company_id=attempt.company_id,
                trigger_reason="mock_oa_completed",
            )
        except Exception as plan_exc:
            logger.warning(f"Non-blocking preparation plan regeneration skipped after OA {attempt_id}: {plan_exc}")
        return evaluation
    except Exception as e:
        logger.error(f"Error evaluating OA attempt {attempt_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Assessment evaluation failed: {str(e)}")


@router.get("/{attempt_id}/results")
async def get_oa_results(
    attempt_id: str,
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Retrieves full post-assessment performance report, scorecard,
    section breakdowns, solutions review, and LLM feedback summary.
    """
    attempt = await db.get(OAAttempt, attempt_id)
    if not attempt or attempt.user_id != user["id"]:
        raise HTTPException(status_code=404, detail="Assessment attempt not found.")

    # Fetch individual question results
    results_query = (
        select(OAQuestionResult)
        .where(OAQuestionResult.attempt_id == attempt_id)
        .order_by(OAQuestionResult.created_at.asc())
    )
    res = await db.execute(results_query)
    question_results = res.scalars().all()

    return {
        "attempt_id": attempt.id,
        "company_id": attempt.company_id,
        "company_name": attempt.company_name,
        "status": attempt.status,
        "score": attempt.score,
        "total_possible": attempt.total_possible_score,
        "accuracy": attempt.accuracy,
        "time_spent_seconds": attempt.time_spent_seconds,
        "start_ts": attempt.start_ts.isoformat(),
        "submitted_at": attempt.submitted_at.isoformat() if attempt.submitted_at else None,
        "metrics": attempt.metrics_summary,
        "llm_summary": attempt.llm_summary,
        "integrity_events_count": len(attempt.integrity_log or []),
        "question_results": [
            {
                "id": qr.id,
                "question_id": qr.question_id,
                "section": qr.section,
                "title": qr.title,
                "topic": qr.topic,
                "difficulty": qr.difficulty,
                "user_answer": qr.user_answer,
                "is_correct": qr.is_correct,
                "partial_score": qr.partial_score,
                "score_awarded": qr.score_awarded,
                "max_score": qr.max_score,
                "time_spent_seconds": qr.time_spent_seconds,
                "test_cases_passed": qr.test_cases_passed,
                "total_test_cases": qr.total_test_cases,
                "verdict": qr.verdict,
            }
            for qr in question_results
        ],
    }
