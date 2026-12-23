from datetime import datetime, timezone
import logging
from typing import Any
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import and_, case, delete, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.postgres import get_db
from app.models.candidate import CandidateProfile, CandidateTargetCompany, SkillProfile
from app.models.company import Company
from app.models.diagnostic import DiagnosticQuestion
from app.models.interview import TechnicalInterview
from app.models.oa import OAAttempt, OAQuestionResult, PerformanceHistory
from app.models.skill_intelligence import CandidateAttempt, CandidateRating
from app.models.user import User
from app.routers.dependencies import get_current_user
from app.schemas.candidate import (
    CandidateProfileResponse,
    CandidateProfileUpdate,
    DiagnosticAnswerItem,
    DiagnosticQuestionOut,
    DiagnosticResultResponse,
    DiagnosticSubmitRequest,
    ResumeUploadResponse,
    SelfRatingRequest,
    SkillProfileOut,
    TargetCompanyRequest,
)
from app.services.hybrid.event_logger import record_attempt_event, sync_skill_bkt_fields
from app.services.hybrid.evidence import canonical_topic_id
from app.integrations.judge0_client import Judge0Client
from app.services.oa_engine.coding_bank import CodingBank
from app.services.skill_model.analytics import SkillAnalyticsService
from app.services.skill_model.elo import EloCalibrationService
from app.services.resume_parser import (
    extract_text_from_pdf,
    parse_resume_with_llm,
    strip_pii,
)
from app.services.supabase_storage import (
    delete_resume_file,
    get_resume_signed_url,
    upload_resume_file,
)
from app.services.taxonomy_service import (
    calculate_bkt_prior,
    load_taxonomy,
    sync_user_taxonomy_skills,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/candidate", tags=["candidate"])


@router.get("/profile", response_model=CandidateProfileResponse)
async def get_profile(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    # Ensure profile exists
    res = await session.execute(
        select(CandidateProfile).where(CandidateProfile.user_id == user.id)
    )
    profile = res.scalars().first()
    if not profile:
        profile = CandidateProfile(user_id=user.id)
        session.add(profile)
        await session.flush()

    # Get target companies
    tc_res = await session.execute(
        select(CandidateTargetCompany).where(CandidateTargetCompany.user_id == user.id)
    )
    target_companies = [
        {
            "company_id": tc.company_id,
            "company_name": tc.company_name,
            "is_primary": tc.is_primary,
        }
        for tc in tc_res.scalars().all()
    ]

    signed_url = None
    if profile.resume_storage_path:
        signed_url = get_resume_signed_url(profile.resume_storage_path)

    return CandidateProfileResponse(
        id=profile.id,
        user_id=user.id,
        name=user.name,
        email=user.email,
        branch=user.branch,
        graduation_year=user.graduation_year,
        bio=profile.bio,
        target_company=profile.target_company,
        resume_filename=profile.resume_filename,
        resume_uploaded_at=profile.resume_uploaded_at,
        resume_signed_url=signed_url,
        parsed_skills=profile.parsed_skills or [],
        parsed_projects=profile.parsed_projects or [],
        parsed_education=profile.parsed_education or [],
        overall_mastery=profile.overall_mastery or 0.0,
        accuracy=profile.accuracy or 0.0,
        average_time=profile.average_time or 0.0,
        questions_attempted=profile.questions_attempted or 0,
        questions_solved=profile.questions_solved or 0,
        current_streak=profile.current_streak or 0,
        target_companies=target_companies,
    )


@router.put("/profile")
async def update_profile(
    payload: CandidateProfileUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    # Update User table fields if present
    if payload.branch is not None:
        user.branch = payload.branch
    if payload.graduation_year is not None:
        user.graduation_year = payload.graduation_year

    res = await session.execute(
        select(CandidateProfile).where(CandidateProfile.user_id == user.id)
    )
    profile = res.scalars().first()
    if not profile:
        profile = CandidateProfile(user_id=user.id)
        session.add(profile)

    if payload.bio is not None:
        profile.bio = payload.bio
    if payload.target_company is not None:
        profile.target_company = payload.target_company

    profile.updated_at = datetime.now(timezone.utc)
    await session.commit()
    return {"message": "Profile updated successfully"}


@router.get("/taxonomy")
async def get_taxonomy():
    """Returns the full topic taxonomy (~40 topics) across DSA, CS Fundamentals, and Languages."""
    return {"topics": load_taxonomy()}


@router.post("/target-company")
async def set_target_company(
    payload: TargetCompanyRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    company_name = payload.company_name or payload.company_id.capitalize()

    # If setting as primary, unset other primaries
    if payload.is_primary:
        existing_targets = await session.execute(
            select(CandidateTargetCompany).where(CandidateTargetCompany.user_id == user.id)
        )
        for target in existing_targets.scalars().all():
            target.is_primary = False

    # Check if target already exists
    res = await session.execute(
        select(CandidateTargetCompany).where(
            CandidateTargetCompany.user_id == user.id,
            CandidateTargetCompany.company_id == payload.company_id,
        )
    )
    target = res.scalars().first()
    if target:
        target.is_primary = payload.is_primary
        target.company_name = company_name
    else:
        target = CandidateTargetCompany(
            user_id=user.id,
            company_id=payload.company_id,
            company_name=company_name,
            is_primary=payload.is_primary,
        )
        session.add(target)

    # Also update primary target_company on CandidateProfile
    if payload.is_primary:
        prof_res = await session.execute(
            select(CandidateProfile).where(CandidateProfile.user_id == user.id)
        )
        prof = prof_res.scalars().first()
        if prof:
            prof.target_company = payload.company_id

    await session.commit()
    return {"message": f"Target company '{company_name}' updated"}


@router.post("/skills/self-rate")
async def update_self_ratings(
    payload: SelfRatingRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """
    Submits user self-ratings (1.0 to 5.0) for taxonomy topics and updates the BKT prior P(L0).
    """
    await sync_user_taxonomy_skills(session, user.id)
    rating_map = {r.topic_id: r.rating for r in payload.ratings}

    res = await session.execute(
        select(SkillProfile).where(SkillProfile.user_id == user.id)
    )
    skills = res.scalars().all()

    for skill in skills:
        if skill.topic_id in rating_map:
            new_rating = rating_map[skill.topic_id]
            skill.self_rating = new_rating
            skill.mastery_probability = calculate_bkt_prior(
                diagnostic_score=skill.diagnostic_score,
                self_rating=new_rating,
            )

    await session.commit()
    return {"message": "Self-ratings updated successfully"}


@router.post("/resume/upload", response_model=ResumeUploadResponse)
async def upload_resume(
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """
    Uploads candidate resume PDF:
    1. Validates file format and size
    2. Uploads to private Supabase storage bucket
    3. Extracts text via pdfplumber
    4. Sanitizes PII before sending to LLM
    5. Extracts structured JSON via Qwen2.5-3B (or fallback)
    6. Stores parsed data in candidate profile
    7. Returns signed URL with 15-min expiration
    """
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF resume files are supported",
        )

    content = await file.read()
    if len(content) > 10 * 1024 * 1024:  # 10 MB limit
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Resume size must be under 10MB",
        )

    # 1. Upload to Supabase Private Bucket
    storage_path = upload_resume_file(
        user_id=user.id,
        file_bytes=content,
        original_filename=file.filename,
    )

    # 2. Extract text with pdfplumber
    try:
        raw_text = extract_text_from_pdf(content)
    except Exception as e:
        logger.error(f"pdfplumber extraction failed: {e}")
        raw_text = ""

    # 3. Strip PII
    sanitized_text = strip_pii(raw_text)

    # 4. LLM Extraction (Qwen2.5-3B) with JSON schema
    parsed_data = await parse_resume_with_llm(sanitized_text)

    # 5. Save in database
    prof_res = await session.execute(
        select(CandidateProfile).where(CandidateProfile.user_id == user.id)
    )
    profile = prof_res.scalars().first()
    if not profile:
        profile = CandidateProfile(user_id=user.id)
        session.add(profile)

    # Delete previous file in storage if replacing
    if profile.resume_storage_path and profile.resume_storage_path != storage_path:
        delete_resume_file(profile.resume_storage_path)

    profile.resume_storage_path = storage_path
    profile.resume_filename = file.filename
    profile.resume_uploaded_at = datetime.now(timezone.utc)
    profile.parsed_skills = parsed_data.skills
    profile.parsed_projects = [p.model_dump() for p in parsed_data.projects]
    profile.parsed_education = [e.model_dump() for e in parsed_data.education]

    await session.commit()

    # Generate temporary signed URL
    signed_url = get_resume_signed_url(storage_path)

    return ResumeUploadResponse(
        message="Resume uploaded and parsed successfully",
        filename=file.filename,
        signed_url=signed_url,
        parsed=parsed_data,
    )


@router.delete("/resume")
async def delete_resume(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """
    Deletes the resume from Supabase Storage and clears all resume data from profile
    (satisfies Privacy and Delete endpoint requirements).
    """
    prof_res = await session.execute(
        select(CandidateProfile).where(CandidateProfile.user_id == user.id)
    )
    profile = prof_res.scalars().first()
    if profile and profile.resume_storage_path:
        delete_resume_file(profile.resume_storage_path)
        profile.resume_storage_path = None
        profile.resume_filename = None
        profile.resume_uploaded_at = None
        profile.parsed_skills = []
        profile.parsed_projects = []
        profile.parsed_education = []
        await session.commit()

    return {"message": "Resume and associated profile data deleted successfully"}


def _diag_coding_problems():
    from app.routers.recommendations import _default_starter_code

    picks = ["code-two-sum", "code-longest-substring"]
    out = []
    for pid in picks:
        cb = CodingBank.get_by_id(pid)
        if not cb:
            continue
        merged = {**_default_starter_code(cb.title), **(cb.starter_code or {})}
        out.append({
            "question_id": cb.id,
            "title": cb.title,
            "difficulty": cb.difficulty,
            "topics": cb.topics,
            "description": cb.description,
            "constraints": cb.constraints,
            "starter_code": merged,
            "visible_test_cases": [
                {"input": tc.input, "expected_output": tc.expected_output}
                for tc in cb.visible_test_cases
            ],
        })
    return out


async def _ensure_diagnostic_questions_synced(session: AsyncSession) -> list[DiagnosticQuestion]:
    import json
    from pathlib import Path

    existing = (await session.execute(select(DiagnosticQuestion))).scalars().all()
    existing_ids = {q.id for q in existing}
    json_path = Path(__file__).resolve().parent.parent / "config" / "diagnostic_questions.json"
    if json_path.exists():
        with open(json_path, "r", encoding="utf-8") as f:
            items = json.load(f)
        added = False
        for q in items:
            if q["id"] not in existing_ids:
                session.add(
                    DiagnosticQuestion(
                        id=q["id"],
                        topic_id=q["topic_id"],
                        topic_name=q["topic_name"],
                        question=q["question"],
                        options=q["options"],
                        correct_index=q["correct_index"],
                        explanation=q.get("explanation", ""),
                    )
                )
                added = True
        if added:
            await session.commit()
    res = await session.execute(select(DiagnosticQuestion).order_by(DiagnosticQuestion.id))
    return list(res.scalars().all())


@router.get("/diagnostic/questions", response_model=list[DiagnosticQuestionOut])
async def get_diagnostic_questions(session: AsyncSession = Depends(get_db)):
    """
    Returns all multi-domain diagnostic MCQs for skill calibration across DSA, CS Fundamentals, and Languages.
    Correct answers are hidden from the candidate.
    """
    return await _ensure_diagnostic_questions_synced(session)


@router.get("/diagnostic/bundle")
async def get_diagnostic_bundle(session: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Returns full multi-domain MCQs plus runnable 5-language diagnostic coding challenges."""
    mcqs = await _ensure_diagnostic_questions_synced(session)
    return {
        "mcq_questions": [
            {
                "id": q.id,
                "topic_id": q.topic_id,
                "topic_name": q.topic_name,
                "question": q.question,
                "options": q.options,
            }
            for q in mcqs
        ],
        "coding_questions": _diag_coding_problems(),
    }


@router.post("/diagnostic/run-code")
async def run_diagnostic_sample_code(
    payload: dict[str, Any],
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    qid = str(payload.get("question_id") or "")
    code = str(payload.get("code") or "")
    language = str(payload.get("language") or "python")
    cb = CodingBank.get_by_id(qid)
    if not cb:
        raise HTTPException(status_code=404, detail="Diagnostic coding problem not found")
    res = await Judge0Client.execute_code(code=code, language=language, test_cases=cb.visible_test_cases)
    return res.model_dump()


@router.post("/diagnostic/submit", response_model=DiagnosticResultResponse)
async def submit_diagnostic(
    payload: DiagnosticSubmitRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """
    Evaluates all diagnostic MCQs + runnable coding problems against visible+hidden tests,
    updates BKT SkillProfile, Elo rating, ErrorTags, AttemptEvents, and PerformanceHistory.
    """
    all_questions = {q.id: q for q in await _ensure_diagnostic_questions_synced(session)}
    now = datetime.now(timezone.utc)
    correct_count = 0
    total_questions = len(payload.answers)
    topic_results: dict[str, list[float]] = {}

    for ans in payload.answers:
        q = all_questions.get(ans.question_id)
        if q:
            is_correct = (ans.selected_index == q.correct_index)
            if is_correct:
                correct_count += 1
            topic_results.setdefault(q.topic_id, []).append(1.0 if is_correct else 0.0)
            await record_attempt_event(
                session,
                user_id=user.id,
                item_id=q.id,
                item_type="mcq",
                source="diagnostic",
                ts=now,
                verdict="Accepted" if is_correct else "Wrong Answer",
                score=1.0 if is_correct else 0.0,
                partial=1.0 if is_correct else 0.0,
                n_submissions=1,
                error_tags=[] if is_correct else ["diagnostic_concept_gap"],
                topic_id=q.topic_id,
                difficulty="Medium",
                source_event_key=f"diag:{user.id}:{q.id}:{int(now.timestamp())}",
            )

    coding_results: list[dict[str, Any]] = []
    coding_passed = 0
    for ca in payload.coding_answers:
        cb = CodingBank.get_by_id(ca.question_id)
        if not cb:
            continue
        all_cases = list(cb.visible_test_cases) + list(cb.hidden_test_cases)
        exec_res = await Judge0Client.execute_code(
            code=ca.code,
            language=ca.language,
            test_cases=all_cases,
        )
        passed_all = exec_res.test_cases_passed == exec_res.total_test_cases and exec_res.total_test_cases > 0
        if passed_all:
            coding_passed += 1
            correct_count += 1
        total_questions += 1
        sc = float(exec_res.partial_score)
        for t_raw in cb.topics:
            topic_results.setdefault(canonical_topic_id(t_raw), []).append(sc)
        prim_tid = canonical_topic_id(cb.topics[0] if cb.topics else "arrays")
        att_key = f"diag-code:{user.id}:{cb.id}:{int(now.timestamp())}"
        await EloCalibrationService.record_attempt_elo(
            db=session,
            user_id=user.id,
            question_id=cb.id,
            observed_score=sc,
            attempt_id=att_key,
            topic_id=prim_tid,
            difficulty=cb.difficulty,
        )
        if not passed_all:
            await SkillAnalyticsService.log_error_tags(
                db=session,
                user_id=user.id,
                attempt_id=att_key,
                question_id=cb.id,
                topic_id=prim_tid,
                tags=[exec_res.status or "wrong_answer"],
            )
        await record_attempt_event(
            session,
            user_id=user.id,
            item_id=cb.id,
            item_type="coding",
            source="diagnostic",
            ts=now,
            verdict=exec_res.status,
            score=sc,
            partial=sc,
            time_s=round(exec_res.execution_time_ms / 1000.0, 2),
            n_submissions=1,
            error_tags=[] if passed_all else [exec_res.status or "wrong_answer"],
            topic_id=prim_tid,
            difficulty=cb.difficulty,
            source_event_key=att_key,
        )
        coding_results.append({
            "question_id": cb.id,
            "title": cb.title,
            "status": exec_res.status,
            "passed": passed_all,
            "test_cases_passed": exec_res.test_cases_passed,
            "total_test_cases": exec_res.total_test_cases,
            "partial_score": sc,
        })

    accuracy_pct = round((correct_count / total_questions * 100), 2) if total_questions > 0 else 0.0

    # Ensure all user skills are initialized and calibrated
    await sync_user_taxonomy_skills(session, user.id)

    skill_res = await session.execute(
        select(SkillProfile).where(SkillProfile.user_id == user.id)
    )
    skills = skill_res.scalars().all()
    topic_scores: dict[str, float] = {}

    for skill in skills:
        if skill.topic_id in topic_results:
            results = topic_results[skill.topic_id]
            topic_score = sum(results) / len(results)
            topic_scores[skill.topic_id] = round(topic_score, 2)
            skill.diagnostic_score = round(topic_score, 2)
            new_p0 = calculate_bkt_prior(
                diagnostic_score=topic_score,
                self_rating=skill.self_rating,
            )
            sync_skill_bkt_fields(skill, new_p0)
            skill.attempts = int(skill.attempts or 0) + len(results)
            skill.updated_at = now

    # Update overall mastery on CandidateProfile
    all_mastery = [s.mastery_probability for s in skills]
    avg_mastery = round(sum(all_mastery) / len(all_mastery), 4) if all_mastery else 0.0

    prof_res = await session.execute(
        select(CandidateProfile).where(CandidateProfile.user_id == user.id)
    )
    profile = prof_res.scalars().first()
    if profile:
        profile.overall_mastery = avg_mastery
        profile.accuracy = accuracy_pct
        profile.questions_attempted = int(profile.questions_attempted or 0) + total_questions
        profile.questions_solved = int(profile.questions_solved or 0) + correct_count

    session.add(
        PerformanceHistory(
            user_id=user.id,
            event_type="diagnostic",
            reference_id=f"diag-{user.id}-{int(now.timestamp())}",
            topic_id=",".join(list(topic_scores.keys())[:4]) or "multi-domain",
            score=accuracy_pct,
            accuracy=accuracy_pct,
            time_spent_seconds=0,
            details={
                "mcq_answered": len(payload.answers),
                "coding_submitted": len(coding_results),
                "coding_passed": coding_passed,
                "topic_scores": topic_scores,
            },
            ts=now,
        )
    )

    from app.config.settings import get_settings
    if get_settings().resolved_recommender_policy != "baseline":
        from app.services.hybrid.recommender import refresh_user_proficiencies
        await refresh_user_proficiencies(session, user.id)

    await session.commit()

    return DiagnosticResultResponse(
        total_questions=total_questions,
        correct_count=correct_count,
        accuracy_percentage=accuracy_pct,
        coding_passed=coding_passed,
        coding_total=len(coding_results),
        coding_results=coding_results,
        topic_scores=topic_scores,
        updated_mastery_profiles=[SkillProfileOut.from_orm(s) for s in skills],
    )


@router.get("/skill-profile")
async def get_skill_profile(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """
    Returns the user's enhanced skill profile across all taxonomy topics,
    preserving legacy keys while surfacing raw BKT, decayed effective mastery,
    prerequisite-adjusted mastery, and Elo rating.
    """
    from app.services.skill_model.profile_service import SkillIntelligenceService

    return await SkillIntelligenceService.get_enhanced_skill_profile(session, user.id)


@router.get("/performance")
async def get_performance(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Returns real PostgreSQL performance history, topic/difficulty accuracy, OA & interview history, benchmarks, and repeated mistakes."""
    from app.services.skill_model.analytics import SkillAnalyticsService
    from app.services.skill_model.elo import DEFAULT_CANDIDATE_RATING

    prof_res = await session.execute(
        select(CandidateProfile).where(CandidateProfile.user_id == user.id)
    )
    profile = prof_res.scalars().first()

    # 1. Practice & Solver Attempts
    ca_rows = (
        await session.execute(
            select(CandidateAttempt)
            .where(CandidateAttempt.user_id == user.id)
            .order_by(desc(CandidateAttempt.timestamp))
            .limit(100)
        )
    ).scalars().all()

    # 2. OA Question Results & OA Attempts
    oa_q_rows = (
        await session.execute(
            select(OAQuestionResult, OAAttempt.company_name)
            .select_from(OAQuestionResult)
            .join(OAAttempt, OAAttempt.id == OAQuestionResult.attempt_id)
            .where(OAAttempt.user_id == user.id)
        )
    ).all()

    oa_attempts = (
        await session.execute(
            select(OAAttempt)
            .where(OAAttempt.user_id == user.id)
            .order_by(desc(OAAttempt.created_at))
            .limit(30)
        )
    ).scalars().all()

    # 3. Technical Interview Sessions
    iv_rows = (
        await session.execute(
            select(TechnicalInterview)
            .where(TechnicalInterview.user_id == user.id)
            .order_by(desc(TechnicalInterview.created_at))
            .limit(30)
        )
    ).scalars().all()

    # 4. Unified PerformanceHistory Timeline
    ph_rows = (
        await session.execute(
            select(PerformanceHistory)
            .where(PerformanceHistory.user_id == user.id)
            .order_by(desc(PerformanceHistory.ts))
            .limit(50)
        )
    ).scalars().all()

    # Compute topic & difficulty accuracy from real persisted question attempts
    topic_accuracy: dict[str, dict[str, Any]] = {}
    difficulty_accuracy: dict[str, dict[str, Any]] = {}
    total_att = 0
    total_corr = 0

    def _accum(topic_name: str, diff_name: str, is_corr: bool) -> None:
        nonlocal total_att, total_corr
        total_att += 1
        if is_corr:
            total_corr += 1
        t_key = (topic_name or "General").strip()
        d_key = (diff_name or "Medium").strip().capitalize()
        t_slot = topic_accuracy.setdefault(t_key, {"attempts": 0, "correct": 0, "accuracy": 0.0})
        t_slot["attempts"] += 1
        if is_corr:
            t_slot["correct"] += 1
        d_slot = difficulty_accuracy.setdefault(d_key, {"attempts": 0, "correct": 0, "accuracy": 0.0})
        d_slot["attempts"] += 1
        if is_corr:
            d_slot["correct"] += 1

    for ca in ca_rows:
        _accum(ca.topic, ca.difficulty, bool(ca.correct))
    for oa_q, _ in oa_q_rows:
        _accum(oa_q.topic, oa_q.difficulty, bool(oa_q.is_correct))

    for slot in topic_accuracy.values():
        slot["accuracy"] = round((slot["correct"] / slot["attempts"]) * 100.0, 1) if slot["attempts"] else 0.0
    for slot in difficulty_accuracy.values():
        slot["accuracy"] = round((slot["correct"] / slot["attempts"]) * 100.0, 1) if slot["attempts"] else 0.0

    # Elo rating & analytics
    cr = (
        await session.execute(
            select(CandidateRating).where(CandidateRating.user_id == user.id, CandidateRating.topic_id.is_(None))
        )
    ).scalars().first()
    elo_rating = round(float(cr.rating), 1) if cr else DEFAULT_CANDIDATE_RATING
    benchmarks = await SkillAnalyticsService.get_time_benchmarks(session, user.id)
    repeated_mistakes = await SkillAnalyticsService.get_repeated_mistakes(session, user.id, min_occurrences=3)

    overall_accuracy = (
        round((total_corr / total_att) * 100.0, 1)
        if total_att > 0
        else (round(float(profile.accuracy), 1) if profile and profile.accuracy else 0.0)
    )

    score_trend = [
        {
            "id": p.id,
            "date": p.ts.strftime("%b %d") if p.ts else "",
            "timestamp": p.ts.isoformat() if p.ts else None,
            "event_type": p.event_type,
            "company": p.company_id or "General",
            "topic_id": p.topic_id,
            "score": round(float(p.score or 0.0), 1),
            "accuracy": round(float(p.accuracy or 0.0), 1),
            "time_spent_seconds": int(p.time_spent_seconds or 0),
            "details": p.details or {},
        }
        for p in reversed(ph_rows)
    ]

    return {
        "summary": {
            "overall_mastery": profile.overall_mastery if profile else 0.0,
            "accuracy": overall_accuracy,
            "attempts": total_att or (profile.questions_attempted if profile else 0),
            "correct": total_corr or (profile.questions_solved if profile else 0),
            "questions_attempted": max(total_att, profile.questions_attempted if profile else 0),
            "questions_solved": max(total_corr, profile.questions_solved if profile else 0),
            "current_streak": profile.current_streak if profile else 0,
            "elo_rating": elo_rating,
            "oa_count": len(oa_attempts),
            "interview_count": len(iv_rows),
        },
        "topic_accuracy": topic_accuracy,
        "difficulty_accuracy": difficulty_accuracy,
        "benchmarks": benchmarks,
        "repeated_mistakes": repeated_mistakes,
        "score_trend": score_trend,
        "recent_attempts": [
            {
                "id": ca.id,
                "question_id": ca.question_id,
                "company": ca.company or "General",
                "topic": ca.topic,
                "difficulty": ca.difficulty,
                "correct": bool(ca.correct),
                "time_taken": float(ca.time_taken or 0.0),
                "source_type": ca.source_type,
                "timestamp": ca.timestamp.isoformat() if ca.timestamp else None,
            }
            for ca in ca_rows[:30]
        ],
        "oa_history": [
            {
                "id": oa.id,
                "company_name": oa.company_name or oa.company_id or "Standard Mock",
                "status": oa.status,
                "score": round(float(oa.score or 0.0), 1),
                "total_possible_score": round(float(oa.total_possible_score or 100.0), 1),
                "accuracy": round(float(oa.accuracy or 0.0), 1),
                "time_spent_seconds": int(oa.time_spent_seconds or 0),
                "created_at": oa.created_at.isoformat() if oa.created_at else None,
            }
            for oa in oa_attempts
        ],
        "interview_history": [
            {
                "id": iv.id,
                "company_name": iv.company_name or iv.company_id or "Technical Interview",
                "round_name": iv.round_name or "Technical Round",
                "round_type": iv.round_type,
                "difficulty_level": iv.difficulty_level,
                "status": iv.status,
                "overall_score": round(float(iv.overall_score or 0.0), 1),
                "question_count": int(iv.question_count or 0),
                "created_at": iv.created_at.isoformat() if iv.created_at else None,
            }
            for iv in iv_rows
        ],
    }
