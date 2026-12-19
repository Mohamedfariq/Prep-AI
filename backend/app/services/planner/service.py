"""
Module 10: Company-Specific Preparation Plan Generator & Immutable Versioning Engine.
Computes:
- Company Readiness Score: Ready(c) = 100 * sum(W(c, t) * mastery_t)
- Topic Priority & Adaptive Rebalancing: Priority(c, t) = W(c, t) * (1 - mastery_t),
  stalled-topic 1.3x boost, and strong-topic (>0.85) time borrowing with exact budget normalization.
- 4-Stage Multi-Week Roadmap (Fundamentals, Company-Specific OA, Technical Interview Prep, Mock Assessments).
- Immutable Plan Versioning (`preparation_plans`), structured diffs, and event/weekly regeneration hooks.
"""

from datetime import datetime, timedelta, timezone
import logging
from typing import Any
import uuid
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate import CandidateProfile
from app.models.company import Company
from app.models.oa import OAAttempt, OAQuestionResult, PerformanceHistory
from app.models.planner import PreparationPlan
from app.models.skill_intelligence import CandidateAttempt
from app.recommendation.service import (
    generate_recommendations_bundle,
    normalize_company_topic_weights,
)
from app.services.collection.company_mapper import CompanyMapper
from app.services.oa_engine.coding_bank import CodingBank
from app.services.oa_engine.cs_mcq_bank import CSMCQBank
from app.services.personalization.config_loader import load_personalization_config
from app.services.personalization.engine import _build_default_topic_weights
from app.services.skill_model.analytics import SkillAnalyticsService
from app.services.skill_model.profile_service import SkillIntelligenceService

logger = logging.getLogger(__name__)


