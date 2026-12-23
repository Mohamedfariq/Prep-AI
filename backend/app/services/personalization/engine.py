"""
Module 18: Unified Personalization Engine (`personalize(user, company)`).
Coordinates Module 9 recommendations, normalized preparation plan topic weights,
and Module 4 company OA mock blueprint using deterministic rules + YAML configuration.
"""

from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate import CandidateProfile
from app.models.company import Company
from app.models.user import User
from app.recommendation.service import (
    generate_recommendations_bundle,
    normalize_company_topic_weights,
)
from app.services.collection.company_mapper import CompanyMapper
from app.services.hybrid.evidence import has_user_skill_evidence
from app.services.oa_engine.selector import OASelector
from app.services.personalization.config_loader import (
    load_personalization_config,
    resolve_ablation_settings,
)
from app.services.skill_model.profile_service import SkillIntelligenceService


def _build_default_topic_weights(skill_rows: list[dict[str, Any]]) -> dict[str, float]:
    """Fallback normalized company weights across core placement topics if Company.topic_profile is empty."""
    core_weights = {
        "Arrays": 0.14,
        "Strings": 0.10,
        "Hashing": 0.09,
        "Trees": 0.11,
        "Graphs": 0.10,
        "Dynamic Programming": 0.12,
        "Binary Search": 0.08,
        "Two Pointers": 0.06,
        "DBMS": 0.07,
        "Operating Systems": 0.07,
        "OOP": 0.06,
    }
    if not skill_rows:
        return core_weights
    return core_weights


def compute_plan_weights(
    skill_snapshot: dict[str, Any],
    company_topic_weights: dict[str, float],
) -> dict[str, Any]:
    """
    Computes normalized preparation topic priority weights:
        Priority(c, t) = W(c, t) * (1 - mastery_t)
    and returns both raw company weights and normalized gap-weighted priorities.
    """
    effective_by_key: dict[str, dict[str, Any]] = {}
    for sk in skill_snapshot.get("skills", []):
        effective_by_key[str(sk["topic"]).lower()] = sk
        effective_by_key[str(sk["topic_id"]).lower()] = sk

    weights_src = company_topic_weights or _build_default_topic_weights(skill_snapshot.get("skills", []))
    raw_priorities: dict[str, float] = {}
    topic_details: list[dict[str, Any]] = []

    for topic_name, w_ct in weights_src.items():
        match = effective_by_key.get(topic_name.lower())
        if not match:
            # Partial fuzzy match against canonical taxonomy names
            for k, v in effective_by_key.items():
                if topic_name.lower() in k or k in topic_name.lower():
                    match = v
                    break
        mastery_t = float(match["prerequisite_adjusted_mastery"]) if match else 0.35
        priority_raw = float(w_ct) * max(0.05, 1.0 - mastery_t)
        raw_priorities[topic_name] = priority_raw
        topic_details.append({
            "topic": topic_name,
            "topic_id": match["topic_id"] if match else topic_name.lower().replace(" ", "-"),
            "company_weight": round(float(w_ct), 4),
            "effective_mastery": round(mastery_t, 4),
            "raw_priority": round(priority_raw, 4),
        })

    total_p = sum(raw_priorities.values()) or 1.0
    normalized_map = {k: round(v / total_p, 4) for k, v in raw_priorities.items()}
    for item in topic_details:
        item["normalized_weight"] = normalized_map.get(item["topic"], 0.0)
    topic_details.sort(key=lambda d: d["normalized_weight"], reverse=True)

    return {
        "normalized_weights": normalized_map,
        "company_topic_weights": weights_src,
        "details": topic_details,
    }


