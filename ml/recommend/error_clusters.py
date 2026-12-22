"""
Error Clustering (`error_clusters` + `user_error_stats`) & Snapshot Materializer (Phase 4).

Clusters failed/suboptimal attempt error vectors using k-means, populates `error_clusters`
and `user_error_stats`, and constructs leak-free `feature_snapshots` (`ts < as_of`) for
offline `p_solve` and `gain` model training.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Sequence
import uuid

import numpy as np
from sklearn.cluster import KMeans

from ml.recommend.features import (
    DEFAULT_N_ERROR_CLUSTERS,
    _ensure_utc,
    _normalize_topic,
    build_features_from_records,
    event_error_vector,
)


def _derive_cluster_label(tags: list[str], centroid: list[float]) -> str:
    if tags:
        top = tags[0].replace("_", " ").strip().title()
        return f"Cluster: {top}"
    dim_names = [
        "Wrong Answer",
        "Time Limit Exceeded",
        "Runtime Error",
        "Compile/Syntax Error",
        "Edge Case / Bounds",
        "Concept Gap",
    ]
    best_i = int(np.argmax(centroid[:6])) if len(centroid) >= 6 else 0
    return dim_names[best_i]


def fit_error_clusters_from_events(
    events: Sequence[dict[str, Any]],
    n_clusters: int = DEFAULT_N_ERROR_CLUSTERS,
    random_state: int = 42,
) -> dict[str, Any]:
    """
    Fits KMeans over error vectors of failed/suboptimal attempts.
    Returns centroids, metadata per cluster, and per-user cluster statistics.
    """
    failed_events: list[dict[str, Any]] = []
    for ev in events:
        sc = ev.get("score")
        v = str(ev.get("verdict") or "").lower()
        is_fail = (sc is not None and float(sc) < 0.7) or any(
            k in v for k in ("wrong", "tle", "time", "error", "incorrect", "partial")
        )
        if is_fail or ev.get("error_tags"):
            failed_events.append(ev)

    if len(failed_events) < max(3, n_clusters):
        return {
            "status": "skipped_insufficient_errors",
            "n_error_events": len(failed_events),
            "clusters": [],
            "user_stats": [],
        }

    k = min(int(n_clusters), len(failed_events))
    X = np.asarray([event_error_vector(ev) for ev in failed_events], dtype=np.float64)
    kmeans = KMeans(n_clusters=k, random_state=random_state, n_init=10)
    labels = kmeans.fit_predict(X)
    centroids = kmeans.cluster_centers_.tolist()

    cluster_tags: dict[int, Counter[str]] = defaultdict(Counter)
    cluster_items: dict[int, Counter[str]] = defaultdict(Counter)
    user_counts: dict[tuple[str, int], int] = defaultdict(int)
    user_last_seen: dict[tuple[str, int], datetime] = {}

    for idx, ev in enumerate(failed_events):
        cid = int(labels[idx])
        tags = [str(t) for t in (ev.get("error_tags") or []) if t]
        if not tags and ev.get("verdict"):
            tags = [str(ev["verdict"])]
        for t in tags:
            cluster_tags[cid][t] += 1
        if ev.get("item_id"):
            cluster_items[cid][str(ev["item_id"])] += 1
        uid = str(ev.get("user_id") or "")
        if uid:
            key = (uid, cid)
            user_counts[key] += 1
            ev_ts = _ensure_utc(ev.get("ts"))
            prev_ts = user_last_seen.get(key)
            if prev_ts is None or ev_ts > prev_ts:
                user_last_seen[key] = ev_ts

    clusters_out: list[dict[str, Any]] = []
    for cid in range(k):
        top_tags = [t for t, _ in cluster_tags[cid].most_common(5)]
        sample_items = [iid for iid, _ in cluster_items[cid].most_common(5)]
        clusters_out.append({
            "cluster_index": cid,
            "label": _derive_cluster_label(top_tags, centroids[cid]),
            "centroid": [round(float(v), 6) for v in centroids[cid]],
            "top_error_tags": top_tags,
            "sample_question_ids": sample_items,
        })

    user_stats_out: list[dict[str, Any]] = []
    for (uid, cid), cnt in sorted(user_counts.items()):
        user_stats_out.append({
            "user_id": uid,
            "cluster_index": cid,
            "error_count": int(cnt),
            "last_seen_at": user_last_seen[(uid, cid)],
        })

    return {
        "status": "ok",
        "n_error_events": len(failed_events),
        "clusters": clusters_out,
        "user_stats": user_stats_out,
    }


async def refresh_error_clusters_in_db(
    db: Any,
    *,
    n_clusters: int = DEFAULT_N_ERROR_CLUSTERS,
    model_version: str | None = None,
) -> dict[str, Any]:
    """Reads `attempt_events`, fits KMeans error clusters, and persists `error_clusters` & `user_error_stats`."""
    from sqlalchemy import delete, select
    from app.models.hybrid import AttemptEvent, ErrorCluster, UserErrorStat

    rows = (await db.execute(select(AttemptEvent).order_by(AttemptEvent.ts.asc()))).scalars().all()
    events = [
        {
            "user_id": r.user_id,
            "item_id": r.item_id,
            "ts": r.ts,
            "verdict": r.verdict,
            "score": r.score,
            "time_s": r.time_s,
            "expected_time_s": r.expected_time_s,
            "error_tags": r.error_tags or [],
            "difficulty": r.difficulty,
        }
        for r in rows
    ]
    fitted = fit_error_clusters_from_events(events, n_clusters=n_clusters)
    if fitted["status"] != "ok":
        return fitted

    version_str = model_version or datetime.now(timezone.utc).strftime("ec-%Y%m%d-%H%M%S")
    now = datetime.now(timezone.utc)
    await db.execute(delete(UserErrorStat))
    await db.execute(delete(ErrorCluster))
    for c in fitted["clusters"]:
        db.add(
            ErrorCluster(
                cluster_index=c["cluster_index"],
                label=c["label"],
                centroid=c["centroid"],
                top_error_tags=c["top_error_tags"],
                sample_question_ids=c["sample_question_ids"],
                model_version=version_str,
                updated_at=now,
            )
        )
    for us in fitted["user_stats"]:
        db.add(
            UserErrorStat(
                id=str(uuid.uuid4()),
                user_id=us["user_id"],
                cluster_index=us["cluster_index"],
                error_count=us["error_count"],
                last_seen_at=us["last_seen_at"],
            )
        )
    await db.commit()
    fitted["model_version"] = version_str
    return fitted


def build_point_in_time_snapshots(
    events: Sequence[dict[str, Any]],
    *,
    items_by_id: dict[str, dict[str, Any]],
    item_embeddings: dict[str, Sequence[float]] | None = None,
    centroids: Sequence[Sequence[float]] | None = None,
    source: str = "live",
) -> list[dict[str, Any]]:
    """
    Converts chronological events into point-in-time training snapshots where each snapshot
    uses ONLY events strictly `< event['ts']` (`as_of = event['ts']`).
    Computes both:
      - `label_solved`: 1 if solved within time limit (`score >= 0.7` and `time_s <= expected_time_s`), else 0
      - `label_gain`: next same-topic attempt score minus previous-5 mean in that topic (when next attempt exists)
    """
    by_user: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ev in events:
        uid = str(ev.get("user_id") or "")
        if not uid or ev.get("ts") is None:
            continue
        copied = dict(ev)
        copied["ts"] = _ensure_utc(copied["ts"])
        by_user[uid].append(copied)

    snapshots: list[dict[str, Any]] = []
    for uid, u_events in by_user.items():
        u_events.sort(key=lambda e: e["ts"])
        # Pre-index by normalized topic for next-attempt gain label calculation
        topic_indices: dict[str, list[int]] = defaultdict(list)
        for idx, ev in enumerate(u_events):
            topic_indices[_normalize_topic(ev.get("topic_id") or ev.get("topic"))].append(idx)

        pos_in_topic: dict[int, int] = {}
        for t_key, idx_list in topic_indices.items():
            for pos, orig_idx in enumerate(idx_list):
                pos_in_topic[orig_idx] = pos

        for idx, ev in enumerate(u_events):
            iid = str(ev.get("item_id") or "")
            item_meta = items_by_id.get(
                iid,
                {
                    "item_id": iid,
                    "topic": ev.get("topic_id") or "general",
                    "difficulty": ev.get("difficulty") or "Medium",
                    "frequency_percent": 60.0,
                    "confidence": 0.8,
                },
            )
            as_of = ev["ts"]
            feats = build_features_from_records(
                events=u_events,
                item=item_meta,
                as_of=as_of,
                item_embeddings=item_embeddings,
                error_cluster_centroids=centroids,
                context=ev.get("context"),
            )

            sc = float(ev.get("score") if ev.get("score") is not None else 0.0)
            t_s = ev.get("time_s")
            exp_s = ev.get("expected_time_s")
            within_limit = True if (t_s is None or exp_s is None or float(exp_s) <= 0) else (float(t_s) <= float(exp_s) * 1.15)
            label_solved = 1 if (sc >= 0.7 and within_limit) else 0

            t_key = _normalize_topic(ev.get("topic_id") or ev.get("topic"))
            t_list = topic_indices[t_key]
            t_pos = pos_in_topic[idx]
            label_gain: float | None = None
            if t_pos + 1 < len(t_list):
                next_ev = u_events[t_list[t_pos + 1]]
                next_sc = float(next_ev.get("score") if next_ev.get("score") is not None else 0.0)
                hist_indices = t_list[max(0, t_pos - 4) : t_pos + 1]
                prev5 = [
                    float(u_events[j].get("score") if u_events[j].get("score") is not None else 0.0)
                    for j in hist_indices
                ]
                prev5_mean = sum(prev5) / max(1, len(prev5))
                label_gain = round(next_sc - prev5_mean, 6)

            snapshots.append({
                "user_id": uid,
                "item_id": iid,
                "topic_id": _normalize_topic(ev.get("topic_id") or item_meta.get("topic")),
                "as_of": as_of,
                "features": feats,
                "label_solved": label_solved,
                "label_gain": label_gain,
                "propensity": float(ev["propensity"]) if ev.get("propensity") is not None else 1.0,
                "source": source,
            })

    return snapshots