def _match_topic_skill(topic_name: str, skills_by_key: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    low = topic_name.strip().lower()
    if low in skills_by_key:
        return skills_by_key[low]
    for k, sk in skills_by_key.items():
        if low in k or k in low:
            return sk
    return None


def compute_company_readiness(
    company_weights: dict[str, float],
    skill_items: list[dict[str, Any]],
    stalled_topic_ids: set[str] | None = None,
    strong_threshold: float = 0.85,
    weak_threshold: float = 0.55,
) -> dict[str, Any]:
    """
    Implements: Ready(c) = 100 * sum(W(c, t) * mastery_t)
    Returns readiness score, per-topic contribution breakdown, and strong/weak/stalled sets.
    Note: Indicator of syllabus preparation only; not a selection probability.
    """
    weights_src = company_weights or _build_default_topic_weights(skill_items)
    # Guarantee W(c, t) sums to 1.0 cleanly
    w_sum = sum(max(0.0, float(v)) for v in weights_src.values()) or 1.0
    norm_weights = {k: float(v) / w_sum for k, v in weights_src.items() if float(v) > 0}

    skills_by_key: dict[str, dict[str, Any]] = {}
    for sk in skill_items:
        skills_by_key[str(sk["topic"]).lower()] = sk
        skills_by_key[str(sk["topic_id"]).lower()] = sk

    stalled_set = {s.lower() for s in (stalled_topic_ids or set())}
    contributions: list[dict[str, Any]] = []
    strong_topics: list[str] = []
    weak_topics: list[str] = []
    stalled_topics: list[str] = []
    readiness_sum = 0.0

    for topic_name, weight in norm_weights.items():
        sk = _match_topic_skill(topic_name, skills_by_key)
        t_id = str(sk["topic_id"]) if sk else topic_name.lower().replace(" ", "-")
        mastery_t = float(sk["prerequisite_adjusted_mastery"]) if sk else 0.35
        contrib_pts = 100.0 * weight * mastery_t
        readiness_sum += contrib_pts

        is_stalled = (t_id.lower() in stalled_set) or (topic_name.lower() in stalled_set)
        if is_stalled:
            status = "stalled"
            stalled_topics.append(topic_name)
        elif mastery_t >= strong_threshold:
            status = "strong"
            strong_topics.append(topic_name)
        elif mastery_t < weak_threshold:
            status = "weak"
            weak_topics.append(topic_name)
        else:
            status = "developing"

        contributions.append({
            "topic": topic_name,
            "topic_id": t_id,
            "weight": round(weight, 4),
            "mastery": round(mastery_t, 4),
            "contribution_points": round(contrib_pts, 2),
            "status": status,
        })

    contributions.sort(key=lambda x: x["weight"], reverse=True)
    return {
        "readiness_score": round(min(100.0, max(0.0, readiness_sum)), 2),
        "contributions": contributions,
        "strong_topics": strong_topics,
        "weak_topics": weak_topics,
        "stalled_topics": stalled_topics,
        "disclaimer": "Preparation readiness indicator computed from company topic weights and mastery; not a hiring selection probability.",
    }


def allocate_weekly_topics(
    contributions: list[dict[str, Any]],
    weekly_budget_hours: float,
    planner_cfg: dict[str, Any],
) -> list[dict[str, Any]]:
    """
    Distributes weekly study hours using:
        Priority(c, t) = W(c, t) * (1 - mastery_t)
    with configurable stalled-topic priority boost (default 1.3x), time borrowing
    from strong topics (mastery > 0.85) preserving minimum practice hours, and
    exact normalization to `weekly_budget_hours`.
    """
    budget = max(1.0, float(weekly_budget_hours))
    stalled_mult = float(planner_cfg.get("stalled_boost_multiplier", 1.30))
    strong_thresh = float(planner_cfg.get("strong_mastery_threshold", 0.85))
    min_strong_share_total = float(planner_cfg.get("min_strong_topic_share", 0.08))
    borrow_fraction = float(planner_cfg.get("borrow_fraction_from_strong", 0.45))

    if not contributions:
        return []

    rows: list[dict[str, Any]] = []
    for item in contributions:
        w = float(item["weight"])
        m = float(item["mastery"])
        is_stalled = item["status"] == "stalled"
        base_prio = w * max(0.04, 1.0 - m)
        effective_prio = base_prio * (stalled_mult if is_stalled else 1.0)
        rows.append({
            **item,
            "base_priority": round(base_prio, 5),
            "boosted_priority": round(effective_prio, 5),
            "stalled_boosted": is_stalled,
            "boost_multiplier": stalled_mult if is_stalled else 1.0,
        })

    total_prio = sum(r["boosted_priority"] for r in rows) or 1.0
    for r in rows:
        r["initial_hours"] = budget * (r["boosted_priority"] / total_prio)
        r["allocated_hours"] = r["initial_hours"]

    # Adaptive Rebalancing: borrow surplus time from topics with mastery > 0.85
    strong_rows = [r for r in rows if float(r["mastery"]) > strong_thresh]
    needy_rows = [r for r in rows if float(r["mastery"]) <= strong_thresh]

    if strong_rows and needy_rows:
        per_strong_min = min(0.5, (budget * min_strong_share_total) / max(1, len(strong_rows)))
        borrowed_pool = 0.0
        for sr in strong_rows:
            min_keep = min(sr["initial_hours"], max(0.15, per_strong_min))
            lendable = max(0.0, sr["initial_hours"] - min_keep) * borrow_fraction
            sr["allocated_hours"] = sr["initial_hours"] - lendable
            borrowed_pool += lendable

        needy_prio_sum = sum(r["boosted_priority"] for r in needy_rows) or 1.0
        for nr in needy_rows:
            nr["allocated_hours"] += borrowed_pool * (nr["boosted_priority"] / needy_prio_sum)

    # Exact normalization to candidate weekly study-hour budget (eliminate float rounding drift)
    raw_sum = sum(r["allocated_hours"] for r in rows) or 1.0
    scale = budget / raw_sum
    rounded_hours: list[float] = []
    for r in rows:
        exact = r["allocated_hours"] * scale
        r["allocated_hours"] = round(exact, 2)
        rounded_hours.append(r["allocated_hours"])

    drift = round(budget - sum(rounded_hours), 2)
    if rows and abs(drift) > 0:
        max_idx = max(range(len(rows)), key=lambda i: rows[i]["allocated_hours"])
        rows[max_idx]["allocated_hours"] = round(max(0.05, rows[max_idx]["allocated_hours"] + drift), 2)

    for r in rows:
        r["allocated_minutes"] = int(round(r["allocated_hours"] * 60))
        r["borrowed_delta_hours"] = round(r["allocated_hours"] - r["initial_hours"], 2)
        r["allocation_share_percent"] = round((r["allocated_hours"] / budget) * 100.0, 1)

    rows.sort(key=lambda x: (-x["allocated_hours"], -x["weight"]))
    return rows


def build_weekly_roadmap(
    company_name: str,
    allocations: list[dict[str, Any]],
    recommended_questions: list[dict[str, Any]],
    weekly_hours: float,
    readiness_score: float,
    plan_weeks: int = 4,
    completed_task_ids: set[str] | None = None,
    company_id: str = "amazon",
) -> list[dict[str, Any]]:
    """
    Organizes multi-week preparation into 4 progressive stages:
    1. Fundamentals, 2. Company-Specific OA, 3. Technical Interview Preparation, 4. Mock Assessments.
    Every day carries concrete attemptable items (`coding_problem`, `mcq_quiz`, `mock_oa`, `mock_interview`)
    backed by CodingBank, recommended SQL problems, curated CSMCQBank/AptitudeBank, and live mock launchers.
    """
    done_set = completed_task_ids or set()
    q_by_topic: dict[str, list[dict[str, Any]]] = {}
    for q in recommended_questions:
        q_by_topic.setdefault(str(q.get("topic") or "Arrays").lower(), []).append(q)

    exec_problems = CodingBank.get_all()
    cs_mcqs = CSMCQBank.get_all_questions()

    def _pick_coding_problems_for_day(topic_name: str, w_num: int, d_num: int, count: int = 2) -> list[dict[str, Any]]:
        low_t = topic_name.lower()
        # Prefer CodingBank problems matching topic first so sample test cases always run out of the box
        topic_cb = [p for p in exec_problems if any(low_t in pt.lower() or pt.lower() in low_t for pt in p.topics)]
        rec_matches = q_by_topic.get(low_t, [])
        pool: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for p in topic_cb:
            if p.id not in seen_ids:
                pool.append({
                    "question_id": p.id,
                    "title": p.title,
                    "difficulty": p.difficulty,
                    "topic": topic_name,
                    "has_executable_tests": True,
                })
                seen_ids.add(p.id)
        for r in rec_matches:
            rid = str(r.get("question_id"))
            if rid not in seen_ids:
                pool.append({
                    "question_id": rid,
                    "title": r.get("title", rid),
                    "difficulty": r.get("difficulty", "Medium"),
                    "topic": r.get("topic", topic_name),
                    "has_executable_tests": bool(r.get("has_executable_tests", False)),
                })
                seen_ids.add(rid)
        if not pool:
            for p in exec_problems:
                if p.id not in seen_ids:
                    pool.append({
                        "question_id": p.id,
                        "title": p.title,
                        "difficulty": p.difficulty,
                        "topic": p.topics[0] if p.topics else topic_name,
                        "has_executable_tests": True,
                    })
                    seen_ids.add(p.id)

        picked: list[dict[str, Any]] = []
        for idx_p in range(min(count, len(pool))):
            picked.append(pool[(w_num * 3 + d_num * 2 + idx_p) % len(pool)])
        return picked

    def _pick_mcq_ids(topic_name: str, w_num: int, d_num: int) -> tuple[list[str], str]:
        low_t = topic_name.lower()
        matched_cs = [c for c in cs_mcqs if low_t in c.topic.lower() or c.topic.lower() in low_t]
        if matched_cs:
            return [c.id for c in matched_cs[:4]], matched_cs[0].topic
        # Rotate core CS fundamentals + quantitative aptitude cleanly
        offset = (w_num + d_num) % max(1, len(cs_mcqs))
        rotated = [cs_mcqs[(offset + i) % len(cs_mcqs)].id for i in range(min(3, len(cs_mcqs)))]
        return rotated, "CS Fundamentals & Aptitude"

    # Adapt emphasis smoothly across readiness levels
    if readiness_score < 50.0:
        stage_focus_by_week = [
            "Fundamentals",
            "Company-Specific OA",
            "Technical Interview Preparation",
            "Mock Assessments",
        ]
    elif readiness_score < 75.0:
        stage_focus_by_week = [
            "Company-Specific OA",
            "Technical Interview Preparation",
            "Fundamentals",
            "Mock Assessments",
        ]
    else:
        stage_focus_by_week = [
            "Company-Specific OA",
            "Technical Interview Preparation",
            "Mock Assessments",
            "Mock Assessments",
        ]

    top_topics = allocations[:7] if allocations else []
    weeks: list[dict[str, Any]] = []
    day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

    for w_idx in range(1, max(1, int(plan_weeks)) + 1):
        primary_stage = stage_focus_by_week[(w_idx - 1) % len(stage_focus_by_week)]
        weekly_total_minutes = int(round(weekly_hours * 60))
        daily_activities: list[dict[str, Any]] = []
        used_week_mins = 0

        for d_idx, day_name in enumerate(day_names):
            task_id = f"w{w_idx}-d{d_idx + 1}"
            day_items: list[dict[str, Any]] = []

            if d_idx < 5 and top_topics:
                topic_row = top_topics[(d_idx + w_idx - 1) % len(top_topics)]
                t_name = topic_row["topic"]
                stage = (
                    "Fundamentals"
                    if (w_idx == 1 and d_idx < 3) or topic_row["status"] in ("weak", "stalled")
                    else ("Company-Specific OA" if d_idx % 2 == 0 else "Technical Interview Preparation")
                )
                day_mins = max(25, int(round(weekly_total_minutes * 0.14)))

                chosen_problems = _pick_coding_problems_for_day(t_name, w_idx, d_idx, count=2 if stage != "Technical Interview Preparation" else 1)
                for p_i, cp in enumerate(chosen_problems):
                    item_id = f"{task_id}-p{p_i + 1}"
                    day_items.append({
                        "item_id": item_id,
                        "type": "coding_problem",
                        "question_id": cp["question_id"],
                        "title": cp["title"],
                        "topic": cp["topic"],
                        "difficulty": cp["difficulty"],
                        "estimated_minutes": 25 if cp["difficulty"] == "Medium" else (15 if cp["difficulty"] == "Easy" else 40),
                        "has_executable_tests": cp["has_executable_tests"],
                        "completed": item_id in done_set,
                    })

                mcq_ids, mcq_topic = _pick_mcq_ids(t_name, w_idx, d_idx)
                mcq_item_id = f"{task_id}-mcq"
                day_items.append({
                    "item_id": mcq_item_id,
                    "type": "mcq_quiz",
                    "title": f"{mcq_topic} Quiz ({len(mcq_ids) + 2} Qs)",
                    "topic": t_name,
                    "mcq_ids": mcq_ids,
                    "aptitude_count": 2,
                    "estimated_minutes": 15,
                    "completed": mcq_item_id in done_set,
                })

                if stage == "Technical Interview Preparation":
                    iv_item_id = f"{task_id}-iv"
                    day_items.append({
                        "item_id": iv_item_id,
                        "type": "mock_interview",
                        "title": f"{company_name} Technical Interview ({t_name})",
                        "topic": t_name,
                        "company_id": company_id,
                        "round_number": 2,
                        "estimated_minutes": 30,
                        "completed": iv_item_id in done_set,
                    })

                activity_text = (
                    f"{t_name} ({topic_row['status'].upper()}): {len(chosen_problems)} coding problem(s) + MCQ drill"
                    + (" + Mock Interview" if stage == "Technical Interview Preparation" else "")
                )
            elif d_idx == 5:
                stage = "Company-Specific OA"
                t_name = top_topics[0]["topic"] if top_topics else "Mixed DSA"
                day_mins = max(45, int(round(weekly_total_minutes * 0.16)))
                oa_item_id = f"{task_id}-oa"
                day_items.append({
                    "item_id": oa_item_id,
                    "type": "mock_oa",
                    "title": f"{company_name} Timed Mock OA (Coding + Aptitude + CS MCQs)",
                    "topic": t_name,
                    "company_id": company_id,
                    "estimated_minutes": day_mins,
                    "completed": oa_item_id in done_set,
                })
                mcq_ids, mcq_topic = _pick_mcq_ids(t_name, w_idx, d_idx)
                mcq_item_id = f"{task_id}-mcq"
                day_items.append({
                    "item_id": mcq_item_id,
                    "type": "mcq_quiz",
                    "title": f"OA Warmup: {mcq_topic} ({len(mcq_ids) + 2} Qs)",
                    "topic": t_name,
                    "mcq_ids": mcq_ids,
                    "aptitude_count": 2,
                    "estimated_minutes": 15,
                    "completed": mcq_item_id in done_set,
                })
                activity_text = f"{company_name} Timed OA Simulation + Pre-OA MCQ Warmup"
            else:
                stage = "Mock Assessments"
                t_name = "Full Loop"
                day_mins = max(30, weekly_total_minutes - used_week_mins)
                iv_item_id = f"{task_id}-iv"
                day_items.append({
                    "item_id": iv_item_id,
                    "type": "mock_interview",
                    "title": f"{company_name} End-to-End Voice Mock Interview",
                    "topic": t_name,
                    "company_id": company_id,
                    "round_number": 2,
                    "estimated_minutes": day_mins,
                    "completed": iv_item_id in done_set,
                })
                rev_probs = _pick_coding_problems_for_day(
                    top_topics[min(1, len(top_topics) - 1)]["topic"] if top_topics else "Arrays",
                    w_idx,
                    d_idx,
                    count=1,
                )
                if rev_probs:
                    rp = rev_probs[0]
                    rev_id = f"{task_id}-p1"
                    day_items.append({
                        "item_id": rev_id,
                        "type": "coding_problem",
                        "question_id": rp["question_id"],
                        "title": f"Review Problem: {rp['title']}",
                        "topic": rp["topic"],
                        "difficulty": rp["difficulty"],
                        "estimated_minutes": 25,
                        "has_executable_tests": rp["has_executable_tests"],
                        "completed": rev_id in done_set,
                    })
                activity_text = f"{company_name} Full Mock Interview & Weak-Topic Code Review"

            if d_idx < 6:
                used_week_mins += day_mins

            day_completed = (task_id in done_set) or (bool(day_items) and all(di["completed"] for di in day_items))
            daily_activities.append({
                "task_id": task_id,
                "day": day_name,
                "stage": stage,
                "topic": t_name,
                "activity": activity_text,
                "estimated_minutes": day_mins,
                "items": day_items,
                "completed": day_completed,
            })

        stages_breakdown = {
            "Fundamentals": sum(d["estimated_minutes"] for d in daily_activities if d["stage"] == "Fundamentals"),
            "Company-Specific OA": sum(d["estimated_minutes"] for d in daily_activities if d["stage"] == "Company-Specific OA"),
            "Technical Interview Preparation": sum(
                d["estimated_minutes"] for d in daily_activities if d["stage"] == "Technical Interview Preparation"
            ),
            "Mock Assessments": sum(d["estimated_minutes"] for d in daily_activities if d["stage"] == "Mock Assessments"),
        }

        weeks.append({
            "week_number": w_idx,
            "theme": f"Week {w_idx}: {primary_stage} Focus",
            "primary_stage": primary_stage,
            "total_minutes": sum(d["estimated_minutes"] for d in daily_activities),
            "stage_minutes": stages_breakdown,
            "days": daily_activities,
        })

    return weeks


def compute_version_diff(
    previous_plan: PreparationPlan | None,
    current_readiness: float,
    current_contributions: list[dict[str, Any]],
    current_allocations: list[dict[str, Any]],
    weekly_hours: float,
    trigger_reason: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Computes structured diff and deterministic human-readable change reasons between plan versions."""
    if not previous_plan:
        reasons = [{
            "category": "initial_plan",
            "topic": None,
            "delta": round(current_readiness, 2),
            "summary": f"Generated v1 roadmap ({weekly_hours}h/week) with baseline company readiness {round(current_readiness, 1)}%.",
        }]
        return reasons, {
            "previous_version": None,
            "readiness_delta": round(current_readiness, 2),
            "budget_delta_hours": 0.0,
            "allocation_deltas": [],
            "new_weaknesses": [c["topic"] for c in current_contributions if c["status"] in ("weak", "stalled")],
            "resolved_weaknesses": [],
        }

    prev_alloc_map = {a["topic"]: a for a in (previous_plan.topic_allocations or [])}
    curr_alloc_map = {a["topic"]: a for a in current_allocations}
    prev_rb = previous_plan.readiness_breakdown or {}
    prev_weak = set(prev_rb.get("weak_topics") or []) | set(prev_rb.get("stalled_topics") or [])
    curr_weak = {c["topic"] for c in current_contributions if c["status"] in ("weak", "stalled")}

    new_weaknesses = sorted(curr_weak - prev_weak)
    resolved_weaknesses = sorted(prev_weak - curr_weak)

    readiness_delta = round(current_readiness - float(previous_plan.readiness_score or 0.0), 2)
    budget_delta = round(float(weekly_hours) - float(previous_plan.weekly_study_hours or 0.0), 2)

    allocation_deltas: list[dict[str, Any]] = []
    change_reasons: list[dict[str, Any]] = []

    if abs(readiness_delta) >= 0.5:
        direction = "improved" if readiness_delta > 0 else "declined"
        change_reasons.append({
            "category": "readiness_change",
            "topic": None,
            "delta": readiness_delta,
            "summary": f"Company readiness {direction} by {abs(readiness_delta):.1f} pts ({float(previous_plan.readiness_score):.1f}% -> {current_readiness:.1f}%).",
        })

    if abs(budget_delta) >= 0.25:
        change_reasons.append({
            "category": "budget_change",
            "topic": None,
            "delta": budget_delta,
            "summary": f"Weekly study budget updated from {previous_plan.weekly_study_hours}h to {weekly_hours}h ({budget_delta:+.1f}h).",
        })

    all_topics = sorted(set(prev_alloc_map.keys()) | set(curr_alloc_map.keys()))
    for t in all_topics:
        p_hrs = float(prev_alloc_map.get(t, {}).get("allocated_hours", 0.0))
        c_hrs = float(curr_alloc_map.get(t, {}).get("allocated_hours", 0.0))
        d_hrs = round(c_hrs - p_hrs, 2)
        p_mast = float(prev_alloc_map.get(t, {}).get("mastery", 0.0))
        c_mast = float(curr_alloc_map.get(t, {}).get("mastery", 0.0))
        d_mast = round(c_mast - p_mast, 3)

        if abs(d_hrs) >= 0.1 or abs(d_mast) >= 0.03:
            allocation_deltas.append({
                "topic": t,
                "previous_hours": round(p_hrs, 2),
                "current_hours": round(c_hrs, 2),
                "delta_hours": d_hrs,
                "mastery_delta": d_mast,
                "status": curr_alloc_map.get(t, {}).get("status", "developing"),
            })

        if abs(d_hrs) >= 0.25:
            status = curr_alloc_map.get(t, {}).get("status", "developing")
            note = " (1.3x stalled boost)" if status == "stalled" else ""
            change_reasons.append({
                "category": "allocation_shift",
                "topic": t,
                "delta": d_hrs,
                "summary": f"{t}: {p_hrs:.2f}h -> {c_hrs:.2f}h ({d_hrs:+.2f}h){note}.",
            })

    for nw in new_weaknesses:
        change_reasons.append({
            "category": "new_weakness",
            "topic": nw,
            "delta": -1,
            "summary": f"Newly detected weak/stalled area: {nw}; rebalanced hours upward.",
        })
    for rw in resolved_weaknesses:
        change_reasons.append({
            "category": "mastery_improved",
            "topic": rw,
            "delta": 1,
            "summary": f"Mastery progressed out of weak threshold in {rw}.",
        })

    if not change_reasons:
        change_reasons.append({
            "category": trigger_reason,
            "topic": None,
            "delta": 0,
            "summary": f"Refreshed plan version via trigger '{trigger_reason}'.",
        })

    allocation_deltas.sort(key=lambda x: abs(x["delta_hours"]), reverse=True)
    return change_reasons, {
        "previous_version": int(previous_plan.version),
        "readiness_delta": readiness_delta,
        "budget_delta_hours": budget_delta,
        "allocation_deltas": allocation_deltas,
        "new_weaknesses": new_weaknesses,
        "resolved_weaknesses": resolved_weaknesses,
    }


def plan_to_dict(plan: PreparationPlan) -> dict[str, Any]:
    return {
        "id": plan.id,
        "user_id": plan.user_id,
        "company_id": plan.company_id,
        "company_name": plan.company_name,
        "version": int(plan.version),
        "is_current": bool(plan.is_current),
        "previous_version_id": plan.previous_version_id,
        "trigger_reason": plan.trigger_reason,
        "weekly_study_hours": float(plan.weekly_study_hours),
        "plan_weeks": int(plan.plan_weeks),
        "readiness_score": float(plan.readiness_score),
        "readiness_breakdown": plan.readiness_breakdown or {},
        "topic_allocations": plan.topic_allocations or [],
        "weekly_roadmap": plan.weekly_roadmap or [],
        "completed_tasks": plan.completed_tasks or [],
        "change_reasons": plan.change_reasons or [],
        "diff_summary": plan.diff_summary or {},
        "personalization_snapshot": plan.personalization_snapshot or {},
        "created_at": plan.created_at.isoformat() if plan.created_at else None,
    }


class PreparationPlanService:
    """Service orchestrating company preparation plans, versioning, diffs, and adaptive triggers."""

    @classmethod
    async def detect_stalled_topics(
        cls,
        db: AsyncSession,
        user_id: str,
        skill_items: list[dict[str, Any]],
        planner_cfg: dict[str, Any],
    ) -> set[str]:
        """Identifies topics where repeated practice hasn't lifted effective mastery out of the weak zone."""
        min_attempts = int(planner_cfg.get("stalled_min_attempts", 2))
        window_days = int(planner_cfg.get("stalled_window_days", 14))
        since = datetime.now(timezone.utc) - timedelta(days=window_days)

        # 1. Repeated mistakes >= 2 on a topic in recent window -> strong stall signal
        repeated = await SkillAnalyticsService.get_repeated_mistakes(
            db=db,
            user_id=user_id,
            start_date=since,
            min_occurrences=2,
        )
        stalled_ids: set[str] = {str(r["topic_id"]).lower() for r in repeated if r.get("topic_id")}

        # 2. Failed historical attempts >= min_attempts on low-mastery topics
        attempts_rows = (
            await db.execute(
                select(CandidateAttempt.topic_id, CandidateAttempt.topic, CandidateAttempt.correct)
                .where(CandidateAttempt.user_id == user_id, CandidateAttempt.timestamp >= since)
            )
        ).all()
        fail_counts: dict[str, int] = {}
        for tid, tname, corr in attempts_rows:
            if not corr:
                key = str(tid or tname or "").lower()
                if key:
                    fail_counts[key] = fail_counts.get(key, 0) + 1

        for sk in skill_items:
            tid = str(sk["topic_id"]).lower()
            tname = str(sk["topic"]).lower()
            eff_m = float(sk["prerequisite_adjusted_mastery"])
            att_cnt = int(sk.get("attempts") or 0)
            if eff_m < 0.55 and (att_cnt >= min_attempts + 1 or fail_counts.get(tid, 0) >= min_attempts or fail_counts.get(tname, 0) >= min_attempts):
                stalled_ids.add(tid)

        return stalled_ids

    @classmethod
    async def resolve_company_weights(
        cls,
        db: AsyncSession,
        company_input: str | None,
        user_id: str,
    ) -> tuple[str, str, dict[str, float]]:
        prof = (await db.execute(select(CandidateProfile).where(CandidateProfile.user_id == user_id))).scalars().first()
        raw_comp = company_input or (prof.target_company if prof else None) or "amazon"
        c_name, c_slug = CompanyMapper.map_company_name(raw_comp)
        comp_row = (
            await db.execute(
                select(Company).where(
                    (Company.company_id == c_slug) | (Company.name.ilike(c_name))
                )
            )
        ).scalars().first()
        weights: dict[str, float] = {}
        if comp_row:
            c_name = comp_row.name
            c_slug = comp_row.company_id
            if comp_row.topic_profile:
                weights = normalize_company_topic_weights(comp_row.topic_profile)
        return c_slug, c_name, weights

    @classmethod
    async def get_company_readiness_only(
        cls,
        db: AsyncSession,
        user_id: str,
        company_id: str | None = None,
    ) -> dict[str, Any]:
        cfg = load_personalization_config()
        planner_cfg = cfg.get("planner") or {}
        c_slug, c_name, company_weights = await cls.resolve_company_weights(db, company_id, user_id)
        skill_snapshot = await SkillIntelligenceService.get_enhanced_skill_profile(db, user_id)
        stalled_ids = await cls.detect_stalled_topics(db, user_id, skill_snapshot["skills"], planner_cfg)
        readiness = compute_company_readiness(
            company_weights=company_weights,
            skill_items=skill_snapshot["skills"],
            stalled_topic_ids=stalled_ids,
            strong_threshold=float(planner_cfg.get("strong_mastery_threshold", 0.85)),
        )
        return {
            "company_id": c_slug,
            "company_name": c_name,
            **readiness,
            "evaluated_at": datetime.now(timezone.utc).isoformat(),
        }

    @classmethod
    async def generate_plan_version(
        cls,
        db: AsyncSession,
        user_id: str,
        company_id: str | None = None,
        weekly_hours: float | None = None,
        plan_weeks: int | None = None,
        trigger_reason: str = "manual",
    ) -> dict[str, Any]:
        """Generates and persists a brand new immutable PreparationPlan version for `(user_id, company_id)`."""
        cfg = load_personalization_config()
        planner_cfg = cfg.get("planner") or {}

        prof = (await db.execute(select(CandidateProfile).where(CandidateProfile.user_id == user_id))).scalars().first()
        eff_hours = float(
            weekly_hours
            if weekly_hours is not None
            else (getattr(prof, "weekly_study_hours", None) or planner_cfg.get("default_weekly_hours", 10.0))
        )
        eff_hours = max(
            float(planner_cfg.get("min_weekly_hours", 2.0)),
            min(float(planner_cfg.get("max_weekly_hours", 60.0)), eff_hours),
        )
        eff_weeks = int(plan_weeks or planner_cfg.get("default_plan_weeks", 4))

        c_slug, c_name, company_weights = await cls.resolve_company_weights(db, company_id, user_id)

        # Fetch existing versions cleanly without mutating historical snapshots
        existing_current = (
            await db.execute(
                select(PreparationPlan)
                .where(
                    PreparationPlan.user_id == user_id,
                    PreparationPlan.company_id == c_slug,
                )
                .order_by(desc(PreparationPlan.version))
                .limit(1)
            )
        ).scalars().first()

        next_version = (int(existing_current.version) + 1) if existing_current else 1
        prev_completed = set(existing_current.completed_tasks or []) if existing_current else set()

        skill_snapshot = await SkillIntelligenceService.get_enhanced_skill_profile(db, user_id)
        stalled_ids = await cls.detect_stalled_topics(db, user_id, skill_snapshot["skills"], planner_cfg)

        readiness = compute_company_readiness(
            company_weights=company_weights,
            skill_items=skill_snapshot["skills"],
            stalled_topic_ids=stalled_ids,
            strong_threshold=float(planner_cfg.get("strong_mastery_threshold", 0.85)),
        )
        allocations = allocate_weekly_topics(
            contributions=readiness["contributions"],
            weekly_budget_hours=eff_hours,
            planner_cfg=planner_cfg,
        )

        # Pull Phase 2 recommendations (non-destructive if daily list is separate)
        daily_mins = max(20, int(round((eff_hours * 60.0) / 6.0)))
        rec_bundle = await generate_recommendations_bundle(
            db=db,
            user_id=user_id,
            company_id=c_slug,
            daily_minutes=daily_mins,
            limit=12,
            persist=False,
        )

        roadmap = build_weekly_roadmap(
            company_name=c_name,
            allocations=allocations,
            recommended_questions=rec_bundle["questions"],
            weekly_hours=eff_hours,
            readiness_score=readiness["readiness_score"],
            plan_weeks=eff_weeks,
            completed_task_ids=prev_completed,
            company_id=c_slug,
        )

        change_reasons, diff_summary = compute_version_diff(
            previous_plan=existing_current,
            current_readiness=readiness["readiness_score"],
            current_contributions=readiness["contributions"],
            current_allocations=allocations,
            weekly_hours=eff_hours,
            trigger_reason=trigger_reason,
        )

        if existing_current and existing_current.is_current:
            existing_current.is_current = False

        # Save weekly budget preference onto CandidateProfile if present
        if prof and weekly_hours is not None:
            prof.weekly_study_hours = eff_hours

        new_plan = PreparationPlan(
            id=str(uuid.uuid4()),
            user_id=user_id,
            company_id=c_slug,
            company_name=c_name,
            version=next_version,
            is_current=True,
            previous_version_id=existing_current.id if existing_current else None,
            trigger_reason=trigger_reason,
            weekly_study_hours=eff_hours,
            plan_weeks=eff_weeks,
            readiness_score=readiness["readiness_score"],
            readiness_breakdown=readiness,
            topic_allocations=allocations,
            weekly_roadmap=roadmap,
            completed_tasks=sorted(prev_completed),
            change_reasons=change_reasons,
            diff_summary=diff_summary,
            personalization_snapshot={
                "company_topic_weights": company_weights,
                "elo_rating": skill_snapshot["profile"]["elo_rating"],
                "recommended_difficulty": skill_snapshot["profile"]["recommended_difficulty"],
                "recommended_questions_count": len(rec_bundle["questions"]),
                "recommended_questions": rec_bundle["questions"][:6],
            },
            created_at=datetime.now(timezone.utc),
        )
        db.add(new_plan)
        await db.commit()
        await db.refresh(new_plan)
        return plan_to_dict(new_plan)

    @classmethod
    async def maybe_regenerate_after_event(
        cls,
        db: AsyncSession,
        user_id: str,
        company_id: str | None = None,
        trigger_reason: str = "mock_oa_completed",
        force: bool = False,
    ) -> dict[str, Any] | None:
        """
        Checks whether an active plan warrants a new version after a mock assessment,
        weekly cycle, budget change, or company topic-weight shift.
        Never mutates historical rows; creates a new version only when material change occurs (or force=True).
        """
        cfg = load_personalization_config()
        planner_cfg = cfg.get("planner") or {}
        c_slug, _, weights = await cls.resolve_company_weights(db, company_id, user_id)

        current_plan = (
            await db.execute(
                select(PreparationPlan)
                .where(
                    PreparationPlan.user_id == user_id,
                    PreparationPlan.company_id == c_slug,
                )
                .order_by(desc(PreparationPlan.version))
                .limit(1)
            )
        ).scalars().first()

        if not current_plan:
            return await cls.generate_plan_version(
                db=db,
                user_id=user_id,
                company_id=c_slug,
                trigger_reason=trigger_reason,
            )

        if force:
            return await cls.generate_plan_version(
                db=db,
                user_id=user_id,
                company_id=c_slug,
                weekly_hours=current_plan.weekly_study_hours,
                plan_weeks=current_plan.plan_weeks,
                trigger_reason=trigger_reason,
            )

        # Check material readiness / weekly age / weight shift / budget shift
        skill_snapshot = await SkillIntelligenceService.get_enhanced_skill_profile(db, user_id)
        stalled_ids = await cls.detect_stalled_topics(db, user_id, skill_snapshot["skills"], planner_cfg)
        live_readiness = compute_company_readiness(
            company_weights=weights,
            skill_items=skill_snapshot["skills"],
            stalled_topic_ids=stalled_ids,
            strong_threshold=float(planner_cfg.get("strong_mastery_threshold", 0.85)),
        )
        readiness_delta = abs(live_readiness["readiness_score"] - float(current_plan.readiness_score or 0.0))
        min_delta = float(planner_cfg.get("material_readiness_delta", 4.0))

        prev_rb = current_plan.readiness_breakdown or {}
        prev_weak = set(prev_rb.get("weak_topics") or []) | set(prev_rb.get("stalled_topics") or [])
        curr_weak = set(live_readiness["weak_topics"]) | set(live_readiness["stalled_topics"])

        created_at = current_plan.created_at
        if created_at and created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        age_days = ((datetime.now(timezone.utc) - created_at).total_seconds() / 86400.0) if created_at else 0.0
        weekly_due = trigger_reason == "weekly_schedule" and age_days >= float(planner_cfg.get("weekly_regeneration_days", 7))

        prev_weights = (current_plan.personalization_snapshot or {}).get("company_topic_weights") or {}
        weights_changed = any(abs(weights.get(k, 0.0) - prev_weights.get(k, 0.0)) >= 0.05 for k in set(weights) | set(prev_weights))

        prof = (await db.execute(select(CandidateProfile).where(CandidateProfile.user_id == user_id))).scalars().first()
        budget_changed = bool(
            prof
            and prof.weekly_study_hours
            and abs(float(prof.weekly_study_hours) - float(current_plan.weekly_study_hours))
            >= float(planner_cfg.get("material_budget_delta_hours", 2.0))
        )

        if readiness_delta >= min_delta or prev_weak != curr_weak or weekly_due or weights_changed or budget_changed:
            return await cls.generate_plan_version(
                db=db,
                user_id=user_id,
                company_id=c_slug,
                weekly_hours=float(prof.weekly_study_hours) if (prof and prof.weekly_study_hours) else current_plan.weekly_study_hours,
                plan_weeks=current_plan.plan_weeks,
                trigger_reason=trigger_reason,
            )

        return None

    @classmethod
    async def compare_versions(
        cls,
        db: AsyncSession,
        user_id: str,
        from_version_id: str,
        to_version_id: str,
    ) -> dict[str, Any]:
        plan_a = (
            await db.execute(
                select(PreparationPlan).where(PreparationPlan.id == from_version_id, PreparationPlan.user_id == user_id)
            )
        ).scalars().first()
        plan_b = (
            await db.execute(
                select(PreparationPlan).where(PreparationPlan.id == to_version_id, PreparationPlan.user_id == user_id)
            )
        ).scalars().first()
        if not plan_a or not plan_b:
            raise ValueError("One or both plan versions not found for candidate")

        reasons, diff = compute_version_diff(
            previous_plan=plan_a,
            current_readiness=float(plan_b.readiness_score),
            current_contributions=(plan_b.readiness_breakdown or {}).get("contributions", []),
            current_allocations=plan_b.topic_allocations or [],
            weekly_hours=float(plan_b.weekly_study_hours),
            trigger_reason=plan_b.trigger_reason,
        )
        return {
            "from_version": {"id": plan_a.id, "version": plan_a.version, "readiness_score": plan_a.readiness_score, "created_at": plan_a.created_at.isoformat() if plan_a.created_at else None},
            "to_version": {"id": plan_b.id, "version": plan_b.version, "readiness_score": plan_b.readiness_score, "created_at": plan_b.created_at.isoformat() if plan_b.created_at else None},
            "diff": diff,
            "change_reasons": reasons,
        }
