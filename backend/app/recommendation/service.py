"""
Module 9 + Module 18: PostgreSQL Personalized Recommendation Engine.
Deterministic, SQL-filtered candidate generation + configurable 6-factor scoring
+ pgvector/metadata MMR diversity + greedy knapsack daily time-budget optimization.
No LLM is used anywhere in recommendation scoring or explanation generation.
"""

from datetime import datetime, timezone
import logging
import math
from typing import Any
from sqlalchemy import cast, delete, select, String
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

from app.models.candidate import CandidateProfile
from app.models.company import Company
from app.models.oa import OAAttempt, OAQuestionResult
from app.models.question import Question
from app.models.skill_intelligence import CandidateAttempt, Recommendation
from app.services.collection.company_mapper import CompanyMapper
from app.services.hybrid.evidence import canonical_topic_id, has_user_skill_evidence
from app.services.interview_engine.service import InterviewEngine
from app.services.oa_engine.coding_bank import CodingBank
from app.services.personalization.config_loader import (
    load_personalization_config,
    resolve_ablation_settings,
)
from app.services.skill_model.analytics import SkillAnalyticsService
from app.services.skill_model.elo import DEFAULT_CANDIDATE_RATING, recommend_target_difficulty
from app.services.skill_model.profile_service import SkillIntelligenceService


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def primary_topic(topics: Any) -> str:
    if isinstance(topics, str):
        parsed = [t.strip() for t in topics.split(",") if t.strip()]
    elif isinstance(topics, list):
        parsed = [str(t).strip() for t in topics if str(t).strip()]
    else:
        parsed = []
    return parsed[0] if parsed else "Arrays"


def normalize_company_topic_weights(topic_profile: Any) -> dict[str, float]:
    """Extracts normalized [0..1] company topic weights from `Company.topic_profile` JSON."""
    raw: dict[str, float] = {}
    if isinstance(topic_profile, dict):
        for k, v in topic_profile.items():
            key = str(k).strip()
            if not key:
                continue
            val = safe_float(v.get("percentage") if isinstance(v, dict) else v, 0.0)
            if val > 1.0:
                val = val / 100.0
            if val > 0.0:
                raw[key] = val
    total = sum(raw.values())
    if total <= 0.0:
        return {}
    return {k: round(v / total, 4) for k, v in raw.items()}


def compute_company_relevance(
    q_topics: list[str],
    q_companies: list[str],
    target_company: str | None,
    topic_weights: dict[str, float],
) -> float:
    """Computes normalized C in [0, 1] combining direct company match and company topic weight."""
    lowered_weights = {k.lower(): v for k, v in topic_weights.items()}
    max_topic_w = 0.0
    if topic_weights:
        peak_w = max(topic_weights.values()) or 1.0
        matched = [lowered_weights.get(t.lower(), 0.0) for t in q_topics]
        if matched:
            max_topic_w = min(1.0, max(matched) / peak_w)

    if target_company:
        t_low = target_company.strip().lower()
        comp_list = [str(c).strip().lower() for c in (q_companies or [])]
        direct_match = 1.0 if any(t_low in c or c in t_low for c in comp_list) else 0.15
        if topic_weights:
            return round(min(1.0, 0.65 * direct_match + 0.35 * max_topic_w), 4)
        return round(direct_match, 4)

    if topic_weights:
        return round(max(0.20, max_topic_w), 4)
    return 0.50


def difficulty_to_elo(difficulty: str) -> float:
    d = (difficulty or "Medium").strip().lower()
    if d == "easy":
        return 1000.0
    if d == "hard":
        return 1500.0
    return 1200.0


def compute_difficulty_fit(
    question_diff: str,
    candidate_elo: float,
    is_cold_start: bool,
    cold_start_diff: str,
    elo_spread: float,
) -> float:
    q_diff_norm = (question_diff or "Medium").strip().capitalize()
    if is_cold_start:
        if q_diff_norm == cold_start_diff.capitalize():
            return 1.0
        return 0.55 if q_diff_norm == "Medium" else 0.25
    q_elo = difficulty_to_elo(q_diff_norm)
    spread = max(120.0, float(elo_spread))
    return round(math.exp(-0.5 * ((q_elo - candidate_elo) / spread) ** 2), 4)


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(float(a) * float(b) for a, b in zip(vec_a, vec_b))
    na = math.sqrt(sum(float(a) * float(a) for a in vec_a))
    nb = math.sqrt(sum(float(b) * float(b) for b in vec_b))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


