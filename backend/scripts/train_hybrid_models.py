"""
One-Command Offline Training CLI for v4 Hybrid Models (`error_clusters`, `p_solve`, `gain`).
Reads real PostgreSQL `attempt_events`, `questions`, and `interview_messages`, materializes
point-in-time `feature_snapshots`, clusters error patterns with k-means, and trains
LightGBM `p_solve` and `gain` models strictly on user+time splits.

Never fabricates a model: if data volume, distinct users, or label class balance in any split
is insufficient, prints the skip reason and preserves `cold_start` fallback.
"""

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select

import app.models  # noqa: F401
import app.services.hybrid  # noqa: F401 - ensures `ml` is importable
from app.database.postgres import AsyncSessionLocal
from app.models.hybrid import AttemptEvent, ErrorCluster, FeatureSnapshot
from app.models.interview import InterviewMessage, TechnicalInterview
from app.models.question import Question
from app.services.personalization.config_loader import load_personalization_config
from ml.recommend.error_clusters import build_point_in_time_snapshots, refresh_error_clusters_in_db
from ml.recommend.train_gain import train_gain_regressor
from ml.recommend.train_p_solve import register_model_in_db, train_calibrated_p_solve


async def run_live_training(*, min_rows_override: int | None = None) -> dict[str, Any]:
    cfg = load_personalization_config()
    hcfg = cfg.get("hybrid") or {}
    n_clusters = int(hcfg.get("n_error_clusters", 6))
    min_rows = int(min_rows_override if min_rows_override is not None else hcfg.get("min_training_rows", 120))
    ips_clip_min = float(hcfg.get("ips_clip_min", 0.05))
    artifacts_dir = Path(__file__).resolve().parents[2] / "ml" / "artifacts"

    async with AsyncSessionLocal() as db:
        # 1. Fit & store k-means error clusters from live attempt_events
        ec_result = await refresh_error_clusters_in_db(db, n_clusters=n_clusters)
        ec_rows = (await db.execute(select(ErrorCluster).order_by(ErrorCluster.cluster_index.asc()))).scalars().all()
        centroids = [c.centroid for c in ec_rows if c.centroid]

        # 2. Load real events, questions & embeddings
        ev_rows = (await db.execute(select(AttemptEvent).order_by(AttemptEvent.ts.asc()))).scalars().all()
        events_dicts = [
            {
                "user_id": r.user_id,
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
                "propensity": 1.0,
            }
            for r in ev_rows
        ]

        q_rows = (await db.execute(select(Question))).scalars().all()
        items_by_id: dict[str, dict[str, Any]] = {}
        emb_map: dict[str, list[float]] = {}
        for q in q_rows:
            meta = {
                "item_id": q.id,
                "question_id": q.question_id,
                "topics": list(q.topics or []),
                "topic": q.topics[0] if q.topics else "general",
                "difficulty": q.difficulty,
                "frequency_percent": q.frequency_percent,
                "confidence": q.confidence,
                "embedding": q.embedding,
            }
            items_by_id[q.id] = meta
            items_by_id[q.question_id] = meta
            if q.embedding is not None:
                emb_map[q.id] = q.embedding
                emb_map[q.question_id] = q.embedding

        # 3. Build & store leak-free point-in-time snapshots
        snapshots = build_point_in_time_snapshots(
            events_dicts,
            items_by_id=items_by_id,
            item_embeddings=emb_map,
            centroids=centroids or None,
            source="live",
        )

        # Persist fresh snapshot table cleanly
        await db.execute(delete(FeatureSnapshot).where(FeatureSnapshot.source == "live"))
        for snap in snapshots:
            db.add(
                FeatureSnapshot(
                    user_id=snap["user_id"],
                    item_id=snap["item_id"],
                    topic_id=snap["topic_id"],
                    as_of=snap["as_of"],
                    features=snap["features"],
                    label_solved=snap["label_solved"],
                    label_gain=snap["label_gain"],
                    propensity=snap["propensity"],
                    source="live",
                )
            )
        await db.commit()

        distinct_users = sorted({str(e["user_id"]) for e in events_dicts})
        gain_labeled = [s for s in snapshots if s.get("label_gain") is not None]

        # 4. Attempt p_solve training (strict user+time split, zero fabrication)
        p_res = train_calibrated_p_solve(
            snapshots,
            min_training_rows=min_rows,
            artifacts_dir=artifacts_dir,
            source_tag="live",
        )
        if p_res.get("status") == "ok":
            await register_model_in_db(db, p_res, activate=True)

        # 5. Attempt gain regressor training
        g_res = train_gain_regressor(
            snapshots,
            min_training_rows=min(min_rows, 100),
            ips_clip_min=ips_clip_min,
            artifacts_dir=artifacts_dir,
            source_tag="live",
        )
        if g_res.get("status") == "ok":
            await register_model_in_db(db, g_res, activate=True)

        return {
            "live_events": len(events_dicts),
            "distinct_users": len(distinct_users),
            "snapshots_written": len(snapshots),
            "gain_labeled_snapshots": len(gain_labeled),
            "error_clusters": {
                "status": ec_result.get("status"),
                "n_error_events": ec_result.get("n_error_events"),
                "clusters_created": len(ec_result.get("clusters") or []),
            },
            "p_solve_training": p_res,
            "gain_training": g_res,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Train hybrid models on live PostgreSQL attempt_events.")
    parser.add_argument("--min-rows", type=int, default=None, help="Override min_training_rows threshold cleanly.")
    args = parser.parse_args()
    res = asyncio.run(run_live_training(min_rows_override=args.min_rows))
    print(json.dumps(res, indent=2, default=str))


if __name__ == "__main__":
    main()
