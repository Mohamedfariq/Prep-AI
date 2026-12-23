"""
Module 10 + Module 18 API Router:
- Personalized preparation plans & immutable versioning (`/api/plans/*`)
- Unified `personalize(user, company)` endpoint (`/api/personalize`)
"""

from datetime import datetime, timezone
from typing import Any
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.bkt.service import DEFAULT_BKT, update_mastery
from app.database.postgres import get_db
from app.models.candidate import CandidateProfile, SkillProfile
from app.models.oa import PerformanceHistory
from app.models.planner import PreparationPlan
from app.models.skill_intelligence import CandidateAttempt
from app.models.user import User
from app.routers.dependencies import get_current_user
from app.services.collection.company_mapper import CompanyMapper
from app.services.interview_engine.service import InterviewEngine
from app.services.oa_engine.aptitude_bank import AptitudeBank
from app.services.oa_engine.cs_mcq_bank import CSMCQBank
from app.services.personalization.engine import personalize
from app.services.planner.service import PreparationPlanService, plan_to_dict
from app.services.skill_model.analytics import SkillAnalyticsService
from app.services.skill_model.elo import EloCalibrationService
from app.services.taxonomy_service import sync_user_taxonomy_skills
from app.services.hybrid.event_logger import record_attempt_event, sync_skill_bkt_fields
from app.services.hybrid.evidence import has_user_skill_evidence

router = APIRouter(prefix="/api/plans", tags=["Module 10 - Preparation Plans"])
personalize_router = APIRouter(prefix="/api/personalize", tags=["Module 18 - Unified Personalization"])


class PlanGenerateRequest(BaseModel):
    company_id: str | None = Field(default=None, description="Company slug or name (defaults to candidate target company)")
    weekly_hours: float | None = Field(default=None, ge=2.0, le=60.0)
    plan_weeks: int = Field(default=4, ge=1, le=12)
    trigger_reason: str = Field(default="manual")


class MCQAnswerItem(BaseModel):
    question_id: str
    selected_index: int = Field(..., ge=0, le=10)


class PlanMCQSubmitRequest(BaseModel):
    item_id: str | None = None
    time_spent_seconds: int = Field(default=90, ge=0, le=7200)
    answers: list[MCQAnswerItem]


class PersonalizeRequest(BaseModel):
    company_id: str | None = None
    daily_minutes: int | None = Field(default=None, ge=15, le=360)
    ablation_mode: str | None = None
    limit: int = Field(default=10, ge=1, le=30)
    persist: bool = True


