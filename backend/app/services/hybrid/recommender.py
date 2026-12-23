"""
LearningGainRecommender + Topic Proficiency Blend (`prof_t`) (Phase 6).

Implements:
- `prof_t = (1 - alpha_u) * BKT_mastery + alpha_u * mean(calibrated p_solve over company ref set)`
  where `alpha_u = min(1, attempts_in_topic / 20)` stored in `skill_profiles.proficiency`
  while preserving raw `skill_profiles.bkt_mastery` and `mastery_probability`.
- `LearningGainRecommender` behind `RECOMMENDER_POLICY` (`baseline`, `cold_start`, `hybrid`):
  * Candidate pool: ~200 unsolved company-relevant difficulty +-1 + top-50 weakness embedding + top-2 error-cluster items
  * Scoring: W_company(topic) * max(gain, 0) * exp(-(p_solve - 0.65)^2 / (2 * 0.2^2)) / expected_minutes
  * MMR (lambda = 0.70)
  * Greedy time-budget fill
  * ~10% exploration slots via Thompson sampling over topic Beta posteriors logging `is_exploration` & `propensity`
  * SHAP template reasons (zero LLM)
  * Graceful fallback chain: `hybrid` -> `cold_start` -> `baseline`
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import logging
import math
from pathlib import Path
import pickle
import random
from typing import Any, Sequence

import numpy as np
from sqlalchemy import delete, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import get_settings
from app.models.candidate import CandidateProfile, SkillProfile
from app.models.company import Company
from app.models.hybrid import AttemptEvent, ErrorCluster, ModelRegistryEntry, UserErrorStat
from app.models.interview import InterviewMessage, TechnicalInterview
from app.models.oa import OAAttempt, OAQuestionResult
from app.models.question import Question
from app.models.skill_intelligence import CandidateAttempt, CandidateRating, Recommendation
from app.services.collection.company_mapper import CompanyMapper
from app.services.hybrid.evidence import canonical_topic_id, has_user_skill_evidence
from app.services.personalization.config_loader import load_personalization_config
from app.services.skill_model.elo import DEFAULT_CANDIDATE_RATING, recommend_target_difficulty
from app.services.skill_model.profile_service import SkillIntelligenceService
from app.services.taxonomy_service import sync_user_taxonomy_skills

import app.services.hybrid  # noqa: F401 - ensures repo root on sys.path for `ml`
from ml.recommend.features import (
    FEATURE_COLUMNS,
    _ensure_utc,
    _normalize_topic,
    assign_error_cluster,
    build_features_from_records,
    compute_weakness_embedding,
)
from ml.recommend.train_gain import generate_shap_reasons

logger = logging.getLogger(__name__)


def _sigmoid(x: float) -> float:
    x = max(-20.0, min(20.0, float(x)))
    return 1.0 / (1.0 + math.exp(-x))


def compute_topic_proficiency(
    bkt_mastery: float,
    attempts_in_topic: int,
    ref_p_solves: Sequence[float] | None,
    alpha_threshold: float = 20.0,
) -> tuple[float, float]:
    """
    Computes:
      `alpha_u = min(1.0, attempts_in_topic / 20)`
      `prof_t = (1 - alpha_u) * bkt_mastery + alpha_u * mean(calibrated p_solve over fixed ref set)`
    Returns `(prof_t, alpha_u)` clamped cleanly to `[0.01, 0.99]`.
    """
    bkt = max(0.01, min(0.99, float(bkt_mastery)))
    alpha_u = min(1.0, max(0.0, float(attempts_in_topic) / max(1.0, float(alpha_threshold))))
    if not ref_p_solves or alpha_u <= 0.0:
        return round(bkt, 4), round(alpha_u, 4)
    mean_ps = sum(float(p) for p in ref_p_solves) / len(ref_p_solves)
    prof_t = (1.0 - alpha_u) * bkt + alpha_u * mean_ps
    return round(max(0.01, min(0.99, prof_t)), 4), round(alpha_u, 4)


def load_active_hybrid_models(
    p_solve_path: str | None = None,
    gain_path: str | None = None,
) -> tuple[Any | None, Any | None]:
    """Safely unpickles optional LightGBM artifacts; returns `(None, None)` on missing/corrupt files."""
    p_model = None
    g_model = None
    if p_solve_path and Path(p_solve_path).exists():
        try:
            with open(p_solve_path, "rb") as f:
                p_model = pickle.load(f)
        except Exception as exc:
            logger.warning(f"Failed loading p_solve artifact '{p_solve_path}': {exc}")
    if gain_path and Path(gain_path).exists():
        try:
            with open(gain_path, "rb") as f:
                g_model = pickle.load(f)
        except Exception as exc:
            logger.warning(f"Failed loading gain artifact '{gain_path}': {exc}")
    return p_model, g_model


async def resolve_registered_models(db: AsyncSession) -> tuple[Any | None, Any | None, str | None]:
    """Loads active `p_solve` and `gain` models from `model_registry`, if present on disk."""
    rows = (
        await db.execute(
            select(ModelRegistryEntry)
            .where(ModelRegistryEntry.is_active.is_(True))
            .order_by(desc(ModelRegistryEntry.created_at))
        )
    ).scalars().all()
    p_entry = next((r for r in rows if r.model_name == "p_solve"), None)
    g_entry = next((r for r in rows if r.model_name == "gain"), None)
    p_model, g_model = load_active_hybrid_models(
        p_entry.artifact_path if p_entry else None,
        g_entry.artifact_path if g_entry else None,
    )
    version = p_entry.version if p_model is not None else None
    if g_entry and g_model is not None and version:
        version = f"{version}+{g_entry.version}"
    return p_model, g_model, version


async def refresh_user_proficiencies(
    db: AsyncSession,
    user_id: str,
    *,
    company_id: str | None = None,
    p_solve_model: Any | None = None,
    alpha_threshold: float = 20.0,
) -> dict[str, dict[str, Any]]:
    """
    Computes and persists `skill_profiles.proficiency` (`prof_t`) for each topic using a fixed
    reference set of company-relevant items while keeping `bkt_mastery` & `mastery_probability` intact.
    """
    await sync_user_taxonomy_skills(db, user_id)
    now = datetime.now(timezone.utc)
    if p_solve_model is None:
        p_solve_model, _, _ = await resolve_registered_models(db)

    skills = (
        await db.execute(select(SkillProfile).where(SkillProfile.user_id == user_id))
    ).scalars().all()
    ev_rows = (
        await db.execute(
            select(AttemptEvent)
            .where(AttemptEvent.user_id == user_id, AttemptEvent.ts < now)
            .order_by(AttemptEvent.ts.asc())
        )
    ).scalars().all()
    events_dicts = [
        {
            "item_id": r.item_id,
            "item_type": r.item_type,
            "ts": r.ts,
            "verdict": r.verdict,
            "score": r.score,
            "time_s": r.time_s,
            "expected_time_s": r.expected_time_s,
            "error_tags": r.error_tags or [],
            "source": r.source,
            "topic_id": r.topic_id,
            "difficulty": r.difficulty,
        }
        for r in ev_rows
    ]

    # Fixed reference set of company-relevant items per topic (deterministic order by question_id)
    q_rows = (
        await db.execute(select(Question).order_by(Question.frequency_percent.desc(), Question.question_id.asc()).limit(200))
    ).scalars().all()
    ref_by_topic: dict[str, list[dict[str, Any]]] = defaultdict(list)
    emb_map: dict[str, Sequence[float]] = {}
    for q in q_rows:
        if q.embedding is not None:
            emb_map[q.id] = q.embedding
            emb_map[q.question_id] = q.embedding
        for t in (q.topics or []):
            nt = _normalize_topic(t)
            if len(ref_by_topic[nt]) < 8:
                ref_by_topic[nt].append({
                    "item_id": q.id,
                    "topic": t,
                    "difficulty": q.difficulty,
                    "frequency_percent": q.frequency_percent,
                    "confidence": q.confidence,
                    "embedding": q.embedding,
                })

    centroids = [
        c.centroid
        for c in (await db.execute(select(ErrorCluster).order_by(ErrorCluster.cluster_index.asc()))).scalars().all()
        if c.centroid
    ]

    out: dict[str, dict[str, Any]] = {}
    for sp in skills:
        bkt = float(sp.bkt_mastery if sp.bkt_mastery is not None else (sp.mastery_probability or 0.35))
        sp.bkt_mastery = round(bkt, 4)
        nt_id = _normalize_topic(sp.topic_id)
        nt_name = _normalize_topic(sp.topic_name)
        topic_att_ev = sum(
            1 for e in events_dicts if _normalize_topic(e.get("topic_id")) in (nt_id, nt_name)
        )
        n_att = max(int(sp.attempts or 0), topic_att_ev)
        ref_items = ref_by_topic.get(nt_name) or ref_by_topic.get(nt_id) or [
            {"item_id": f"ref-{nt_name}-easy", "topic": sp.topic_name, "difficulty": "Easy", "frequency_percent": 75.0, "confidence": 0.8},
            {"item_id": f"ref-{nt_name}-med", "topic": sp.topic_name, "difficulty": "Medium", "frequency_percent": 75.0, "confidence": 0.8},
            {"item_id": f"ref-{nt_name}-hard", "topic": sp.topic_name, "difficulty": "Hard", "frequency_percent": 75.0, "confidence": 0.8},
        ]
        ref_p_solves: list[float] | None = None
        if p_solve_model is not None and n_att > 0:
            feat_cols = getattr(p_solve_model, "feature_names", FEATURE_COLUMNS)
            X_ref = np.asarray(
                [
                    [
                        float(
                            build_features_from_records(
                                events=events_dicts,
                                item=it,
                                as_of=now,
                                item_embeddings=emb_map,
                                error_cluster_centroids=centroids,
                                topic_bkt_prior=bkt if topic_att_ev == 0 else None,
                            ).get(c, 0.0)
                        )
                        for c in feat_cols
                    ]
                    for it in ref_items
                ],
                dtype=np.float32,
            )
            ref_p_solves = [float(v) for v in p_solve_model.predict_p_solve(X_ref)]

        prof_t, alpha_u = compute_topic_proficiency(bkt, n_att, ref_p_solves, alpha_threshold=alpha_threshold)
        sp.proficiency = prof_t
        out[sp.topic_id] = {"bkt_mastery": bkt, "proficiency": prof_t, "alpha_u": alpha_u, "attempts": n_att}

    await db.flush()
    return out


class LearningGainRecommender:
    """
    Hybrid + Cold-Start ZPD Learning Gain Recommender (Phase 6).
    Preserves baseline format (`questions`, `ablation`, `summary`) while adding
    `p_solve`, `gain_pred`, `propensity`, `is_exploration`, `model_version`, and `policy`.
    """

    @classmethod
    async def recommend(
        cls,
        db: AsyncSession,
        user_id: str,
        *,
        policy_mode: str,
        company_id: str | None = None,
        topic: str | None = None,
        difficulty: str | None = None,
        daily_minutes: int | None = None,
        limit: int | None = None,
        persist: bool = True,
        seed: int | None = None,
        require_evidence: bool = True,
    ) -> dict[str, Any]:
        from app.recommendation.service import (
            greedy_knapsack_select,
            mmr_rerank,
            normalize_company_topic_weights,
        )

        cfg = load_personalization_config()
        hcfg = cfg.get("hybrid") or {}
        rec_cfg = cfg.get("recommendation") or {}
        limits_cfg = rec_cfg.get("limits") or {}
        mmr_lambda = float(hcfg.get("mmr_lambda", 0.70))
        p_target = float(hcfg.get("p_solve_target", 0.65))
        p_sigma = float(hcfg.get("p_solve_sigma", 0.20))
        sigmoid_a = float(hcfg.get("cold_start_sigmoid_a", 4.0))
        alpha_thresh = float(hcfg.get("alpha_attempt_threshold", 20.0))
        explore_frac = float(hcfg.get("exploration_fraction", 0.10))

        now = datetime.now(timezone.utc)
        rng = random.Random(seed if seed is not None else int(now.timestamp() * 1000))

        prof = (await db.execute(select(CandidateProfile).where(CandidateProfile.user_id == user_id))).scalars().first()
        is_multi_company = str(company_id or "").strip().lower() in ("all", "__all__", "*")
        resolved_company_raw = None if is_multi_company else (company_id or (prof.target_company if prof else None))
        target_company_name = None
        target_company_slug = None
        if resolved_company_raw:
            target_company_name, target_company_slug = CompanyMapper.map_company_name(resolved_company_raw)

        effective_daily_budget = int(
            daily_minutes if daily_minutes is not None else (getattr(prof, "daily_study_minutes", None) or 300)
        )
        max_items = min(
            int(limits_cfg.get("max_recommendation_count", 30)),
            max(10, int(limit or limits_cfg.get("default_recommendation_count", 12))),
        )

        if require_evidence and not await has_user_skill_evidence(db, user_id):
            if persist:
                await db.execute(
                    delete(Recommendation).where(Recommendation.user_id == user_id, Recommendation.status == "new")
                )
                await db.commit()
            return {
                "requires_diagnostic": True,
                "questions": [],
                "topic_wise_suggestions": [],
                "ablation": {"mode": policy_mode, "policy": policy_mode, "mmr_enabled": True},
                "summary": {
                    "count": 0,
                    "requires_diagnostic": True,
                    "policy": policy_mode,
                    "target_company": target_company_name or target_company_slug or "General",
                    "total_estimated_minutes": 0,
                    "daily_budget_minutes": effective_daily_budget,
                    "budget_utilization_percent": 0.0,
                    "is_cold_start": True,
                    "weak_topics": [],
                    "forgotten_topics": [],
                    "company_topic_weights": {},
                },
            }

        # Load models if requested policy == hybrid
        p_solve_model = None
        gain_model = None
        model_version = None
        effective_policy = policy_mode
        fallback_note = None
        if policy_mode == "hybrid":
            p_solve_model, gain_model, model_version = await resolve_registered_models(db)
            if p_solve_model is None:
                logger.warning("RECOMMENDER_POLICY=hybrid requested but no active p_solve model found on disk; falling back cleanly to cold_start.")
                effective_policy = "cold_start"
                fallback_note = "hybrid->cold_start (no trained model artifact)"
            else:
                effective_policy = "ranker"

        # Compute & persist `prof_t` cleanly alongside existing skill intelligence
        await refresh_user_proficiencies(db, user_id, company_id=target_company_slug, p_solve_model=p_solve_model, alpha_threshold=alpha_thresh)
        skill_data = await SkillIntelligenceService.get_enhanced_skill_profile(db, user_id, now=now)
        skill_items = skill_data["skills"]
        elo_rating = float(skill_data.get("overall_elo_rating", DEFAULT_CANDIDATE_RATING))
        target_diff = recommend_target_difficulty(elo_rating)
        diff_rank = {"Easy": 1, "Medium": 2, "Hard": 3}
        target_rank = diff_rank.get(target_diff, 2)

        # Gather solved items
        solved_attempts = set(
            (await db.execute(select(CandidateAttempt.question_id).where(CandidateAttempt.user_id == user_id, CandidateAttempt.correct.is_(True)))).scalars().all()
        )
        solved_events = set(
            (await db.execute(select(AttemptEvent.item_id).where(AttemptEvent.user_id == user_id, AttemptEvent.score >= 0.7))).scalars().all()
        )
        solved_ids = solved_attempts | solved_events

        # Company topic weights
        topic_weights: dict[str, float] = {}
        if target_company_slug or target_company_name:
            comp_row = (
                await db.execute(
                    select(Company).where(
                        (Company.company_id == (target_company_slug or "")) | (Company.name.ilike(target_company_name or ""))
                    )
                )
            ).scalars().first()
            if comp_row:
                topic_weights = normalize_company_topic_weights(comp_row.topic_profile)

        # User past events & interview turns (`ts < now`)
        ev_rows = (
            await db.execute(select(AttemptEvent).where(AttemptEvent.user_id == user_id, AttemptEvent.ts < now).order_by(AttemptEvent.ts.asc()))
        ).scalars().all()
        events_dicts = [
            {
                "item_id": r.item_id,
                "item_type": r.item_type,
                "ts": r.ts,
                "verdict": r.verdict,
                "score": r.score,
                "time_s": r.time_s,
                "expected_time_s": r.expected_time_s,
                "error_tags": r.error_tags or [],
                "source": r.source,
                "topic_id": r.topic_id,
                "difficulty": r.difficulty,
            }
            for r in ev_rows
        ]
        iv_rows = (
            await db.execute(
                select(InterviewMessage)
                .join(TechnicalInterview, InterviewMessage.interview_id == TechnicalInterview.id)
                .where(TechnicalInterview.user_id == user_id, InterviewMessage.sender == "candidate", InterviewMessage.created_at < now)
            )
        ).scalars().all()
        iv_turns = [{"ts": r.created_at, "evaluation": r.evaluation or {}} for r in iv_rows]

        ec_rows = (await db.execute(select(ErrorCluster).order_by(ErrorCluster.cluster_index.asc()))).scalars().all()
        centroids = [c.centroid for c in ec_rows if c.centroid]

        # Top-2 user error clusters (either from UserErrorStat or events `< now`)
        user_err_rows = (
            await db.execute(
                select(UserErrorStat).where(UserErrorStat.user_id == user_id).order_by(desc(UserErrorStat.error_count)).limit(2)
            )
        ).scalars().all()
        top_cluster_ids = {int(r.cluster_index) for r in user_err_rows}
        if not top_cluster_ids and events_dicts:
            cc: dict[int, int] = defaultdict(int)
            for ev in events_dicts:
                if (ev.get("score") is not None and float(ev["score"]) < 0.7) or ev.get("error_tags"):
                    cc[assign_error_cluster(ev, centroids=centroids)] += 1
            top_cluster_ids = {k for k, _ in sorted(cc.items(), key=lambda x: -x[1])[:2]}

        cluster_sample_ids: set[str] = set()
        for ec in ec_rows:
            if int(ec.cluster_index) in top_cluster_ids and isinstance(ec.sample_question_ids, list):
                cluster_sample_ids.update(str(qid) for qid in ec.sample_question_ids)

        # Fetch diverse candidate Question pool from Postgres: top frequency + target difficulty tier
        top_freq_rows = (
            await db.execute(select(Question).order_by(desc(Question.frequency_percent)).limit(350))
        ).scalars().all()
        target_diff_rows = (
            await db.execute(
                select(Question)
                .where(Question.difficulty.ilike(target_diff))
                .order_by(desc(Question.frequency_percent))
                .limit(250)
            )
        ).scalars().all()
        raw_by_qid: dict[str, Question] = {}
        for q in (*target_diff_rows, *top_freq_rows):
            raw_by_qid.setdefault(q.id, q)
        raw_questions = list(raw_by_qid.values())

        emb_map: dict[str, Sequence[float]] = {}
        for q in raw_questions:
            if q.embedding is not None:
                emb_map[q.id] = q.embedding
                emb_map[q.question_id] = q.embedding

        weakness_vec = compute_weakness_embedding(events_dicts, emb_map, as_of=now)

        # Group 1: ~200 unsolved company-relevant difficulty +-1
        unsolved: list[Question] = []
        want_db_topic = bool(topic and "database" in topic.lower())
        for q in raw_questions:
            if q.question_id in solved_ids or q.id in solved_ids:
                continue
            q_topics_low = {str(t).strip().lower() for t in (q.topics or [])}
            if not want_db_topic and ("database" in q_topics_low or "shell" in q_topics_low):
                continue
            if topic and not any(topic.lower() in t.lower() for t in (q.topics or [])):
                continue
            if difficulty and q.difficulty.lower() != difficulty.lower():
                continue
            unsolved.append(q)

        group_main: list[Question] = []
        for q in unsolved:
            q_comps = {c.lower() for c in (q.companies or [])}
            comp_ok = True if not (target_company_slug or target_company_name) else (
                (target_company_slug or "").lower() in q_comps or (target_company_name or "").lower() in q_comps
            )
            diff_ok = abs(diff_rank.get(q.difficulty, 2) - target_rank) <= 1
            if comp_ok and diff_ok:
                group_main.append(q)
            if len(group_main) >= 200:
                break
        if len(group_main) < 40:
            for q in unsolved:
                if q not in group_main:
                    group_main.append(q)
                if len(group_main) >= 200:
                    break

        # Group 2: weakness-embedding top 50
        group_weak: list[Question] = []
        if weakness_vec is not None:
            scored_emb: list[tuple[float, Question]] = []
            for q in unsolved:
                if q.embedding is not None:
                    e = np.asarray(q.embedding, dtype=np.float64)
                    nrm = float(np.linalg.norm(e))
                    if nrm > 1e-12 and e.shape == weakness_vec.shape:
                        scored_emb.append((float(np.dot(weakness_vec, e / nrm)), q))
            scored_emb.sort(key=lambda x: -x[0])
            group_weak = [q for _, q in scored_emb[:50]]

        # Group 3: top-2 error-cluster items (matched by cluster sample ids or error tags/topic)
        group_err = [q for q in unsolved if q.id in cluster_sample_ids or q.question_id in cluster_sample_ids][:50]

        seen_qkeys: set[str] = set()
        pool: list[Question] = []
        for q in (*group_main, *group_weak, *group_err):
            k = q.question_key or q.question_id
            if k not in seen_qkeys:
                seen_qkeys.add(k)
                pool.append(q)

        if not pool:
            return {
                "questions": [],
                "topic_wise_suggestions": [],
                "ablation": {"mode": effective_policy, "policy": effective_policy, "fallback": fallback_note},
                "summary": {
                    "count": 0,
                    "policy": effective_policy,
                    "model_version": model_version,
                    "target_company": target_company_name or target_company_slug or "General",
                    "total_estimated_minutes": 0,
                    "daily_budget_minutes": effective_daily_budget,
                    "budget_utilization_percent": 0.0,
                },
            }

        # Topic lookup using canonical taxonomy alignment (`Array` -> `arrays`, `Hash Table` -> `hashing`, ...)
        skills_by_norm: dict[str, dict[str, Any]] = {}
        for sk in skill_items:
            skills_by_norm[canonical_topic_id(sk.get("topic_id"))] = sk
            skills_by_norm[canonical_topic_id(sk.get("topic"))] = sk
            skills_by_norm[_normalize_topic(sk.get("topic_id"))] = sk
            skills_by_norm[_normalize_topic(sk.get("topic"))] = sk

        topic_counts: dict[str, int] = defaultdict(int)
        for ev in events_dicts:
            topic_counts[canonical_topic_id(ev.get("topic_id"))] += 1

        feat_dicts: list[dict[str, float]] = []
        item_dicts: list[dict[str, Any]] = []
        for q in pool:
            prim_t = q.topics[0] if q.topics else "General"
            nt = canonical_topic_id(prim_t)
            sk = skills_by_norm.get(nt) or skills_by_norm.get(_normalize_topic(prim_t))
            bkt_m = float(sk["raw_mastery_probability"]) if sk else 0.35
            tw = 0.5
            for wk, wv in topic_weights.items():
                if canonical_topic_id(wk) == nt or _normalize_topic(wk) == _normalize_topic(prim_t):
                    tw = float(wv)
                    break
            it_meta = {
                "item_id": q.id,
                "question_id": q.question_id,
                "topic": prim_t,
                "topics": list(q.topics or []),
                "difficulty": q.difficulty,
                "expected_minutes": float(15 if (q.difficulty or "").lower() == "easy" else (45 if (q.difficulty or "").lower() == "hard" else 30)),
                "frequency_percent": q.frequency_percent,
                "confidence": q.confidence,
                "company_topic_weight": tw,
                "embedding": q.embedding,
            }
            fd = build_features_from_records(
                events=events_dicts,
                item=it_meta,
                as_of=now,
                item_embeddings=emb_map,
                interview_turns=iv_turns,
                error_cluster_centroids=centroids,
                topic_bkt_prior=bkt_m if topic_counts[nt] == 0 else None,
                context={"target_company_weight": tw, "daily_time_budget_min": float(effective_daily_budget)},
            )
            item_dicts.append({"q": q, "primary_topic": prim_t, "norm_topic": nt, "bkt": bkt_m, "w_company": tw, "exp_min": it_meta["expected_minutes"]})
            feat_dicts.append(fd)

        # Model predictions when available
        ml_p_solves = None
        ml_gains = None
        if effective_policy == "ranker" and p_solve_model is not None:
            p_cols = getattr(p_solve_model, "feature_names", FEATURE_COLUMNS)
            X_p = np.asarray([[float(fd.get(c, 0.0) or 0.0) for c in p_cols] for fd in feat_dicts], dtype=np.float32)
            ml_p_solves = p_solve_model.predict_p_solve(X_p)
            if gain_model is not None:
                g_cols = getattr(gain_model, "feature_names", FEATURE_COLUMNS)
                X_g = np.asarray([[float(fd.get(c, 0.0) or 0.0) for c in g_cols] for fd in feat_dicts], dtype=np.float32)
                ml_gains = gain_model.predict_gain(X_g)

        diff_norm_map = {"Easy": 0.30, "Medium": 0.55, "Hard": 0.80}
        candidates: list[dict[str, Any]] = []
        raw_scores: list[float] = []
        for idx, meta in enumerate(item_dicts):
            q = meta["q"]
            bkt = meta["bkt"]
            nt = meta["norm_topic"]
            n_t = topic_counts[nt] + (int(skills_by_norm[nt]["attempts"]) if nt in skills_by_norm else 0)
            alpha_u = min(1.0, float(n_t) / max(1.0, alpha_thresh))

            cold_p = _sigmoid(sigmoid_a * (bkt - diff_norm_map.get(q.difficulty, 0.55)))
            cold_g = max(0.01, 1.0 - bkt)

            if ml_p_solves is not None and alpha_u > 0.0:
                p_solve = (1.0 - alpha_u) * cold_p + alpha_u * float(ml_p_solves[idx])
                gain_pred = (
                    (1.0 - alpha_u) * cold_g + alpha_u * float(ml_gains[idx])
                    if ml_gains is not None
                    else max(0.01, 1.0 - p_solve * 0.5 - bkt * 0.5)
                )
            else:
                p_solve = cold_p
                gain_pred = cold_g

            zpd = max(0.15, math.exp(-((p_solve - p_target) ** 2) / (2.0 * p_sigma * p_sigma)))
            score = (meta["w_company"] * max(gain_pred, 0.0) * zpd) / max(5.0, float(meta["exp_min"]))
            raw_scores.append(score)

            comp_display = target_company_name or (q.companies[0].title() if q.companies else "General")
            candidates.append({
                "question_id": q.question_id,
                "question_key": q.question_key,
                "title": q.title,
                "topic": meta["primary_topic"],
                "topic_id": nt,
                "difficulty": q.difficulty,
                "company": comp_display,
                "company_relevance": round(meta["w_company"], 4),
                "score": round(score, 6),
                "score_breakdown": {
                    "company_relevance": round(meta["w_company"], 4),
                    "skill_gap": round(max(0.0, 1.0 - meta["bkt"]), 4),
                    "w_company": round(meta["w_company"], 4),
                    "p_solve": round(p_solve, 4),
                    "gain_pred": round(gain_pred, 4),
                    "zpd_factor": round(zpd, 4),
                    "expected_minutes": int(meta["exp_min"]),
                    "alpha_u": round(alpha_u, 3),
                },
                "p_solve": round(p_solve, 4),
                "gain_pred": round(gain_pred, 4),
                "estimated_minutes": int(meta["exp_min"]),
                "ablation_mode": effective_policy,
                "model_version": model_version,
                "policy": effective_policy,
                "_embedding": q.embedding,
                "_topics": q.topics or [],
                "_feat_idx": idx,
            })

        # Sort & compute softmax propensities over exploit scores
        max_sc = max(raw_scores) if raw_scores else 1.0
        exp_sc = [math.exp(min(10.0, (c["score"] / max(1e-6, max_sc)) * 3.0)) for c in candidates]
        sum_exp = sum(exp_sc) or 1.0
        for i, c in enumerate(candidates):
            c["_exploit_propensity"] = (1.0 - explore_frac) * (exp_sc[i] / sum_exp)

        candidates.sort(key=lambda x: (-float(x["score"]), str(x["question_id"])))
        reranked = mmr_rerank(candidates, limit=max(max_items * 2, 20), lambda_mult=mmr_lambda)
        exploit_selected, used_minutes = greedy_knapsack_select(
            reranked, daily_budget_minutes=effective_daily_budget, max_items=max_items
        )
        in_budget_ids = {c["question_id"] for c in exploit_selected}
        # Only pad past knapsack budget when caller did not request a small tight budget (< 180 min)
        if daily_minutes is None or int(daily_minutes) >= 180:
            min_desired = min(max_items, len(reranked))
            if len(exploit_selected) < min_desired:
                for cand in reranked:
                    if cand["question_id"] not in in_budget_ids:
                        exploit_selected.append(cand)
                        in_budget_ids.add(cand["question_id"])
                    if len(exploit_selected) >= min_desired:
                        break

        # ~10% exploration slots via Thompson sampling over topic Beta(1 + solves, 1 + fails)
        n_explore = max(1, int(round(len(exploit_selected) * explore_frac))) if len(exploit_selected) >= 3 and len(candidates) > len(exploit_selected) else 0
        chosen_ids = {c["question_id"] for c in exploit_selected}
        remaining = [c for c in candidates if c["question_id"] not in chosen_ids]

        # Build Beta posteriors per topic from events `< now`
        topic_beta: dict[str, tuple[float, float]] = {}
        for nt in {c["topic_id"] for c in remaining}:
            solves = sum(1 for e in events_dicts if _normalize_topic(e.get("topic_id")) == nt and float(e.get("score") or 0.0) >= 0.7)
            fails = sum(1 for e in events_dicts if _normalize_topic(e.get("topic_id")) == nt and float(e.get("score") or 0.0) < 0.7)
            topic_beta[nt] = (1.0 + solves, 1.0 + fails)

        final_selected = list(exploit_selected)
        for c in final_selected:
            c["is_exploration"] = False
            c["propensity"] = round(max(1e-4, float(c.get("_exploit_propensity", 1.0))), 6)

        if n_explore > 0 and remaining:
            # Replace the lowest-priority tail slot(s) with Thompson-sampled exploration item(s)
            replace_start = max(1, len(final_selected) - n_explore)
            for slot_offset in range(n_explore):
                if not remaining:
                    break
                target_idx = replace_start + slot_offset
                if target_idx >= len(final_selected):
                    break
                # Draw Beta posterior sample per remaining topic
                topic_draws = {nt: rng.betavariate(ab[0], ab[1]) for nt, ab in topic_beta.items()}
                # Prefer under-explored / uncertain-or-weak topics via lowest draw (or inverse knowledge Thompson)
                sampled_topic = min(topic_draws.keys(), key=lambda t: topic_draws[t]) if topic_draws else remaining[0]["topic_id"]
                t_pool = [c for c in remaining if c["topic_id"] == sampled_topic] or remaining
                if daily_minutes is not None and int(daily_minutes) < 180:
                    curr_used = sum(int(c.get("estimated_minutes") or 30) for c in final_selected)
                    slot_slack = effective_daily_budget - curr_used + int(final_selected[target_idx].get("estimated_minutes") or 30)
                    t_pool = [c for c in t_pool if int(c.get("estimated_minutes") or 30) <= slot_slack]
                    if not t_pool:
                        t_pool = [c for c in remaining if int(c.get("estimated_minutes") or 30) <= slot_slack]
                    if not t_pool:
                        continue
                exp_item = rng.choice(t_pool)
                remaining.remove(exp_item)
                # Monte-Carlo / uniform-within-topic exploration propensity bounded above 0.01
                n_topics_avail = max(1, len(topic_beta))
                exp_prop = explore_frac * (1.0 / n_topics_avail) * (1.0 / len(t_pool))
                exp_item["is_exploration"] = True
                exp_item["propensity"] = round(max(0.005, exp_prop), 6)
                final_selected[target_idx] = exp_item

        # Generate SHAP template reasons (zero LLM)
        selected_feats = [feat_dicts[c["_feat_idx"]] for c in final_selected]
        exp_flags = [bool(c["is_exploration"]) for c in final_selected]
        tree_obj = getattr(gain_model, "model", None) or getattr(p_solve_model, "base_model", None)
        t_names = getattr(gain_model, "feature_names", None) or getattr(p_solve_model, "feature_names", FEATURE_COLUMNS)
        reasons_batch = generate_shap_reasons(
            selected_feats,
            tree_model=tree_obj,
            feature_names=t_names,
            top_k=3,
            is_exploration_flags=exp_flags,
        )

        if persist and final_selected:
            await db.execute(delete(Recommendation).where(Recommendation.user_id == user_id, Recommendation.status == "new"))

        clean_questions: list[dict[str, Any]] = []
        persisted_models: list[Recommendation] = []
        for idx, item in enumerate(final_selected):
            r_list = reasons_batch[idx] if idx < len(reasons_batch) else ["Matches your preparation target"]
            clean_entry = {k: v for k, v in item.items() if not k.startswith("_")}
            clean_entry["reasons"] = r_list
            clean_entry["reason"] = r_list[0] if r_list else "Recommended practice"
            clean_entry["selected_in_budget"] = True
            clean_entry["status"] = "new"
            clean_entry["generated_at"] = now.isoformat()
            clean_entry["ts"] = now.isoformat()
            if persist:
                rec_row = Recommendation(
                    user_id=user_id,
                    question_id=clean_entry["question_id"],
                    question_key=clean_entry["question_key"],
                    title=clean_entry["title"],
                    topic=clean_entry["topic"],
                    topic_id=clean_entry["topic_id"],
                    difficulty=clean_entry["difficulty"],
                    company=clean_entry["company"],
                    company_relevance=clean_entry["company_relevance"],
                    score=clean_entry["score"],
                    score_breakdown=clean_entry["score_breakdown"],
                    estimated_minutes=clean_entry["estimated_minutes"],
                    ablation_mode=effective_policy,
                    selected_in_budget=True,
                    reason=clean_entry["reason"],
                    reasons=clean_entry["reasons"],
                    p_solve=clean_entry["p_solve"],
                    gain_pred=clean_entry["gain_pred"],
                    propensity=clean_entry["propensity"],
                    is_exploration=clean_entry["is_exploration"],
                    model_version=clean_entry["model_version"],
                    policy=effective_policy,
                    ts=now,
                    status="new",
                    generated_at=now,
                )
                db.add(rec_row)
                persisted_models.append(rec_row)
            else:
                clean_entry["id"] = clean_entry["question_id"]
                clean_entry["_id"] = clean_entry["question_id"]
            clean_questions.append(clean_entry)

        if persist and persisted_models:
            await db.flush()
            for idx, rec_row in enumerate(persisted_models):
                clean_questions[idx]["id"] = rec_row.id
                clean_questions[idx]["_id"] = rec_row.id
            await db.commit()

        used_minutes_final = sum(int(c.get("estimated_minutes") or 30) for c in clean_questions)
        unique_topics = sorted({str(q["topic"]) for q in clean_questions})
        cov_denom = max(1, min(len(topic_weights), max_items)) if topic_weights else max(1, max_items)
        covered_company_topics = (
            [t for t in unique_topics if t.lower() in {k.lower() for k in topic_weights}]
            if topic_weights
            else unique_topics
        )
        weak_topics_summary = [
            {
                "topic_id": sk["topic_id"],
                "topic": sk["topic"],
                "prerequisite_adjusted_mastery": sk["prerequisite_adjusted_mastery"],
                "raw_mastery_probability": sk["raw_mastery_probability"],
            }
            for sk in sorted(skill_items, key=lambda x: float(x["prerequisite_adjusted_mastery"]))[:6]
        ]
        from app.recommendation.topic_wise import build_topic_wise_suggestions

        topic_wise_suggestions = await build_topic_wise_suggestions(
            db=db,
            user_id=user_id,
            company_id=company_id,
            per_topic=3,
            skill_data=skill_data,
            solved_ids=solved_ids,
            company_topic_weights=topic_weights,
        )

        return {
            "questions": clean_questions,
            "topic_wise_suggestions": topic_wise_suggestions,
            "ablation": {"mode": effective_policy, "policy": effective_policy, "fallback": fallback_note, "mmr_enabled": True},
            "summary": {
                "count": len(clean_questions),
                "policy": effective_policy,
                "model_version": model_version,
                "fallback": fallback_note,
                "target_company": target_company_name or target_company_slug or "General",
                "total_estimated_minutes": used_minutes_final,
                "daily_budget_minutes": effective_daily_budget,
                "budget_utilization_percent": round((used_minutes_final / effective_daily_budget) * 100.0, 1) if effective_daily_budget > 0 else 0.0,
                "is_cold_start": effective_policy == "cold_start",
                "exploration_count": sum(1 for q in clean_questions if q.get("is_exploration")),
                "elo_rating": round(elo_rating, 1),
                "recommended_difficulty": target_diff,
                "diversity_score": round(max(0.0, min(1.0, len(unique_topics) / max(1, len(clean_questions)))), 4),
                "unique_topics_count": len(unique_topics),
                "company_topic_coverage_percent": round(min(100.0, (len(covered_company_topics) / cov_denom) * 100.0), 1),
                "weak_topics": weak_topics_summary,
                "forgotten_topics": [],
                "company_topic_weights": topic_weights,
            },
        }