def _jaccard(set_a: set[str], set_b: set[str]) -> float:
    if not set_a and not set_b:
        return 0.0
    union = set_a | set_b
    return len(set_a & set_b) / len(union) if union else 0.0


def question_similarity(item_a: dict[str, Any], item_b: dict[str, Any]) -> float:
    """
    Pairwise similarity in [0, 1] using stored pgvector embeddings when both items
    possess 384-dim vectors, cleanly falling back to metadata Jaccard similarity otherwise.
    """
    emb_a = item_a.get("_embedding")
    emb_b = item_b.get("_embedding")
    if isinstance(emb_a, list) and isinstance(emb_b, list) and len(emb_a) == len(emb_b) and len(emb_a) > 0:
        return _cosine_similarity(emb_a, emb_b)

    topics_a = {str(t).strip().lower() for t in item_a.get("_topics_all", []) if str(t).strip()}
    topics_b = {str(t).strip().lower() for t in item_b.get("_topics_all", []) if str(t).strip()}
    comp_a = {str(c).strip().lower() for c in item_a.get("_companies_all", []) if str(c).strip()}
    comp_b = {str(c).strip().lower() for c in item_b.get("_companies_all", []) if str(c).strip()}
    same_diff = 1.0 if item_a.get("difficulty") == item_b.get("difficulty") else 0.0
    return round(0.65 * _jaccard(topics_a, topics_b) + 0.20 * same_diff + 0.15 * _jaccard(comp_a, comp_b), 4)


def mmr_rerank(
    scored_items: list[dict[str, Any]],
    limit: int,
    lambda_mult: float = 0.70,
) -> list[dict[str, Any]]:
    """Maximal Marginal Relevance reranking balancing relevance and diversity."""
    if not scored_items:
        return []
    remaining = list(scored_items)
    remaining.sort(key=lambda x: (-float(x["score"]), str(x["question_id"])))
    selected: list[dict[str, Any]] = []
    lam = max(0.0, min(1.0, float(lambda_mult)))

    while remaining and len(selected) < limit:
        if not selected:
            best = remaining.pop(0)
            selected.append(best)
            continue

        best_idx = 0
        best_mmr = -1e9
        for idx, cand in enumerate(remaining):
            rel = float(cand["score"])
            max_sim = max(question_similarity(cand, prev) for prev in selected)
            mmr_val = lam * rel - (1.0 - lam) * max_sim
            if mmr_val > best_mmr:
                best_mmr = mmr_val
                best_idx = idx
        selected.append(remaining.pop(best_idx))

    return selected


def greedy_knapsack_select(
    ranked_items: list[dict[str, Any]],
    daily_budget_minutes: int,
    max_items: int,
) -> tuple[list[dict[str, Any]], int]:
    """
    Selects questions within the candidate's daily study-time budget using a
    value-per-minute greedy knapsack strategy weighted by MMR rank order.
    Strictly guarantees sum(estimated_minutes) <= daily_budget_minutes.
    """
    budget = max(0, int(daily_budget_minutes))
    if budget <= 0 or not ranked_items:
        return [], 0

    total = len(ranked_items)
    # Pair original MMR rank affinity + value-per-minute efficiency
    scored_pool: list[tuple[float, int, dict[str, Any]]] = []
    for idx, item in enumerate(ranked_items):
        est = max(5, int(item.get("estimated_minutes") or 30))
        if est > budget:
            continue
        rank_factor = 1.0 - (idx / max(1, total)) * 0.35
        density = (float(item["score"]) * rank_factor) / ((est / 30.0) ** 0.5)
        scored_pool.append((density, idx, item))

    scored_pool.sort(key=lambda t: (-t[0], t[1]))

    chosen: list[dict[str, Any]] = []
    used_minutes = 0
    for _, _, item in scored_pool:
        if len(chosen) >= max_items:
            break
        est = max(5, int(item.get("estimated_minutes") or 30))
        if used_minutes + est <= budget:
            chosen.append(item)
            used_minutes += est

    return chosen, used_minutes