@personalize_router.get("")
async def get_personalization_bundle(
    company_id: str | None = None,
    daily_minutes: int | None = Query(default=None, ge=15, le=360),
    ablation_mode: str | None = None,
    limit: int = Query(default=10, ge=1, le=30),
    persist: bool = False,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Unified personalization API implementing `personalize(user, company)`."""
    try:
        return await personalize(
            db=db,
            user=user,
            company=company_id,
            daily_minutes=daily_minutes,
            ablation_mode=ablation_mode,
            limit=limit,
            persist=persist,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@personalize_router.post("")
async def post_personalization_bundle(
    payload: PersonalizeRequest | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    req = payload or PersonalizeRequest()
    try:
        return await personalize(
            db=db,
            user=user,
            company=req.company_id,
            daily_minutes=req.daily_minutes,
            ablation_mode=req.ablation_mode,
            limit=req.limit,
            persist=req.persist,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/generate")
async def generate_preparation_plan(
    payload: PlanGenerateRequest | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Generates a new immutable preparation plan version for the candidate and target company."""
    if not await has_user_skill_evidence(db, user.id):
        return {
            "requires_diagnostic": True,
            "id": None,
            "company_id": (payload.company_id if payload else None) or "amazon",
            "company_name": (payload.company_id if payload else None) or "Target Company",
            "version": 0,
            "readiness_score": 0.0,
            "topic_allocations": [],
            "weekly_roadmap": [],
            "completed_tasks": [],
            "message": "Complete the Diagnostic Assessment or an OA/Interview first so your preparation plan is personalized to your real skills.",
        }
    req = payload or PlanGenerateRequest()
    return await PreparationPlanService.generate_plan_version(
        db=db,
        user_id=user.id,
        company_id=req.company_id,
        weekly_hours=req.weekly_hours,
        plan_weeks=req.plan_weeks,
        trigger_reason=req.trigger_reason or "manual",
    )


@router.get("/readiness")
async def get_company_readiness(
    company_id: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Computes live company readiness `Ready(c) = 100 * sum(W(c,t) * mastery_t)` and topic contributions."""
    return await PreparationPlanService.get_company_readiness_only(
        db=db,
        user_id=user.id,
        company_id=company_id,
    )


@router.get("/current")
async def get_current_preparation_plan(
    company_id: str | None = None,
    auto_create: bool = True,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns candidate's active preparation plan for `company_id` (creates v1 if missing when auto_create=true and skill evidence exists)."""
    c_slug, c_name, _ = await PreparationPlanService.resolve_company_weights(db, company_id, user.id)
    plan = (
        await db.execute(
            select(PreparationPlan)
            .where(
                PreparationPlan.user_id == user.id,
                PreparationPlan.company_id == c_slug,
                PreparationPlan.is_current.is_(True),
            )
            .order_by(desc(PreparationPlan.version))
            .limit(1)
        )
    ).scalars().first()
    if not plan:
        if not await has_user_skill_evidence(db, user.id):
            return {
                "requires_diagnostic": True,
                "id": None,
                "company_id": c_slug,
                "company_name": c_name,
                "version": 0,
                "readiness_score": 0.0,
                "topic_allocations": [],
                "weekly_roadmap": [],
                "completed_tasks": [],
                "message": "Complete the Diagnostic Assessment or an OA/Interview first so your preparation plan adapts to your verified skills.",
            }
        if not auto_create:
            raise HTTPException(status_code=404, detail="No active preparation plan for this company")
        return await PreparationPlanService.generate_plan_version(
            db=db,
            user_id=user.id,
            company_id=c_slug,
            trigger_reason="initial",
        )
    # If an older plan lacks structured attemptable daily `items[]`, generate an upgraded immutable version
    roadmap = plan.weekly_roadmap or []
    first_day = (roadmap[0].get("days") or [{}])[0] if roadmap else {}
    if roadmap and not first_day.get("items"):
        return await PreparationPlanService.generate_plan_version(
            db=db,
            user_id=user.id,
            company_id=c_slug,
            weekly_hours=plan.weekly_study_hours,
            plan_weeks=plan.plan_weeks,
            trigger_reason="interactive_roadmap_upgrade",
        )
    return plan_to_dict(plan)


@router.get("/history")
async def list_plan_versions(
    company_id: str | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Lists all preserved historical plan versions for the authenticated candidate."""
    filters = [PreparationPlan.user_id == user.id]
    if company_id:
        _, c_slug = CompanyMapper.map_company_name(company_id)
        filters.append(PreparationPlan.company_id == c_slug)
    rows = (
        await db.execute(
            select(PreparationPlan)
            .where(*filters)
            .order_by(desc(PreparationPlan.created_at), desc(PreparationPlan.version))
            .limit(limit)
        )
    ).scalars().all()
    return {
        "count": len(rows),
        "versions": [plan_to_dict(r) for r in rows],
    }


@router.get("/compare")
async def compare_plan_versions(
    from_id: str = Query(..., description="Baseline historical plan version UUID"),
    to_id: str = Query(..., description="Target newer plan version UUID"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns detailed readiness, allocation, weakness, and change-reason diffs between two versions."""
    try:
        return await PreparationPlanService.compare_versions(
            db=db,
            user_id=user.id,
            from_version_id=from_id,
            to_version_id=to_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{plan_id}/tasks/{task_id}/toggle")
async def toggle_plan_task(
    plan_id: str,
    task_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Toggles completion status of a daily roadmap activity on a candidate's plan."""
    plan = (
        await db.execute(
            select(PreparationPlan).where(PreparationPlan.id == plan_id, PreparationPlan.user_id == user.id)
        )
    ).scalars().first()
    if not plan:
        raise HTTPException(status_code=404, detail="Preparation plan not found")

    done_set = set(plan.completed_tasks or [])
    if task_id in done_set:
        done_set.remove(task_id)
        is_completed = False
    else:
        done_set.add(task_id)
        is_completed = True
    plan.completed_tasks = sorted(done_set)

    matched_day: dict[str, Any] | None = None
    roadmap = list(plan.weekly_roadmap or [])
    for week in roadmap:
        for day in week.get("days") or []:
            if day.get("task_id") == task_id:
                day["completed"] = is_completed
                matched_day = day
    plan.weekly_roadmap = roadmap
    flag_modified(plan, "weekly_roadmap")

    updated_skill: dict[str, Any] | None = None
    if is_completed and matched_day:
        now = datetime.now(timezone.utc)
        ref_key = f"{plan.id}:{task_id}"
        existing_evt = (
            await db.execute(
                select(PerformanceHistory).where(
                    PerformanceHistory.user_id == user.id,
                    PerformanceHistory.reference_id == ref_key,
                )
            )
        ).scalars().first()
        if not existing_evt:
            day_topic = str(matched_day.get("topic") or "Arrays")
            if day_topic.lower() not in ("full loop", "mixed dsa"):
                await sync_user_taxonomy_skills(db, user.id)
                t_maps = InterviewEngine._map_topic_to_taxonomy(day_topic)
                tid = t_maps[0][0] if t_maps else day_topic.lower().replace(" ", "-")
                tname = t_maps[0][1] if t_maps else day_topic
                sp = (
                    await db.execute(
                        select(SkillProfile).where(
                            SkillProfile.user_id == user.id,
                            (SkillProfile.topic_id == tid) | (SkillProfile.topic_name.ilike(day_topic)),
                        )
                    )
                ).scalars().first()
                if sp:
                    prior = float(sp.mastery_probability or 0.35)
                    post = update_mastery(prior, True, DEFAULT_BKT)
                    sp.mastery_probability = post
                    sp.attempts = int(sp.attempts or 0) + 1
                    sp.updated_at = now
                    updated_skill = {
                        "topic_id": sp.topic_id,
                        "topic": sp.topic_name,
                        "prior_mastery": round(prior, 4),
                        "new_mastery": round(post, 4),
                    }

            db.add(
                PerformanceHistory(
                    user_id=user.id,
                    event_type="study_task",
                    reference_id=ref_key,
                    company_id=plan.company_id,
                    topic_id=updated_skill["topic_id"] if updated_skill else None,
                    score=100.0,
                    accuracy=100.0,
                    time_spent_seconds=int(matched_day.get("estimated_minutes") or 30) * 60,
                    details={
                        "task_id": task_id,
                        "day": matched_day.get("day"),
                        "stage": matched_day.get("stage"),
                        "topic": matched_day.get("topic"),
                        "activity": matched_day.get("activity"),
                    },
                    ts=now,
                )
            )

    await db.commit()
    return {
        "plan_id": plan.id,
        "task_id": task_id,
        "completed": is_completed,
        "completed_tasks": plan.completed_tasks,
        "updated_skill": updated_skill,
    }


@router.get("/{plan_id}/days/{task_id}/mcq")
async def get_plan_day_mcq_quiz(
    plan_id: str,
    task_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns curated CS Fundamentals + Aptitude MCQs (withheld answer keys) for a plan day."""
    plan = (
        await db.execute(
            select(PreparationPlan).where(PreparationPlan.id == plan_id, PreparationPlan.user_id == user.id)
        )
    ).scalars().first()
    if not plan:
        raise HTTPException(status_code=404, detail="Preparation plan not found")

    target_day = None
    for wk in plan.weekly_roadmap or []:
        for day in wk.get("days") or []:
            if day.get("task_id") == task_id:
                target_day = day
                break
        if target_day:
            break
    if not target_day:
        raise HTTPException(status_code=404, detail="Plan day not found")

    mcq_item = next((i for i in (target_day.get("items") or []) if i.get("type") == "mcq_quiz"), None)
    all_cs = {q.id: q for q in CSMCQBank.get_all_questions()}
    q_ids = (mcq_item or {}).get("mcq_ids") or list(all_cs.keys())[:3]

    questions_out: list[dict[str, Any]] = []
    for qid in q_ids:
        q = all_cs.get(qid)
        if q:
            questions_out.append({
                "question_id": q.id,
                "section": "cs_mcq",
                "topic": q.topic,
                "difficulty": q.difficulty,
                "question": q.question,
                "options": q.options,
            })

    # Include guaranteed deterministic Aptitude MCQs keyed by numeric seed
    apt_count = int((mcq_item or {}).get("aptitude_count") or 2)
    day_seed = sum(ord(c) for c in f"{plan.id}:{task_id}")
    apt_set = AptitudeBank.sample_aptitude_set(count=apt_count, seed=day_seed)
    for idx_a, aq in enumerate(apt_set):
        questions_out.append({
            "question_id": f"{aq.id}|seed={day_seed + idx_a}",
            "section": "aptitude",
            "topic": aq.topic,
            "difficulty": aq.difficulty,
            "question": aq.question,
            "options": aq.options,
        })

    return {
        "plan_id": plan.id,
        "task_id": task_id,
        "item_id": (mcq_item or {}).get("item_id") or f"{task_id}-mcq",
        "day": target_day.get("day"),
        "topic": target_day.get("topic"),
        "questions": questions_out,
    }


@router.post("/{plan_id}/days/{task_id}/mcq/submit")
async def submit_plan_day_mcq_quiz(
    plan_id: str,
    task_id: str,
    payload: PlanMCQSubmitRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Grades a daily plan MCQ quiz deterministically, logs CandidateAttempt + PerformanceHistory,
    updates BKT SkillProfile + Elo rating + ErrorTags, and marks the plan MCQ item completed.
    """
    plan = (
        await db.execute(
            select(PreparationPlan).where(PreparationPlan.id == plan_id, PreparationPlan.user_id == user.id)
        )
    ).scalars().first()
    if not plan:
        raise HTTPException(status_code=404, detail="Preparation plan not found")

    all_cs = {q.id: q for q in CSMCQBank.get_all_questions()}
    now = datetime.now(timezone.utc)
    await sync_user_taxonomy_skills(db, user.id)

    day_seed = sum(ord(c) for c in f"{plan.id}:{task_id}")
    apt_lookup: dict[str, Any] = {}
    for idx_a, aq in enumerate(AptitudeBank.sample_aptitude_set(count=4, seed=day_seed)):
        apt_lookup[f"{aq.id}|seed={day_seed + idx_a}"] = aq
        apt_lookup[aq.id] = aq

    results_out: list[dict[str, Any]] = []
    updated_skills_map: dict[str, dict[str, Any]] = {}
    correct_count = 0

    for ans in payload.answers:
        q_obj = all_cs.get(ans.question_id) or apt_lookup.get(ans.question_id)
        if not q_obj:
            continue
        is_corr = int(ans.selected_index) == int(q_obj.correct_index)
        if is_corr:
            correct_count += 1

        t_name = q_obj.topic
        t_maps = InterviewEngine._map_topic_to_taxonomy(t_name)
        tid = t_maps[0][0] if t_maps else t_name.lower().replace(" ", "-")
        canonical_tname = t_maps[0][1] if t_maps else t_name
        cat = t_maps[0][2] if t_maps else "CS Fundamentals"

        att_id = str(uuid.uuid4())
        per_q_time = round(float(payload.time_spent_seconds) / max(1, len(payload.answers)), 1)
        db.add(
            CandidateAttempt(
                id=att_id,
                user_id=user.id,
                question_id=ans.question_id,
                company=plan.company_id,
                topic=t_name,
                topic_id=tid,
                difficulty=q_obj.difficulty,
                correct=is_corr,
                time_taken=per_q_time,
                attempts=1,
                error_tags_list=[] if is_corr else ["mcq_concept_gap"],
                source_type="plan_mcq",
                timestamp=now,
            )
        )

        # BKT SkillProfile update
        sp = (
            await db.execute(
                select(SkillProfile).where(SkillProfile.user_id == user.id, SkillProfile.topic_id == tid)
            )
        ).scalars().first()
        prior = float(sp.mastery_probability or 0.35) if sp else 0.35
        post = update_mastery(prior, is_corr, DEFAULT_BKT)
        if sp:
            sync_skill_bkt_fields(sp, post)
            sp.attempts = int(sp.attempts or 0) + 1
            sp.updated_at = now
        else:
            db.add(
                SkillProfile(
                    user_id=user.id,
                    topic_id=tid,
                    topic_name=canonical_tname,
                    category=cat,
                    mastery_probability=post,
                    bkt_mastery=post,
                    proficiency=post,
                    attempts=1,
                    updated_at=now,
                )
            )
        if tid not in updated_skills_map:
            updated_skills_map[tid] = {
                "topic_id": tid,
                "topic": canonical_tname,
                "prior_mastery": round(prior, 4),
                "new_mastery": round(post, 4),
            }
        else:
            updated_skills_map[tid]["new_mastery"] = round(post, 4)

        # Elo rating calibration
        await EloCalibrationService.record_attempt_elo(
            db=db,
            user_id=user.id,
            question_id=ans.question_id,
            attempt_id=att_id,
            observed_score=1.0 if is_corr else 0.0,
            difficulty=q_obj.difficulty,
            topic_id=tid,
        )
        if not is_corr:
            await SkillAnalyticsService.log_error_tags(
                db=db,
                user_id=user.id,
                attempt_id=att_id,
                question_id=ans.question_id,
                topic_id=tid,
                tags=["mcq_concept_gap"],
            )

        await record_attempt_event(
            db,
            user_id=user.id,
            item_id=str(ans.question_id),
            item_type="mcq",
            source="plan",
            session_id=f"{plan_id}:{task_id}",
            ts=now,
            verdict="Accepted" if is_corr else "Wrong Answer",
            score=1.0 if is_corr else 0.0,
            partial=1.0 if is_corr else 0.0,
            n_submissions=1,
            error_tags=[] if is_corr else ["mcq_concept_gap"],
            topic_id=tid,
            difficulty=q_obj.difficulty,
            source_event_key=f"plan:{att_id}",
        )

        results_out.append({
            "question_id": ans.question_id,
            "topic": t_name,
            "is_correct": is_corr,
            "selected_index": ans.selected_index,
            "correct_index": q_obj.correct_index,
            "explanation": q_obj.explanation,
        })

    total_q = len(results_out)
    score_pct = round((correct_count / total_q) * 100.0, 1) if total_q else 0.0

    # PerformanceHistory + CandidateProfile update
    db.add(
        PerformanceHistory(
            user_id=user.id,
            event_type="plan_mcq",
            reference_id=f"{plan.id}:{task_id}:mcq",
            company_id=plan.company_id,
            score=score_pct,
            accuracy=score_pct,
            time_spent_seconds=int(payload.time_spent_seconds),
            details={"task_id": task_id, "correct": correct_count, "total": total_q},
            ts=now,
        )
    )

    prof = (await db.execute(select(CandidateProfile).where(CandidateProfile.user_id == user.id))).scalars().first()
    if prof:
        prof.questions_attempted = int(prof.questions_attempted or 0) + total_q
        prof.questions_solved = int(prof.questions_solved or 0) + correct_count
        prof.accuracy = round((prof.questions_solved / prof.questions_attempted) * 100.0, 2) if prof.questions_attempted else 0.0
        prof.updated_at = now

    # Mark MCQ item & day completed on PreparationPlan
    target_item_id = payload.item_id or f"{task_id}-mcq"
    done_set = set(plan.completed_tasks or [])
    done_set.add(target_item_id)
    roadmap = list(plan.weekly_roadmap or [])
    for wk in roadmap:
        for day in wk.get("days") or []:
            if day.get("task_id") == task_id:
                d_items = day.get("items") or []
                for di in d_items:
                    if di.get("item_id") == target_item_id or di.get("type") == "mcq_quiz":
                        di["completed"] = True
                        di["score_pct"] = score_pct
                if d_items and all(di.get("completed") for di in d_items):
                    day["completed"] = True
                    done_set.add(task_id)
    plan.completed_tasks = sorted(done_set)
    plan.weekly_roadmap = roadmap
    flag_modified(plan, "weekly_roadmap")

    await db.commit()

    try:
        await PreparationPlanService.maybe_regenerate_after_event(
            db=db,
            user_id=user.id,
            company_id=plan.company_id,
            trigger_reason="plan_mcq_completed",
        )
    except Exception:
        pass

    return {
        "task_id": task_id,
        "item_id": target_item_id,
        "correct_count": correct_count,
        "total_count": total_q,
        "score_pct": score_pct,
        "results": results_out,
        "updated_skills": list(updated_skills_map.values()),
    }


@router.get("/{plan_id}")
async def get_plan_version_detail(
    plan_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    plan = (
        await db.execute(
            select(PreparationPlan).where(PreparationPlan.id == plan_id, PreparationPlan.user_id == user.id)
        )
    ).scalars().first()
    if not plan:
        raise HTTPException(status_code=404, detail="Preparation plan version not found")
    return plan_to_dict(plan)