async def personalize(
    db: AsyncSession,
    user: User | str,
    company: str | None = None,
    daily_minutes: int | None = None,
    ablation_mode: str | None = None,
    limit: int | None = None,
    persist: bool = True,
    require_evidence: bool = False,
) -> dict[str, Any]:
    """
    Unified Personalization Service: `personalize(user, company)`
    Returns coordinated `questions`, `plan_weights`, `mock_blueprint`, `reasons`,
    and telemetry `summary` driven strictly by PostgreSQL + personalization.yaml.
    """
    user_id = user.id if isinstance(user, User) else str(user)
    cfg = load_personalization_config()
    ablation_info = resolve_ablation_settings(ablation_mode)

    if require_evidence and not await has_user_skill_evidence(db, user_id):
        return {
            "requires_diagnostic": True,
            "questions": [],
            "topic_wise_suggestions": [],
            "plan_weights": {},
            "plan_weight_details": [],
            "mock_blueprint": await OASelector.get_company_blueprint(db, None),
            "reasons": [
                "Complete the Diagnostic Assessment (or an OA/Interview) first so recommendations and weights adapt to your verified skills."
            ],
            "summary": {
                "count": 0,
                "requires_diagnostic": True,
                "target_company": company or "General",
                "total_estimated_minutes": 0,
                "daily_budget_minutes": daily_minutes or 300,
                "budget_utilization_percent": 0.0,
                "is_cold_start": True,
                "weak_topics": [],
                "forgotten_topics": [],
                "company_topic_weights": {},
            },
            "ablation": ablation_info,
            "config_version": "personalization.yaml",
            "planner_defaults": cfg.get("planner") or {},
        }

    prof = (await db.execute(select(CandidateProfile).where(CandidateProfile.user_id == user_id))).scalars().first()
    is_multi_company = str(company or "").strip().lower() in ("all", "__all__", "*")
    company_raw = None if is_multi_company else (company or (prof.target_company if prof else None))
    company_name = None
    company_slug = None
    if company_raw:
        company_name, company_slug = CompanyMapper.map_company_name(company_raw)

    # 1. Company Intelligence lookup
    company_weights: dict[str, float] = {}
    if company_slug:
        comp_row = (
            await db.execute(
                select(Company).where(
                    (Company.company_id == company_slug)
                    | (Company.name.ilike(company_name or company_slug))
                )
            )
        ).scalars().first()
        if comp_row and comp_row.topic_profile:
            company_weights = normalize_company_topic_weights(comp_row.topic_profile)

    # 2. Skill Profile + Plan Weights
    skill_snapshot = await SkillIntelligenceService.get_enhanced_skill_profile(db, user_id)
    plan_weights_bundle = compute_plan_weights(skill_snapshot, company_weights)

    # 3. Module 9 Questions Bundle
    rec_bundle = await generate_recommendations_bundle(
        db=db,
        user_id=user_id,
        company_id="all" if is_multi_company else (company_slug or company_raw),
        daily_minutes=daily_minutes,
        limit=limit,
        ablation_mode=ablation_mode,
        persist=persist,
        require_evidence=require_evidence,
    )

    # 4. Module 4 Mock OA Blueprint adapted with candidate target difficulty
    mock_blueprint = await OASelector.get_company_blueprint(db, company_slug)
    mock_blueprint["recommended_difficulty"] = skill_snapshot["profile"]["recommended_difficulty"]
    mock_blueprint["candidate_elo_rating"] = skill_snapshot["profile"]["elo_rating"]

    # 5. Deterministic High-Level Reasons
    summary = rec_bundle["summary"]
    top_topics = [d["topic"] for d in plan_weights_bundle["details"][:3]]
    reasons: list[str] = [
        f"Active strategy '{ablation_info['mode']}' optimized {summary['count']} questions fitting {summary['total_estimated_minutes']}/{summary['daily_budget_minutes']} min daily budget ({summary['budget_utilization_percent']}% utilization)."
    ]
    if company_name:
        cov_pct = summary.get("company_topic_coverage_percent", 0.0)
        reasons.append(f"Targeted to {company_name} with {cov_pct}% company topic coverage.")
    if top_topics:
        reasons.append(f"Highest study priority topics based on gap x company weight: {', '.join(top_topics)}.")
    if summary.get("forgotten_topics"):
        forgotten_names = ", ".join(t["topic"] for t in summary["forgotten_topics"][:2])
        reasons.append(f"Includes decay recovery for fading topics: {forgotten_names}.")
    if summary.get("is_cold_start"):
        reasons.append("Cold-start mode active: emphasizing foundational problems and Easy confidence builders.")

    return {
        "questions": rec_bundle["questions"],
        "topic_wise_suggestions": rec_bundle.get("topic_wise_suggestions", []),
        "plan_weights": plan_weights_bundle["normalized_weights"],
        "plan_weight_details": plan_weights_bundle["details"],
        "mock_blueprint": mock_blueprint,
        "reasons": reasons,
        "summary": summary,
        "ablation": ablation_info,
        "config_version": "personalization.yaml",
        "planner_defaults": cfg.get("planner") or {},
    }