def recommendation_to_dict(rec: Recommendation) -> dict[str, Any]:
    return {
        "id": rec.id,
        "_id": rec.id,  # Preserves frontend `item._id` compatibility
        "user_id": rec.user_id,
        "question_id": rec.question_id,
        "question_key": rec.question_key,
        "title": rec.title,
        "topic": rec.topic,
        "topic_id": rec.topic_id,
        "difficulty": rec.difficulty,
        "company": rec.company,
        "company_relevance": rec.company_relevance,
        "score": rec.score,
        "score_breakdown": rec.score_breakdown or {},
        "estimated_minutes": int(getattr(rec, "estimated_minutes", 30) or 30),
        "ablation_mode": getattr(rec, "ablation_mode", "full") or "full",
        "selected_in_budget": bool(getattr(rec, "selected_in_budget", True)),
        "reason": rec.reason,
        "reasons": rec.reasons or [rec.reason],
        "p_solve": getattr(rec, "p_solve", None),
        "gain_pred": getattr(rec, "gain_pred", None),
        "propensity": getattr(rec, "propensity", None),
        "is_exploration": bool(getattr(rec, "is_exploration", False)),
        "model_version": getattr(rec, "model_version", None),
        "policy": getattr(rec, "policy", None) or "baseline",
        "status": rec.status,
        "generated_at": rec.generated_at.isoformat() if rec.generated_at else None,
        "ts": rec.ts.isoformat() if getattr(rec, "ts", None) else (rec.generated_at.isoformat() if rec.generated_at else None),
    }


