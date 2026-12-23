"""
Point-in-Time Feature Builder (Phase 3) — shared strictly between training and serving.

Implements `build_features(user_id, item_id, as_of)` and pure `build_features_from_records(...)`
with strict causal cutoff `ts < as_of` so no future attempt, verdict, interview turn, or
error event can ever leak into historical or simulated feature rows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import math
from typing import Any, Sequence

import numpy as np

# Canonical numeric / encoded feature columns consumed by LightGBM & SHAP
DEFAULT_N_EMB_COMPONENTS = 8
DEFAULT_N_ERROR_CLUSTERS = 6

FEATURE_COLUMNS: list[str] = [
    "bkt_mastery",
    "topic_attempts_count",
    "decayed_topic_success",
    "trend_last5_vs_prev5",
    "days_since_last_attempt",
    "time_ratio",
    "verdict_accept_rate",
    "verdict_wa_rate",
    "verdict_tle_rate",
    "verdict_partial_rate",
    "interview_avg_coverage",
    "interview_missing_concept_count",
    *[f"err_cluster_{i}" for i in range(DEFAULT_N_ERROR_CLUSTERS)],
    "total_error_count",
    "item_topic_hash",
    "item_difficulty_num",
    "item_expected_minutes",
    "item_company_freq_conf",
    *[f"emb_{i}" for i in range(DEFAULT_N_EMB_COMPONENTS)],
    "weakness_emb_sim",
    "seen_before",
    "seen_attempts_on_item",
    "target_company_weight",
    "days_left_to_target",
    "daily_time_budget_min",
]


def _ensure_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_topic(topic: str | None) -> str:
    raw = str(topic or "general").strip().lower()
    if raw.startswith("top-"):
        raw = raw[4:]
    cleaned = raw.replace("_", " ").replace("-", " ").strip()
    alias_map = {
        "array": "arrays",
        "string": "strings",
        "linked list": "linked-lists",
        "stack": "stacks-queues",
        "queue": "stacks-queues",
        "stacks": "stacks-queues",
        "queues": "stacks-queues",
        "tree": "trees",
        "binary tree": "trees",
        "binary search tree": "binary-search-trees",
        "bst": "binary-search-trees",
        "graph": "graphs",
        "dp": "dynamic-programming",
        "heap": "heaps",
        "priority queue": "heaps",
        "hash table": "hashing",
        "hash map": "hashing",
        "operating system": "operating-systems",
        "dbms": "dbms-core",
        "database": "dbms-core",
        "sql": "sql-queries",
        "oop": "oop-design",
    }
    if cleaned in alias_map:
        return alias_map[cleaned]
    return raw.replace("_", "-").replace(" ", "-")


def _stable_topic_hash(topic: str | None) -> float:
    norm = _normalize_topic(topic)
    digest = hashlib.sha256(norm.encode("utf-8")).digest()
    return round((int.from_bytes(digest[:4], "big") % 1000) / 1000.0, 6)


def _difficulty_num(difficulty: str | None) -> float:
    d = str(difficulty or "Medium").strip().lower()
    if d == "easy":
        return 1.0
    if d == "hard":
        return 3.0
    return 2.0


def _expected_minutes_for_item(item: dict[str, Any]) -> float:
    if item.get("expected_minutes") is not None:
        return max(5.0, float(item["expected_minutes"]))
    diff = _difficulty_num(item.get("difficulty"))
    itype = str(item.get("item_type") or "coding").strip().lower()
    if itype in ("mcq", "aptitude", "cs_mcq"):
        return 2.0
    if itype == "interview":
        return 10.0
    if diff <= 1.0:
        return 15.0
    if diff >= 3.0:
        return 45.0
    return 30.0


def _bkt_step(prior: float, correct: bool, p_learn: float = 0.12, p_guess: float = 0.20, p_slip: float = 0.10) -> float:
    prior = max(0.01, min(0.99, float(prior)))
    if correct:
        num = prior * (1.0 - p_slip)
        den = num + (1.0 - prior) * p_guess
    else:
        num = prior * p_slip
        den = num + (1.0 - prior) * (1.0 - p_guess)
    post_obs = num / max(1e-9, den)
    updated = post_obs + (1.0 - post_obs) * p_learn
    return max(0.01, min(0.99, float(updated)))


def _normalize_vec(vec: np.ndarray | Sequence[float] | None) -> np.ndarray | None:
    if vec is None:
        return None
    arr = np.asarray(vec, dtype=np.float64)
    if arr.size == 0:
        return None
    norm = float(np.linalg.norm(arr))
    if norm <= 1e-12:
        return None
    return arr / norm


def _error_tag_to_cluster_idx(tag: str, n_clusters: int = DEFAULT_N_ERROR_CLUSTERS) -> int:
    t = str(tag or "").strip().lower()
    if any(k in t for k in ("time", "tle", "complexity", "slow")):
        return 0 % n_clusters
    if any(k in t for k in ("edge", "null", "empty", "bound", "overflow")):
        return 1 % n_clusters
    if any(k in t for k in ("runtime", "segfault", "index", "key")):
        return 2 % n_clusters
    if any(k in t for k in ("syntax", "compile", "type")):
        return 3 % n_clusters
    if any(k in t for k in ("concept", "gap", "missing", "incorrect_claim", "state")):
        return 4 % n_clusters
    digest = hashlib.md5(t.encode("utf-8")).digest()
    return digest[0] % n_clusters


def event_error_vector(event: dict[str, Any]) -> list[float]:
    """Builds a deterministic 10-d error feature vector from an attempt event for k-means clustering."""
    verdict = str(event.get("verdict") or "").lower()
    tags = [str(t).lower() for t in (event.get("error_tags") or [])]
    joined = " ".join([verdict, *tags])
    time_s = float(event.get("time_s") or 0.0)
    exp_s = float(event.get("expected_time_s") or 1800.0)
    time_ratio = min(4.0, time_s / max(1.0, exp_s)) if time_s > 0 else 1.0
    score = float(event.get("score") if event.get("score") is not None else 0.0)
    diff = _difficulty_num(event.get("difficulty")) / 3.0
    return [
        1.0 if ("wrong" in joined or "incorrect" in joined) else 0.0,
        1.0 if ("tle" in joined or "time" in joined) else 0.0,
        1.0 if ("runtime" in joined or "exception" in joined) else 0.0,
        1.0 if ("compile" in joined or "syntax" in joined) else 0.0,
        1.0 if ("edge" in joined or "bound" in joined or "null" in joined) else 0.0,
        1.0 if ("concept" in joined or "missing" in joined or "gap" in joined) else 0.0,
        min(5.0, float(len(tags))) / 5.0,
        time_ratio / 4.0,
        max(0.0, 1.0 - score),
        diff,
    ]


def assign_error_cluster(
    event: dict[str, Any],
    centroids: Sequence[Sequence[float]] | None = None,
    n_clusters: int = DEFAULT_N_ERROR_CLUSTERS,
) -> int:
    if centroids:
        vec = np.asarray(event_error_vector(event), dtype=np.float64)
        best_i = 0
        best_d = float("inf")
        for idx, c in enumerate(centroids):
            carr = np.asarray(c, dtype=np.float64)
            if carr.shape != vec.shape:
                continue
            d = float(np.sum((vec - carr) ** 2))
            if d < best_d:
                best_d = d
                best_i = idx
        return best_i % n_clusters
    tags = event.get("error_tags") or [event.get("verdict") or "wrong_answer"]
    return _error_tag_to_cluster_idx(str(tags[0]), n_clusters=n_clusters)


def compute_weakness_embedding(
    past_events: Sequence[dict[str, Any]],
    item_embeddings: dict[str, Sequence[float]],
    as_of: datetime,
    half_life_days: float = 14.0,
) -> np.ndarray | None:
    """
    Computes `w = normalize(sum(fail * e * decay) - sum(solve * e * decay))` strictly over `ts < as_of`.
    Returns None if no attempted items have embeddings.
    """
    as_of_utc = _ensure_utc(as_of)
    acc: np.ndarray | None = None
    for ev in past_events:
        ev_ts = _ensure_utc(ev.get("ts"))
        if ev_ts >= as_of_utc:
            continue
        iid = str(ev.get("item_id") or "")
        emb = item_embeddings.get(iid)
        if emb is None:
            continue
        e_vec = _normalize_vec(emb)
        if e_vec is None:
            continue
        age_days = max(0.0, (as_of_utc - ev_ts).total_seconds() / 86400.0)
        decay = math.pow(0.5, age_days / max(0.1, half_life_days))
        score = ev.get("score")
        solved = (float(score) >= 0.7) if score is not None else ("accept" in str(ev.get("verdict") or "").lower())
        signed = (-1.0 if solved else 1.0) * decay
        if acc is None:
            acc = signed * e_vec
        else:
            if acc.shape == e_vec.shape:
                acc = acc + signed * e_vec
    return _normalize_vec(acc)


def build_features_from_records(
    *,
    events: Sequence[dict[str, Any]],
    item: dict[str, Any],
    as_of: datetime,
    item_embeddings: dict[str, Sequence[float]] | None = None,
    interview_turns: Sequence[dict[str, Any]] | None = None,
    error_cluster_centroids: Sequence[Sequence[float]] | None = None,
    topic_bkt_prior: float | None = None,
    context: dict[str, Any] | None = None,
    half_life_days: float = 14.0,
    include_decay: bool = True,
    include_error_clusters: bool = True,
    include_embeddings: bool = True,
    include_bkt: bool = True,
) -> dict[str, float]:
    """
    Pure, deterministic point-in-time feature builder.
    Strictly filters all events and interview turns to `ts < as_of`.
    """
    as_of_utc = _ensure_utc(as_of)
    ctx = context or {}
    emb_map = item_embeddings or {}

    # 1. Strict causal filter: ONLY events strictly before `as_of`
    past_events: list[dict[str, Any]] = []
    for ev in events:
        ev_ts = ev.get("ts")
        if ev_ts is None:
            continue
        ev_ts_utc = _ensure_utc(ev_ts)
        if ev_ts_utc < as_of_utc:
            copied = dict(ev)
            copied["ts"] = ev_ts_utc
            past_events.append(copied)
    past_events.sort(key=lambda e: e["ts"])

    item_id = str(item.get("item_id") or item.get("question_id") or item.get("id") or "")
    raw_topics = item.get("topics") or []
    primary_topic = item.get("topic") or item.get("topic_id") or (raw_topics[0] if raw_topics else "general")
    target_norm_topic = _normalize_topic(primary_topic)

    # Filter events matching item's topic (or fallback gracefully)
    topic_events = [
        ev for ev in past_events if _normalize_topic(ev.get("topic_id") or ev.get("topic")) == target_norm_topic
    ]
    topic_attempts_count = len(topic_events)

    # 2. BKT mastery as-of (replayed from neutral prior over `ts < as_of` events, zero future leak)
    bkt_val = float(topic_bkt_prior if topic_bkt_prior is not None else 0.35)
    if include_bkt:
        for ev in topic_events:
            sc = ev.get("score")
            corr = (float(sc) >= 0.7) if sc is not None else ("accept" in str(ev.get("verdict") or "").lower())
            bkt_val = _bkt_step(bkt_val, corr)
    else:
        bkt_val = 0.5  # Ablation baseline when BKT feature is disabled

    # 3. Decayed per-topic success (half-life 14 days by default)
    if topic_events:
        w_sum = 0.0
        s_sum = 0.0
        for ev in topic_events:
            age_days = max(0.0, (as_of_utc - ev["ts"]).total_seconds() / 86400.0)
            w = math.pow(0.5, age_days / max(0.1, half_life_days)) if include_decay else 1.0
            sc = float(ev.get("score") if ev.get("score") is not None else (1.0 if "accept" in str(ev.get("verdict") or "").lower() else 0.0))
            w_sum += w
            s_sum += w * max(0.0, min(1.0, sc))
        decayed_topic_success = (s_sum + 0.5) / (w_sum + 1.0)
    else:
        decayed_topic_success = 0.5

    # 4. Trend (last 5 vs previous 5 in topic)
    topic_scores = [
        max(0.0, min(1.0, float(ev.get("score") if ev.get("score") is not None else 0.0)))
        for ev in topic_events
    ]
    if len(topic_scores) >= 2:
        last_slice = topic_scores[-5:]
        prev_slice = topic_scores[-10:-5] if len(topic_scores) > 5 else topic_scores[: max(1, len(topic_scores) - len(last_slice))]
        if prev_slice:
            trend_last5_vs_prev5 = (sum(last_slice) / len(last_slice)) - (sum(prev_slice) / len(prev_slice))
        else:
            trend_last5_vs_prev5 = 0.0
    else:
        trend_last5_vs_prev5 = 0.0

    # 5. Days since last attempt (topic first, else overall)
    ref_last_ev = topic_events[-1] if topic_events else (past_events[-1] if past_events else None)
    if ref_last_ev is not None:
        days_since_last = min(365.0, max(0.0, (as_of_utc - ref_last_ev["ts"]).total_seconds() / 86400.0))
    else:
        days_since_last = 365.0

    # 6. Time ratio across recent topic / past events
    ratio_vals: list[float] = []
    source_for_time = topic_events if topic_events else past_events
    for ev in source_for_time[-10:]:
        t_s = ev.get("time_s")
        exp_s = ev.get("expected_time_s")
        if t_s is not None and exp_s is not None and float(exp_s) > 0:
            ratio_vals.append(min(5.0, max(0.05, float(t_s) / float(exp_s))))
    time_ratio = (sum(ratio_vals) / len(ratio_vals)) if ratio_vals else 1.0

    # 7. Verdict mix across past events (prefer topic events if >=2, else all past events)
    mix_pool = topic_events if len(topic_events) >= 2 else past_events
    if mix_pool:
        n_mix = float(len(mix_pool))
        acc_c = wa_c = tle_c = part_c = 0.0
        for ev in mix_pool:
            v = str(ev.get("verdict") or "").lower()
            sc = ev.get("score")
            if "accept" in v or "correct" == v or (sc is not None and float(sc) >= 0.85):
                acc_c += 1.0
            elif "tle" in v or "time limit" in v:
                tle_c += 1.0
            elif "partial" in v or (sc is not None and 0.2 < float(sc) < 0.85):
                part_c += 1.0
            else:
                wa_c += 1.0
        verdict_accept_rate = acc_c / n_mix
        verdict_wa_rate = wa_c / n_mix
        verdict_tle_rate = tle_c / n_mix
        verdict_partial_rate = part_c / n_mix
    else:
        verdict_accept_rate = 0.0
        verdict_wa_rate = 0.0
        verdict_tle_rate = 0.0
        verdict_partial_rate = 0.0

    # 8. Interview coverage and missing-concept counts strictly < as_of
    cov_vals: list[float] = []
    missing_concept_count = 0
    for turn in (interview_turns or []):
        t_ts = turn.get("ts")
        if t_ts is not None and _ensure_utc(t_ts) >= as_of_utc:
            continue
        ev_dict = turn.get("evaluation") or turn
        if isinstance(ev_dict, dict):
            if ev_dict.get("coverage") is not None:
                cov_vals.append(float(ev_dict["coverage"]))
            elif ev_dict.get("score") is not None:
                s = float(ev_dict["score"])
                cov_vals.append(s / 100.0 if s > 1.0 else s)
            miss = ev_dict.get("missing") or ev_dict.get("identified_gaps") or []
            if isinstance(miss, list):
                missing_concept_count += len(miss)
    if not cov_vals:
        for ev in past_events:
            if str(ev.get("source") or "").startswith("interview") or ev.get("source") == "backfill_interview":
                if ev.get("score") is not None:
                    cov_vals.append(float(ev["score"]))
                if isinstance(ev.get("error_tags"), list):
                    missing_concept_count += len(ev["error_tags"])
    interview_avg_coverage = (sum(cov_vals) / len(cov_vals)) if cov_vals else 0.5

    # 9. Error-cluster counts strictly < as_of
    cluster_counts = [0.0] * DEFAULT_N_ERROR_CLUSTERS
    total_error_count = 0
    for ev in past_events:
        sc = ev.get("score")
        v = str(ev.get("verdict") or "").lower()
        is_fail = (sc is not None and float(sc) < 0.7) or ("wrong" in v or "tle" in v or "error" in v or "incorrect" in v)
        if not is_fail and not ev.get("error_tags"):
            continue
        total_error_count += 1
        if include_error_clusters:
            c_idx = assign_error_cluster(ev, centroids=error_cluster_centroids, n_clusters=DEFAULT_N_ERROR_CLUSTERS)
            age_days = max(0.0, (as_of_utc - ev["ts"]).total_seconds() / 86400.0)
            w = math.pow(0.5, age_days / max(0.1, half_life_days)) if include_decay else 1.0
            cluster_counts[c_idx] += w

    # 10. Item features
    freq_pct = float(item.get("frequency_percent") or 0.0)
    freq_norm = max(0.0, min(1.0, freq_pct / 100.0 if freq_pct > 1.0 else freq_pct))
    comp_conf = float(item.get("confidence") if item.get("confidence") is not None else 0.8)
    company_weight = float(item.get("company_topic_weight") if item.get("company_topic_weight") is not None else ctx.get("target_company_weight", 0.5))
    item_company_freq_conf = freq_norm * max(0.0, min(1.0, comp_conf))

    raw_item_emb = emb_map.get(item_id) or item.get("embedding")
    item_emb_norm = _normalize_vec(raw_item_emb) if include_embeddings else None
    emb_components = [0.0] * DEFAULT_N_EMB_COMPONENTS
    if item_emb_norm is not None:
        for i in range(min(DEFAULT_N_EMB_COMPONENTS, item_emb_norm.size)):
            emb_components[i] = round(float(item_emb_norm[i]), 6)

    # 11. User-item features
    weakness_emb_sim = 0.0
    if include_embeddings and item_emb_norm is not None:
        w_vec = compute_weakness_embedding(past_events, emb_map, as_of=as_of_utc, half_life_days=half_life_days)
        if w_vec is not None and w_vec.shape == item_emb_norm.shape:
            weakness_emb_sim = float(np.dot(w_vec, item_emb_norm))

    seen_attempts = sum(1 for ev in past_events if str(ev.get("item_id") or "") == item_id)
    seen_before = 1.0 if seen_attempts > 0 else 0.0

    # 12. Context features
    days_left = float(ctx.get("days_left_to_target", 60.0))
    daily_budget = float(ctx.get("daily_time_budget_min", 90.0))

    features: dict[str, float] = {
        "bkt_mastery": round(bkt_val, 6),
        "topic_attempts_count": float(topic_attempts_count),
        "decayed_topic_success": round(decayed_topic_success, 6),
        "trend_last5_vs_prev5": round(trend_last5_vs_prev5, 6),
        "days_since_last_attempt": round(days_since_last, 4),
        "time_ratio": round(time_ratio, 6),
        "verdict_accept_rate": round(verdict_accept_rate, 6),
        "verdict_wa_rate": round(verdict_wa_rate, 6),
        "verdict_tle_rate": round(verdict_tle_rate, 6),
        "verdict_partial_rate": round(verdict_partial_rate, 6),
        "interview_avg_coverage": round(interview_avg_coverage, 6),
        "interview_missing_concept_count": float(missing_concept_count),
        **{f"err_cluster_{i}": round(cluster_counts[i], 6) for i in range(DEFAULT_N_ERROR_CLUSTERS)},
        "total_error_count": float(total_error_count),
        "item_topic_hash": _stable_topic_hash(primary_topic),
        "item_difficulty_num": _difficulty_num(item.get("difficulty")),
        "item_expected_minutes": _expected_minutes_for_item(item),
        "item_company_freq_conf": round(item_company_freq_conf, 6),
        **{f"emb_{i}": emb_components[i] for i in range(DEFAULT_N_EMB_COMPONENTS)},
        "weakness_emb_sim": round(weakness_emb_sim, 6),
        "seen_before": seen_before,
        "seen_attempts_on_item": float(seen_attempts),
        "target_company_weight": round(float(company_weight), 6),
        "days_left_to_target": round(days_left, 4),
        "daily_time_budget_min": round(daily_budget, 2),
    }
    return features


def feature_vector(feature_dict: dict[str, Any]) -> list[float]:
    """Converts a feature dictionary into the ordered numeric vector matching `FEATURE_COLUMNS`."""
    return [float(feature_dict.get(col, 0.0) or 0.0) for col in FEATURE_COLUMNS]


async def build_features(
    user_id: str,
    item_id: str,
    as_of: datetime,
    *,
    db: Any = None,
    company_id: str | None = None,
    item_override: dict[str, Any] | None = None,
    centroids_override: Sequence[Sequence[float]] | None = None,
) -> dict[str, float]:
    """
    Shared DB-backed point-in-time feature builder `build_features(user_id, item_id, as_of)`.
    Reads ONLY rows with `ts < as_of` (and `created_at < as_of` for interview turns).
    Safe to call from both training snapshot generation and online serving.
    """
    from sqlalchemy import select
    from app.database.postgres import AsyncSessionLocal
    from app.models.candidate import CandidateProfile, SkillProfile
    from app.models.company import Company
    from app.models.hybrid import AttemptEvent, ErrorCluster
    from app.models.interview import InterviewMessage, TechnicalInterview
    from app.models.question import Question
    from app.services.oa_engine.coding_bank import CodingBank

    as_of_utc = _ensure_utc(as_of)

    async def _run(session: Any) -> dict[str, float]:
        # Strictly `AttemptEvent.ts < as_of_utc`
        ev_rows = (
            await session.execute(
                select(AttemptEvent)
                .where(AttemptEvent.user_id == user_id, AttemptEvent.ts < as_of_utc)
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
                "partial": r.partial,
                "time_s": r.time_s,
                "expected_time_s": r.expected_time_s,
                "error_tags": r.error_tags or [],
                "source": r.source,
                "topic_id": r.topic_id,
                "difficulty": r.difficulty,
            }
            for r in ev_rows
        ]

        # Resolve target item
        item_dict: dict[str, Any] = dict(item_override or {})
        item_embeddings: dict[str, Sequence[float]] = {}
        if not item_dict:
            q_row = (
                await session.execute(
                    select(Question).where((Question.id == item_id) | (Question.question_id == item_id))
                )
            ).scalars().first()
            if q_row:
                item_dict = {
                    "item_id": q_row.id,
                    "question_id": q_row.question_id,
                    "topics": list(q_row.topics or []),
                    "topic": (q_row.topics[0] if q_row.topics else "general"),
                    "difficulty": q_row.difficulty,
                    "frequency_percent": q_row.frequency_percent,
                    "confidence": q_row.confidence,
                    "embedding": q_row.embedding,
                }
                if q_row.embedding is not None:
                    item_embeddings[q_row.id] = q_row.embedding
                    item_embeddings[q_row.question_id] = q_row.embedding
            else:
                cb_map = {p.id: p for p in CodingBank.get_all_problems()}
                cb_item = cb_map.get(item_id)
                if cb_item:
                    item_dict = {
                        "item_id": cb_item.id,
                        "topics": list(cb_item.topics or []),
                        "topic": cb_item.topics[0] if cb_item.topics else "general",
                        "difficulty": cb_item.difficulty,
                        "frequency_percent": 75.0,
                        "confidence": 0.8,
                    }
                else:
                    item_dict = {"item_id": item_id, "topic": "general", "difficulty": "Medium"}

        # Fetch embeddings for items previously attempted `< as_of`
        attempted_ids = list({str(e["item_id"]) for e in events_dicts if e.get("item_id")})
        if attempted_ids:
            q_emb_rows = (
                await session.execute(
                    select(Question.id, Question.question_id, Question.embedding).where(
                        (Question.id.in_(attempted_ids)) | (Question.question_id.in_(attempted_ids))
                    )
                )
            ).all()
            for qid, qkid, qemb in q_emb_rows:
                if qemb is not None:
                    item_embeddings[str(qid)] = qemb
                    item_embeddings[str(qkid)] = qemb

        # Interview turns strictly `< as_of`
        iv_rows = (
            await session.execute(
                select(InterviewMessage)
                .join(TechnicalInterview, InterviewMessage.interview_id == TechnicalInterview.id)
                .where(
                    TechnicalInterview.user_id == user_id,
                    InterviewMessage.sender == "candidate",
                    InterviewMessage.created_at < as_of_utc,
                )
            )
        ).scalars().all()
        iv_turns = [{"ts": r.created_at, "evaluation": r.evaluation or {}} for r in iv_rows]

        # Error cluster centroids if available
        centroids = centroids_override
        if centroids is None:
            ec_rows = (
                await session.execute(select(ErrorCluster).order_by(ErrorCluster.cluster_index.asc()))
            ).scalars().all()
            if ec_rows:
                centroids = [c.centroid for c in ec_rows if c.centroid]

        # Context (target company, daily budget)
        prof = (
            await session.execute(select(CandidateProfile).where(CandidateProfile.user_id == user_id))
        ).scalars().first()
        eff_comp = company_id or (prof.target_company if prof else None)
        topic_weight = 0.5
        if eff_comp:
            comp = (
                await session.execute(
                    select(Company).where(
                        (Company.id == eff_comp) | (Company.company_id == eff_comp) | (Company.name.ilike(eff_comp))
                    )
                )
            ).scalars().first()
            if comp and isinstance(comp.topic_profile, dict):
                primary_t = _normalize_topic(item_dict.get("topic"))
                for k, v in comp.topic_profile.items():
                    if _normalize_topic(k) == primary_t:
                        topic_weight = float(v)
                        break

        context = {
            "target_company_weight": topic_weight,
            "days_left_to_target": 60.0,
            "daily_time_budget_min": float(getattr(prof, "daily_time_budget_minutes", None) or 90.0),
        }

        return build_features_from_records(
            events=events_dicts,
            item=item_dict,
            as_of=as_of_utc,
            item_embeddings=item_embeddings,
            interview_turns=iv_turns,
            error_cluster_centroids=centroids,
            context=context,
        )

    if db is not None:
        return await _run(db)

    async with AsyncSessionLocal() as session:
        return await _run(session)
