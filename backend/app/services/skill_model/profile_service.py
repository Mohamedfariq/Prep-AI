"""
Unified Skill Intelligence Service.
Combines stored BKT `SkillProfile`, dynamic exponential Forgetting Decay,
Prerequisite-Graph DAG capping, and Elo calibration without mutating raw BKT values.
"""

from datetime import datetime, timezone
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import get_settings
from app.models.candidate import CandidateProfile, SkillProfile
from app.models.skill_intelligence import CandidateRating, TopicPrerequisite
from app.services.skill_model.elo import DEFAULT_CANDIDATE_RATING, recommend_target_difficulty
from app.services.skill_model.forgetting import compute_decayed_mastery, resolve_decay_constant
from app.services.skill_model.prerequisite_graph import (
    DEFAULT_PREREQUISITE_EDGES,
    apply_prerequisite_capping,
    ensure_default_prerequisites,
)
from app.services.taxonomy_service import sync_user_taxonomy_skills


class SkillIntelligenceService:
    """Computes complete real-time candidate skill and rating profiles from PostgreSQL."""

    @classmethod
    async def get_enhanced_skill_profile(
        cls,
        db: AsyncSession,
        user_id: str,
        now: datetime | None = None,
        prereq_strategy: str = "soft_min_margin",
    ) -> dict[str, Any]:
        await sync_user_taxonomy_skills(db, user_id)
        db_edges = await ensure_default_prerequisites(db)

        edge_tuples = [
            (e.prerequisite_topic_id, e.dependent_topic_id, float(e.weight or 1.0))
            for e in db_edges
        ] or list(DEFAULT_PREREQUISITE_EDGES)

        skills = (
            await db.execute(
                select(SkillProfile)
                .where(SkillProfile.user_id == user_id)
                .order_by(SkillProfile.category, SkillProfile.topic_name)
            )
        ).scalars().all()

        ratings = (
            await db.execute(select(CandidateRating).where(CandidateRating.user_id == user_id))
        ).scalars().all()
        overall_rating = DEFAULT_CANDIDATE_RATING
        topic_ratings: dict[str, float] = {}
        for r in ratings:
            if r.topic_id is None:
                overall_rating = float(r.rating)
            else:
                topic_ratings[r.topic_id] = float(r.rating)

        ref_now = now or datetime.now(timezone.utc)
        use_prof_t = get_settings().resolved_recommender_policy != "baseline"
        decayed_map: dict[str, float] = {}
        decay_meta: dict[str, tuple[float, float]] = {}

        for sp in skills:
            decay_s = resolve_decay_constant(
                topic_id=sp.topic_id,
                category=sp.category,
                explicit_decay=getattr(sp, "decay_constant", None),
            )
            base_bkt = float(sp.mastery_probability if sp.mastery_probability is not None else (getattr(sp, "bkt_mastery", None) or 0.25))
            raw_bkt_col = getattr(sp, "bkt_mastery", None)
            prof_col = getattr(sp, "proficiency", None)
            # Only use blended `proficiency` when hybrid is enabled AND `mastery_probability` has not been modified independently of `bkt_mastery`
            bkt_in_sync = raw_bkt_col is not None and abs(float(raw_bkt_col) - base_bkt) < 1e-4
            base_val = float(prof_col) if (use_prof_t and prof_col is not None and bkt_in_sync) else base_bkt
            eff_m, elapsed_days = compute_decayed_mastery(
                raw_mastery=base_val,
                updated_at=sp.updated_at,
                decay_constant=decay_s,
                now=ref_now,
            )
            decayed_map[sp.topic_id] = eff_m
            decay_meta[sp.topic_id] = (decay_s, elapsed_days)

        adjusted_map, cap_details = apply_prerequisite_capping(
            effective_masteries=decayed_map,
            edges=edge_tuples,
            strategy=prereq_strategy,
        )

        prof = (
            await db.execute(select(CandidateProfile).where(CandidateProfile.user_id == user_id))
        ).scalars().first()

        items: list[dict[str, Any]] = []
        for sp in skills:
            raw_m = round(float(sp.mastery_probability if sp.mastery_probability is not None else (getattr(sp, "bkt_mastery", None) or 0.25)), 4)
            prof_m = round(float(sp.proficiency if getattr(sp, "proficiency", None) is not None else raw_m), 4)
            eff_m = decayed_map[sp.topic_id]
            adj_m = adjusted_map.get(sp.topic_id, eff_m)
            decay_s, elapsed_days = decay_meta[sp.topic_id]
            cap_info = cap_details.get(sp.topic_id, {})
            attempts = int(sp.attempts or 0)
            is_weak = adj_m < 0.50 and attempts >= 3
            is_strong = adj_m >= 0.75 and attempts >= 2

            items.append({
                "topic_id": sp.topic_id,
                "topic": sp.topic_name,
                "category": sp.category,
                "self_rating": sp.self_rating,
                "diagnostic_score": sp.diagnostic_score,
                # Backward compatible field preserved + distinct raw BKT / blended prof_t / decayed / adjusted breakdown
                "mastery_probability": adj_m,
                "raw_mastery_probability": raw_m,
                "bkt_mastery": raw_m,
                "proficiency": prof_m,
                "alpha_u": round(min(1.0, attempts / 20.0), 4),
                "effective_mastery": eff_m,
                "prerequisite_adjusted_mastery": adj_m,
                "decay_constant": decay_s,
                "elapsed_days_since_update": elapsed_days,
                "attempts": attempts,
                "elo_rating": topic_ratings.get(sp.topic_id, overall_rating),
                "prerequisite_capped": bool(cap_info.get("capped", False)),
                "limiting_prerequisite": cap_info.get("limiting_prerequisite"),
                "prerequisites": cap_info.get("prerequisites", []),
                "status": "weak" if is_weak else ("strong" if is_strong else ("needs_practice" if adj_m < 0.55 else "developing")),
                "updated_at": sp.updated_at.isoformat() if sp.updated_at else None,
            })

        avg_raw = round(sum(i["raw_mastery_probability"] for i in items) / len(items), 4) if items else 0.0
        avg_eff = round(sum(i["prerequisite_adjusted_mastery"] for i in items) / len(items), 4) if items else 0.0

        return {
            "profile": {
                "overall_mastery": prof.overall_mastery if prof else avg_raw,
                "raw_average_mastery": avg_raw,
                "effective_average_mastery": avg_eff,
                "accuracy": prof.accuracy if prof else 0.0,
                "target_company": prof.target_company if prof else None,
                "elo_rating": round(overall_rating, 1),
                "recommended_difficulty": recommend_target_difficulty(overall_rating),
            },
            "skills": items,
        }