async def generate_recommendations_bundle(
    db: AsyncSession,
    user_id: str,
    company_id: str | None = None,
    topic: str | None = None,
    difficulty: str | None = None,
    daily_minutes: int | None = None,
    limit: int | None = None,
    ablation_mode: str | None = None,
    persist: bool = True,
    policy_override: str | None = None,
    require_evidence: bool = False,
) -> dict[str, Any]:
    """
    Core Module 9 Recommender Engine using PostgreSQL candidate filtering,
    6-factor weighted scoring P(q), deterministic reasons[], pgvector/metadata MMR,
    and greedy knapsack time-budget packing.
    When `RECOMMENDER_POLICY` (or `policy_override`) is `cold_start` or `hybrid` and
    no explicit baseline ablation mode is requested, delegates to `LearningGainRecommender`
    with safe fallback back to baseline.
    """
    from app.config.settings import get_settings

    if require_evidence and not await has_user_skill_evidence(db, user_id):
        if persist:
            await db.execute(delete(Recommendation).where(Recommendation.user_id == user_id, Recommendation.status == "new"))
            await db.commit()
        return {
            "requires_diagnostic": True,
            "questions": [],
            "topic_wise_suggestions": [],
            "ablation": {"mode": get_settings().resolved_recommender_policy, "mmr_enabled": True},
            "summary": {
                "count": 0,
                "requires_diagnostic": True,
                "target_company": company_id or "General",
                "total_estimated_minutes": 0,
                "daily_budget_minutes": daily_minutes or 300,
                "budget_utilization_percent": 0.0,
                "is_cold_start": True,
                "weak_topics": [],
                "forgotten_topics": [],
                "company_topic_weights": {},
            },
        }

    eff_policy = (policy_override or get_settings().resolved_recommender_policy).strip().lower()
    if eff_policy in ("cold_start", "hybrid") and not ablation_mode:
        try:
            from app.services.hybrid.recommender import LearningGainRecommender

            return await LearningGainRecommender.recommend(
                db=db,
                user_id=user_id,
                policy_mode=eff_policy,
                company_id=company_id,
                topic=topic,
                difficulty=difficulty,
                daily_minutes=daily_minutes,
                limit=limit,
                persist=persist,
                require_evidence=require_evidence,
            )
        except Exception as exc:
            logger.warning(f"LearningGainRecommender fallback to baseline due to error: {exc}")

    cfg = load_personalization_config()
    rec_cfg = cfg.get("recommendation") or {}
    thresh = rec_cfg.get("thresholds") or {}
    mmr_cfg = rec_cfg.get("mmr") or {}
    budget_cfg = rec_cfg.get("time_budget") or {}
    limits_cfg = rec_cfg.get("limits") or {}
    cold_cfg = rec_cfg.get("cold_start") or {}

    ablation_info = resolve_ablation_settings(ablation_mode)
    weights = ablation_info["weights"]
    use_mmr = bool(mmr_cfg.get("enabled", True)) and ablation_info["mmr_enabled"]
    mmr_lambda = float(mmr_cfg.get("lambda_mult", 0.70))

    prof = (await db.execute(select(CandidateProfile).where(CandidateProfile.user_id == user_id))).scalars().first()
    is_multi_company = str(company_id or "").strip().lower() in ("all", "__all__", "*")
    resolved_company_raw = None if is_multi_company else (company_id or (prof.target_company if prof else None))
    target_company_name = None
    target_company_slug = None
    if resolved_company_raw:
        target_company_name, target_company_slug = CompanyMapper.map_company_name(resolved_company_raw)

    effective_daily_budget = int(
        daily_minutes
        if daily_minutes is not None
        else (getattr(prof, "daily_study_minutes", None) or budget_cfg.get("default_daily_minutes", 60))
    )
    max_items = min(
        int(limits_cfg.get("max_recommendation_count", 30)),
        max(1, int(limit or limits_cfg.get("default_recommendation_count", 10))),
    )
    sql_pool_limit = int(limits_cfg.get("sql_candidate_limit", 400))

    # 1. Exclude already solved questions (from candidate_attempts AND completed OA results)
    solved_from_attempts = set(
        (
            await db.execute(
                select(CandidateAttempt.question_id).where(
                    CandidateAttempt.user_id == user_id,
                    CandidateAttempt.correct.is_(True),
                )
            )
        ).scalars().all()
    )
    solved_from_oa = set(
        (
            await db.execute(
                select(OAQuestionResult.question_id)
                .select_from(OAQuestionResult)
                .join(OAAttempt, OAAttempt.id == OAQuestionResult.attempt_id)
                .where(OAAttempt.user_id == user_id, OAQuestionResult.is_correct.is_(True))
            )
        ).scalars().all()
    )
    solved_ids = solved_from_attempts | solved_from_oa

    attempted_wrong_ids = set(
        (
            await db.execute(
                select(CandidateAttempt.question_id).where(
                    CandidateAttempt.user_id == user_id,
                    CandidateAttempt.correct.is_(False),
                )
            )
        ).scalars().all()
    )
    previously_recommended_ids = set(
        (
            await db.execute(
                select(Recommendation.question_id).where(Recommendation.user_id == user_id)
            )
        ).scalars().all()
    )

    # 2. Load Skill Intelligence, Repeated Mistakes, and Pace Benchmarks
    skill_snapshot = await SkillIntelligenceService.get_enhanced_skill_profile(db, user_id)
    elo_rating = float(skill_snapshot["profile"]["elo_rating"] or DEFAULT_CANDIDATE_RATING)
    total_attempts_logged = sum(int(sk.get("attempts") or 0) for sk in skill_snapshot["skills"]) + len(solved_ids)
    is_cold_start = total_attempts_logged < int(cold_cfg.get("min_attempts_for_history", 3))
    target_diff = (
        str(cold_cfg.get("target_difficulty", "Easy"))
        if is_cold_start
        else recommend_target_difficulty(elo_rating)
    )

    effective_by_topic: dict[str, float] = {}
    raw_by_topic: dict[str, float] = {}
    elapsed_by_topic: dict[str, float] = {}
    tax_by_topic: dict[str, str] = {}
    weak_topics_summary: list[dict[str, Any]] = []
    forgotten_topics_summary: list[dict[str, Any]] = []

    weak_cut = float(thresh.get("weak_mastery_threshold", 0.55))
    forget_cut_days = float(thresh.get("forgetting_urgency_days", 14.0))

    for sk in skill_snapshot["skills"]:
        adj = float(sk["prerequisite_adjusted_mastery"])
        raw_m = float(sk["raw_mastery_probability"])
        eff_m = float(sk["effective_mastery"])
        elapsed_d = float(sk.get("elapsed_days_since_update") or 0.0)
        tid = str(sk["topic_id"]).lower()
        tname = str(sk["topic"]).lower()
        canon_tid = canonical_topic_id(sk["topic_id"])
        effective_by_topic[tname] = adj
        effective_by_topic[tid] = adj
        effective_by_topic[canon_tid] = adj
        effective_by_topic[canonical_topic_id(sk["topic"])] = adj
        raw_by_topic[tid] = raw_m
        raw_by_topic[canon_tid] = raw_m
        elapsed_by_topic[tid] = elapsed_d
        elapsed_by_topic[canon_tid] = elapsed_d
        tax_by_topic[tname] = sk["topic_id"]
        tax_by_topic[tid] = sk["topic_id"]
        tax_by_topic[canon_tid] = sk["topic_id"]

        if adj < weak_cut and (not is_cold_start or int(sk.get("attempts") or 0) > 0):
            weak_topics_summary.append({
                "topic_id": sk["topic_id"],
                "topic": sk["topic"],
                "prerequisite_adjusted_mastery": adj,
                "raw_mastery_probability": raw_m,
            })
        if (raw_m - eff_m) >= 0.05 or (elapsed_d >= forget_cut_days and int(sk.get("attempts") or 0) > 0):
            forgotten_topics_summary.append({
                "topic_id": sk["topic_id"],
                "topic": sk["topic"],
                "raw_mastery_probability": raw_m,
                "effective_mastery": eff_m,
                "elapsed_days": round(elapsed_d, 1),
            })

    repeated = await SkillAnalyticsService.get_repeated_mistakes(db, user_id)
    mistake_topics = {str(r["topic_id"]).lower() for r in repeated}

    bench = await SkillAnalyticsService.get_time_benchmarks(db, user_id)
    pace_multiplier = max(0.75, min(1.35, float(bench.get("relative_pace_ratio") or 1.0)))

    # 3. Resolve Company Intelligence (`Company.topic_profile`)
    topic_weights: dict[str, float] = {}
    if target_company_slug:
        comp_row = (
            await db.execute(
                select(Company).where(
                    (Company.company_id == target_company_slug)
                    | (Company.name.ilike(target_company_name or target_company_slug))
                )
            )
        ).scalars().first()
        if comp_row and comp_row.topic_profile:
            topic_weights = normalize_company_topic_weights(comp_row.topic_profile)

    # 4. Efficient SQL Candidate Generation (excludes solved questions at DB level where feasible)
    q_stmt = select(Question)
    if target_company_slug:
        q_stmt = q_stmt.where(
            (cast(Question.companies, String).ilike(f"%{target_company_slug}%"))
            | (cast(Question.companies, String).ilike(f"%{(target_company_name or target_company_slug).lower()}%"))
        )
    if topic:
        q_stmt = q_stmt.where(cast(Question.topics, String).ilike(f"%{topic.strip()}%"))
    if difficulty:
        q_stmt = q_stmt.where(Question.difficulty.ilike(difficulty.strip()))
    if solved_ids:
        q_stmt = q_stmt.where(~Question.question_id.in_(list(solved_ids)))

    questions = (
        await db.execute(q_stmt.order_by(Question.frequency_percent.desc()).limit(sql_pool_limit))
    ).scalars().all()

    # Fallback to broader unsolved SQL query if strict company+topic returned sparse results
    if len(questions) < max_items and (target_company_slug or topic):
        broad_stmt = select(Question)
        if solved_ids:
            broad_stmt = broad_stmt.where(~Question.question_id.in_(list(solved_ids)))
        if difficulty:
            broad_stmt = broad_stmt.where(Question.difficulty.ilike(difficulty.strip()))
        broad_rows = (
            await db.execute(broad_stmt.order_by(Question.frequency_percent.desc()).limit(sql_pool_limit))
        ).scalars().all()
        seen_ids = {q.question_id for q in questions}
        for br in broad_rows:
            if br.question_id not in seen_ids:
                questions.append(br)
                seen_ids.add(br.question_id)

    # In multi-company mode (`company_id="all"`), also ensure diverse company coverage across rows
    if is_multi_company and len(questions) > 0:
        by_primary_comp: dict[str, list[Question]] = {}
        for q in questions:
            c_list = q.companies or []
            p_comp = str(c_list[0]).lower() if c_list else "general"
            by_primary_comp.setdefault(p_comp, []).append(q)
        interleaved: list[Question] = []
        comp_keys = list(by_primary_comp.keys())
        max_len = max((len(v) for v in by_primary_comp.values()), default=0)
        for i in range(max_len):
            for ck in comp_keys:
                bucket = by_primary_comp[ck]
                if i < len(bucket):
                    interleaved.append(bucket[i])
        questions = interleaved[:sql_pool_limit]

    # Cold-start / empty bank safety fallback using curated CodingBank if SQL question table has <1 rows
    candidate_dicts: list[dict[str, Any]] = []
    seen_dedupe: set[str] = set()
    est_map = budget_cfg.get("estimated_minutes_by_difficulty") or {"Easy": 15, "Medium": 30, "Hard": 50}
    cold_fundamentals = {str(x).lower() for x in (cold_cfg.get("fundamental_topics") or [])}
    mistake_bonus_val = float(thresh.get("repeated_mistake_bonus", 0.12))
    elo_spread = float(thresh.get("elo_spread", 350.0))

    # Put CodingBank executable problems first so candidates receive full problem descriptions
    # + runnable Sample Input & Output test cases alongside PostgreSQL Question rows.
    coding_pool: list[dict[str, Any]] = []
    for cb in CodingBank.get_all():
        if cb.id in solved_ids:
            continue
        if topic and not any(topic.strip().lower() in t.lower() for t in cb.topics):
            continue
        if difficulty and cb.difficulty.lower() != difficulty.strip().lower():
            continue
        cb_comps = [str(c).lower() for c in cb.companies]
        if target_company_slug and not any(target_company_slug in c or c in target_company_slug for c in cb_comps):
            continue
        coding_pool.append({
            "question_id": cb.id,
            "question_key": cb.id,
            "title": cb.title,
            "leetcode_url": None,
            "topics": cb.topics,
            "difficulty": cb.difficulty,
            "companies": cb.companies,
            "frequency_percent": 90.0 if (target_company_slug and target_company_slug in cb_comps) else 85.0,
            "has_thirty_days": True,
            "has_three_months": True,
            "has_six_months": True,
            "has_executable_tests": True,
            "embedding": None,
        })

    raw_pool_tuples = coding_pool + [
        {
            "question_id": q.question_id,
            "question_key": q.question_key,
            "title": q.title,
            "leetcode_url": q.leetcode_url,
            "topics": q.topics or [],
            "difficulty": q.difficulty or "Medium",
            "companies": q.companies or [],
            "frequency_percent": safe_float(q.frequency_percent, 35.0),
            "has_thirty_days": bool(q.has_thirty_days),
            "has_three_months": bool(q.has_three_months),
            "has_six_months": bool(q.has_six_months),
            "embedding": q.embedding if isinstance(q.embedding, list) else None,
        }
        for q in questions
    ]

    # Re-interleave across primary companies when multi-company mode is requested
    if is_multi_company and len(raw_pool_tuples) > 1:
        by_c: dict[str, list[dict[str, Any]]] = {}
        for row_t in raw_pool_tuples:
            c0 = str((row_t.get("companies") or ["general"])[0]).lower()
            by_c.setdefault(c0, []).append(row_t)
        inter_raw: list[dict[str, Any]] = []
        keys_c = list(by_c.keys())
        max_b = max((len(v) for v in by_c.values()), default=0)
        for idx_i in range(max_b):
            for ck in keys_c:
                if idx_i < len(by_c[ck]):
                    inter_raw.append(by_c[ck][idx_i])
        raw_pool_tuples = inter_raw

    now = datetime.now(timezone.utc)
    for item in raw_pool_tuples:
        qid = str(item["question_id"])
        qkey = str(item.get("question_key") or qid)
        if qid in seen_dedupe or qkey in seen_dedupe or qid in solved_ids:
            continue
        seen_dedupe.add(qid)
        seen_dedupe.add(qkey)

        q_topics = [str(t).strip() for t in (item.get("topics") or []) if str(t).strip()]
        t_name = primary_topic(q_topics)
        mapped = InterviewEngine._map_topic_to_taxonomy(t_name)
        t_id = mapped[0][0] if mapped else tax_by_topic.get(t_name.lower(), t_name.lower().replace(" ", "-"))

        mastery_val = effective_by_topic.get(
            t_id.lower(),
            effective_by_topic.get(t_name.lower(), float(cold_cfg.get("default_mastery", 0.35))),
        )
        raw_val = raw_by_topic.get(t_id.lower(), mastery_val)
        decay_urgency = min(0.15, max(0.0, (raw_val - mastery_val) * 0.5))

        # Component C: Company Relevance
        c_score = compute_company_relevance(
            q_topics=q_topics,
            q_companies=item.get("companies") or [],
            target_company=target_company_name or target_company_slug,
            topic_weights=topic_weights,
        )

        # Component G: Skill Gap + Cold-Start Fundamentals + Repeated Mistakes + Forgetting
        g_score = max(0.0, min(1.0, (1.0 - mastery_val) + decay_urgency))
        if t_id.lower() in mistake_topics or t_name.lower() in mistake_topics:
            g_score = min(1.0, g_score + mistake_bonus_val)
        if is_cold_start and (t_id.lower() in cold_fundamentals or t_name.lower() in cold_fundamentals):
            g_score = min(1.0, max(g_score, 0.85))
        g_score = round(g_score, 4)

        # Component D: Difficulty Suitability (Elo calibrated, or Easy on cold start)
        q_diff = str(item.get("difficulty") or "Medium").strip().capitalize()
        if q_diff not in ("Easy", "Medium", "Hard"):
            q_diff = "Medium"
        d_score = compute_difficulty_fit(
            question_diff=q_diff,
            candidate_elo=elo_rating,
            is_cold_start=is_cold_start,
            cold_start_diff=str(cold_cfg.get("target_difficulty", "Easy")),
            elo_spread=elo_spread,
        )

        # Component F: Question Frequency
        f_score = round(min(1.0, max(0.0, safe_float(item.get("frequency_percent"), 0.0) / 100.0)), 4)

        # Component R: Recency
        if item.get("has_thirty_days"):
            r_score = 1.0
        elif item.get("has_three_months"):
            r_score = 0.70
        elif item.get("has_six_months"):
            r_score = 0.45
        else:
            r_score = 0.25

        # Component N: Novelty / Diversity (plus multi-company diversity tie-breaker)
        if qid in previously_recommended_ids:
            n_score = 0.35
        elif qid in attempted_wrong_ids:
            n_score = 0.65
        else:
            n_score = 1.0

        total_score = (
            weights["w1_company_relevance"] * c_score
            + weights["w2_skill_gap"] * g_score
            + weights["w3_difficulty_suitability"] * d_score
            + weights["w4_frequency"] * f_score
            + weights["w5_recency"] * r_score
            + weights["w6_novelty"] * n_score
        )
        total_score = round(min(1.0, max(0.0, total_score)), 4)

        base_est = int(est_map.get(q_diff, 30))
        est_minutes = int(max(10, min(90, round((base_est * pace_multiplier) / 5.0) * 5)))

        # Deterministic template reasons (NO LLM) aligned cleanly with top contributing factors
        reasons: list[str] = []
        if is_cold_start:
            reasons.append(f"Cold-start foundation track prioritizes {q_diff} {t_name} practice")
        else:
            reasons.append(f"Effective mastery in {t_name} is {round(mastery_val * 100)}% (gap weight {round(weights['w2_skill_gap'] * 100)}%)")

        if decay_urgency >= 0.04:
            reasons.append(f"Forgetting decay detected (raw {round(raw_val * 100)}% -> effective {round(mastery_val * 100)}%)")
        if c_score >= 0.60 and weights["w1_company_relevance"] > 0:
            reasons.append(f"High {target_company_name or 'company'} topic alignment ({round(c_score * 100)}%)")
        if d_score >= 0.75 and weights["w3_difficulty_suitability"] > 0:
            reasons.append(f"{q_diff} difficulty fits your {target_diff} band (Elo {round(elo_rating)})")
        if t_id.lower() in mistake_topics:
            reasons.append("Addresses topic with >=3 repeated error tags")
        if f_score >= 0.60 and weights["w4_frequency"] > 0:
            reasons.append(f"Frequently reported ({round(f_score * 100)}% frequency)")
        if n_score >= 0.99 and weights["w6_novelty"] > 0:
            reasons.append("Fresh unseen problem")

        reason_summary = "; ".join(reasons) + "."
        raw_comp_list = [str(c).strip() for c in (item.get("companies") or []) if str(c).strip()]
        pretty_companies = [CompanyMapper.map_company_name(c)[0] for c in raw_comp_list[:3]]
        if target_company_name and target_company_name.lower() in [c.lower() for c in pretty_companies]:
            comp_display = target_company_name
        elif pretty_companies:
            comp_display = ", ".join(pretty_companies[:2])
        else:
            comp_display = target_company_name or "Multi-Company"

        candidate_dicts.append({
            "question_id": qid,
            "question_key": qkey,
            "title": item["title"],
            "leetcode_url": item.get("leetcode_url"),
            "has_executable_tests": bool(item.get("has_executable_tests") or CodingBank.get_by_id(qid)),
            "topic": t_name,
            "topic_id": t_id,
            "difficulty": q_diff,
            "company": comp_display,
            "companies": pretty_companies,
            "company_relevance": c_score,
            "score": total_score,
            "score_breakdown": {
                "company_relevance": c_score,
                "skill_gap": g_score,
                "difficulty_suitability": d_score,
                "frequency": f_score,
                "recency": r_score,
                "novelty": n_score,
            },
            "estimated_minutes": est_minutes,
            "ablation_mode": ablation_info["mode"],
            "reason": reason_summary,
            "reasons": reasons,
            "_topics_all": q_topics or [t_name],
            "_companies_all": item.get("companies") or [],
            "_embedding": item.get("embedding"),
        })

    # 5. Rerank with MMR (unless disabled by ablation) then Greedy Knapsack within daily study budget
    candidate_dicts.sort(key=lambda x: (-float(x["score"]), str(x["question_id"])))
    reranked = (
        mmr_rerank(candidate_dicts, limit=max(max_items * 2, 16), lambda_mult=mmr_lambda)
        if use_mmr
        else candidate_dicts[: max(max_items * 2, 16)]
    )
    selected_items, used_minutes = greedy_knapsack_select(
        reranked,
        daily_budget_minutes=effective_daily_budget,
        max_items=max_items,
    )

    # Strip internal keys cleanly
    clean_questions: list[dict[str, Any]] = []
    if persist and selected_items:
        # Mark older 'new' recommendations in this ablation batch replaced by fresh set if refreshing
        await db.execute(
            delete(Recommendation).where(
                Recommendation.user_id == user_id,
                Recommendation.status == "new",
            )
        )

    persisted_models: list[Recommendation] = []
    for item in selected_items:
        clean_entry = {k: v for k, v in item.items() if not k.startswith("_")}
        clean_entry["selected_in_budget"] = True
        clean_entry["status"] = "new"
        clean_entry["generated_at"] = now.isoformat()
        clean_entry["ts"] = now.isoformat()
        clean_entry.setdefault("propensity", 1.0)
        clean_entry.setdefault("is_exploration", False)
        clean_entry.setdefault("policy", "baseline")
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
                ablation_mode=ablation_info["mode"],
                selected_in_budget=True,
                reason=clean_entry["reason"],
                reasons=clean_entry["reasons"],
                p_solve=clean_entry.get("p_solve"),
                gain_pred=clean_entry.get("gain_pred"),
                propensity=float(clean_entry.get("propensity", 1.0)),
                is_exploration=bool(clean_entry.get("is_exploration", False)),
                model_version=clean_entry.get("model_version"),
                policy=str(clean_entry.get("policy", "baseline")),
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

    # Compute diversity & company coverage metrics
    unique_topics = sorted({q["topic"] for q in clean_questions})
    avg_pair_sim = 0.0
    if len(selected_items) > 1:
        sims = [
            question_similarity(selected_items[i], selected_items[j])
            for i in range(len(selected_items))
            for j in range(i + 1, len(selected_items))
        ]
        avg_pair_sim = round(sum(sims) / len(sims), 4) if sims else 0.0

    cov_denom = max(1, min(len(topic_weights), max_items)) if topic_weights else max(1, max_items)
    covered_company_topics = (
        [t for t in unique_topics if t.lower() in {k.lower() for k in topic_weights}]
        if topic_weights
        else unique_topics
    )

    from app.recommendation.topic_wise import build_topic_wise_suggestions

    topic_wise_suggestions = await build_topic_wise_suggestions(
        db=db,
        user_id=user_id,
        company_id=company_id,
        per_topic=3,
        skill_data=skill_snapshot,
        solved_ids=solved_ids,
        company_topic_weights=topic_weights,
    )

    return {
        "questions": clean_questions,
        "topic_wise_suggestions": topic_wise_suggestions,
        "ablation": ablation_info,
        "summary": {
            "count": len(clean_questions),
            "target_company": target_company_name or target_company_slug or "General",
            "total_estimated_minutes": used_minutes,
            "daily_budget_minutes": effective_daily_budget,
            "budget_utilization_percent": round((used_minutes / effective_daily_budget) * 100.0, 1) if effective_daily_budget > 0 else 0.0,
            "is_cold_start": is_cold_start,
            "elo_rating": round(elo_rating, 1),
            "recommended_difficulty": target_diff,
            "diversity_score": round(max(0.0, 1.0 - avg_pair_sim), 4),
            "unique_topics_count": len(unique_topics),
            "company_topic_coverage_percent": round(min(100.0, (len(covered_company_topics) / cov_denom) * 100.0), 1),
            "weak_topics": weak_topics_summary[:6],
            "forgotten_topics": forgotten_topics_summary[:6],
            "company_topic_weights": topic_weights,
        },
    }


async def generate_recommendations(
    db: AsyncSession,
    user_id: str,
    limit: int = 20,
    company_id: str | None = None,
    daily_minutes: int | None = None,
    ablation_mode: str | None = None,
) -> list[dict[str, Any]]:
    """Backward-compatible list wrapper preserving existing callers & `/api/recommendations` contract."""
    bundle = await generate_recommendations_bundle(
        db=db,
        user_id=user_id,
        company_id=company_id,
        daily_minutes=daily_minutes,
        limit=limit,
        ablation_mode=ablation_mode,
        persist=True,
    )
    return bundle["questions"]
