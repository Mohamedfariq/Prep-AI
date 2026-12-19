"""
Module 18: Offline Ablation Experiment Runner.
Compares recommendation configurations across relevance, diversity, topic coverage,
and time-budget utilization without mutating database state (`persist=False`).
"""

from typing import Any
from sqlalchemy.ext.asyncio import AsyncSession

from app.recommendation.service import generate_recommendations_bundle
from app.services.personalization.config_loader import get_ablation_modes


async def run_ablation_comparison(
    db: AsyncSession,
    user_id: str,
    company_id: str | None = None,
    daily_minutes: int | None = None,
    limit: int = 10,
    modes: list[str] | None = None,
) -> dict[str, Any]:
    """Runs offline ablation experiments across configured modes and summarizes metric deltas."""
    selected_modes = modes or get_ablation_modes()
    results: list[dict[str, Any]] = []

    for mode in selected_modes:
        bundle = await generate_recommendations_bundle(
            db=db,
            user_id=user_id,
            company_id=company_id,
            daily_minutes=daily_minutes,
            limit=limit,
            ablation_mode=mode,
            persist=False,
        )
        qs = bundle["questions"]
        summ = bundle["summary"]
        n = len(qs) or 1
        avg_score = round(sum(float(q["score"]) for q in qs) / n, 4) if qs else 0.0
        avg_rel = round(
            sum(float(q["score_breakdown"]["company_relevance"]) for q in qs) / n, 4
        ) if qs else 0.0
        avg_gap = round(
            sum(float(q["score_breakdown"]["skill_gap"]) for q in qs) / n, 4
        ) if qs else 0.0
        avg_diff_fit = round(
            sum(float(q["score_breakdown"]["difficulty_suitability"]) for q in qs) / n, 4
        ) if qs else 0.0

        results.append({
            "mode": mode,
            "description": bundle["ablation"]["description"],
            "mmr_enabled": bundle["ablation"]["mmr_enabled"],
            "weights": bundle["ablation"]["weights"],
            "count": len(qs),
            "avg_score": avg_score,
            "avg_company_relevance": avg_rel,
            "avg_skill_gap_alignment": avg_gap,
            "avg_difficulty_fit": avg_diff_fit,
            "diversity_score": summ["diversity_score"],
            "unique_topics_count": summ["unique_topics_count"],
            "company_topic_coverage_percent": summ["company_topic_coverage_percent"],
            "total_estimated_minutes": summ["total_estimated_minutes"],
            "daily_budget_minutes": summ["daily_budget_minutes"],
            "time_utilization_percent": summ["budget_utilization_percent"],
        })

    return {
        "user_id": user_id,
        "company_id": company_id,
        "experiments": results,
    }
