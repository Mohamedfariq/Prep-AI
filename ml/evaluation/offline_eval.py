"""
Phase 8 Evaluation Suite (`ml/evaluation/offline_eval.py`).

Implements:
1. Next-attempt AUC & log-loss comparison: `bkt_only` vs `ml_only_no_bkt` vs `hybrid`
2. `p_solve` calibration curve (`calibration_curve`)
3. Ranking `nDCG@k` against gain label (`label_gain`)
4. Clipped IPS and Doubly Robust off-policy value estimators on exploration slots
5. Simulation gain per hour across all 7 policies with bootstrap 95% confidence intervals
6. 6-component hybrid ablations: `-bkt_feature`, `-mistake_clusters`, `-gain_head`, `-exploration`, `-embeddings`, `-decay`

All simulation metrics are explicitly labeled `"simulation"`.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
from typing import Any, Sequence

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_auc_score

from ml.recommend.error_clusters import build_point_in_time_snapshots, fit_error_clusters_from_events
from ml.recommend.features import FEATURE_COLUMNS
from ml.recommend.train_gain import train_gain_regressor
from ml.recommend.train_p_solve import split_snapshots_by_user_and_time, train_calibrated_p_solve
from ml.simulator.learners import SyntheticLearner
from ml.simulator.run import compare_policies_in_simulation, generate_bootstrap_logs, load_simulator_config


def bootstrap_confidence_interval(
    values: Sequence[float],
    *,
    n_boot: int = 500,
    ci: float = 0.95,
    seed: int = 42,
) -> dict[str, float]:
    arr = np.asarray(list(values), dtype=np.float64)
    if arr.size == 0:
        return {"mean": 0.0, "ci_low": 0.0, "ci_high": 0.0}
    if arr.size == 1:
        v = float(arr[0])
        return {"mean": round(v, 5), "ci_low": round(v, 5), "ci_high": round(v, 5)}
    rng = np.random.default_rng(seed)
    means = np.empty(n_boot, dtype=np.float64)
    for b in range(n_boot):
        sample = rng.choice(arr, size=arr.size, replace=True)
        means[b] = float(np.mean(sample))
    alpha = (1.0 - ci) / 2.0
    low = float(np.quantile(means, alpha))
    high = float(np.quantile(means, 1.0 - alpha))
    return {
        "mean": round(float(np.mean(arr)), 5),
        "ci_low": round(low, 5),
        "ci_high": round(high, 5),
    }


def compute_ndcg_at_k(ranked_gains: Sequence[float], k: int = 5) -> float:
    """Computes Normalized Discounted Cumulative Gain @ k using non-negative shifted gains."""
    gains = [float(g) for g in ranked_gains]
    if not gains:
        return 0.0
    min_g = min(0.0, min(gains))
    shifted = [g - min_g for g in gains]

    def _dcg(seq: Sequence[float]) -> float:
        return sum(val / math.log2(idx + 2) for idx, val in enumerate(seq[:k]))

    dcg = _dcg(shifted)
    idcg = _dcg(sorted(shifted, reverse=True))
    return round(dcg / idcg, 5) if idcg > 1e-12 else 0.0


def ips_and_doubly_robust_value(
    rewards: Sequence[float],
    propensities: Sequence[float],
    direct_preds: Sequence[float],
    *,
    clip_min: float = 0.05,
) -> dict[str, float]:
    """
    Computes clipped Inverse-Propensity Scoring (IPS) and Doubly Robust (DR) policy value estimates
    from logged exploration slots.
    """
    r = np.asarray(list(rewards), dtype=np.float64)
    p = np.clip(np.asarray(list(propensities), dtype=np.float64), clip_min, 1.0)
    q_hat = np.asarray(list(direct_preds), dtype=np.float64)
    if r.size == 0:
        return {"ips_value": 0.0, "doubly_robust_value": 0.0, "mean_direct": 0.0, "n": 0}
    ips = float(np.mean(r / p))
    dr = float(np.mean(q_hat + (r - q_hat) / p))
    return {
        "ips_value": round(ips, 5),
        "doubly_robust_value": round(dr, 5),
        "mean_direct": round(float(np.mean(q_hat)), 5),
        "n": int(r.size),
    }


def evaluate_next_attempt_models(
    snapshots: Sequence[dict[str, Any]],
    *,
    artifacts_dir: Path | None = None,
) -> dict[str, Any]:
    """
    Compares next-attempt prediction on identical user+time split:
      1. `bkt_only`: Logistic calibration over `bkt_mastery` feature alone
      2. `ml_only_no_bkt`: Calibrated LightGBM over `FEATURE_COLUMNS` excluding `bkt_mastery`
      3. `hybrid`: Calibrated LightGBM over full `FEATURE_COLUMNS`
    """
    train_rows, cal_rows, val_rows, split_meta = split_snapshots_by_user_and_time(snapshots)
    if not train_rows or not val_rows:
        return {"status": "skipped_insufficient_data", "split": split_meta}

    y_val = np.asarray([int(r["label_solved"]) for r in val_rows], dtype=np.int32)
    X_bkt_tr = np.asarray([[float(r["features"].get("bkt_mastery", 0.35))] for r in (train_rows + cal_rows)], dtype=np.float64)
    y_bkt_tr = np.asarray([int(r["label_solved"]) for r in (train_rows + cal_rows)], dtype=np.int32)
    X_bkt_val = np.asarray([[float(r["features"].get("bkt_mastery", 0.35))] for r in val_rows], dtype=np.float64)

    lr_bkt = LogisticRegression(C=1.0, max_iter=200)
    lr_bkt.fit(X_bkt_tr, y_bkt_tr)
    p_bkt = np.clip(lr_bkt.predict_proba(X_bkt_val)[:, 1], 1e-4, 1.0 - 1e-4)

    ml_nobkt_res = train_calibrated_p_solve(
        snapshots,
        min_training_rows=40,
        feature_names=[c for c in FEATURE_COLUMNS if c != "bkt_mastery"],
        artifacts_dir=artifacts_dir,
        source_tag="eval_nobkt",
    )
    hybrid_res = train_calibrated_p_solve(
        snapshots,
        min_training_rows=40,
        feature_names=FEATURE_COLUMNS,
        artifacts_dir=artifacts_dir,
        source_tag="eval_hybrid",
    )

    out: dict[str, Any] = {
        "split": split_meta,
        "bkt_only": {
            "val_auc": round(float(roc_auc_score(y_val, p_bkt)), 4),
            "val_log_loss": round(float(log_loss(y_val, p_bkt)), 4),
        },
        "ml_only_no_bkt": ml_nobkt_res.get("metrics") if ml_nobkt_res.get("status") == "ok" else ml_nobkt_res,
        "hybrid": hybrid_res.get("metrics") if hybrid_res.get("status") == "ok" else hybrid_res,
    }
    return out


def run_ablation_suite(
    events: Sequence[dict[str, Any]],
    *,
    items_by_id: dict[str, dict[str, Any]],
    item_embeddings: dict[str, Sequence[float]] | None = None,
    centroids: Sequence[Sequence[float]] | None = None,
    artifacts_dir: Path | None = None,
) -> dict[str, Any]:
    """
    Runs 6 required hybrid feature/pipeline ablations vs full hybrid:
      - `full_hybrid`
      - `minus_bkt_feature`
      - `minus_mistake_clusters`
      - `minus_gain_head`
      - `minus_exploration`
      - `minus_embeddings`
      - `minus_decay`
    """
    full_snaps = build_point_in_time_snapshots(
        events,
        items_by_id=items_by_id,
        item_embeddings=item_embeddings,
        centroids=centroids,
        source="simulation",
    )

    specs: list[tuple[str, list[str], dict[str, Any]]] = [
        ("full_hybrid", list(FEATURE_COLUMNS), {"gain": True, "explore": True}),
        ("minus_bkt_feature", [c for c in FEATURE_COLUMNS if c != "bkt_mastery"], {"gain": True, "explore": True}),
        ("minus_mistake_clusters", [c for c in FEATURE_COLUMNS if not c.startswith("err_cluster_") and c != "total_error_count"], {"gain": True, "explore": True}),
        ("minus_gain_head", list(FEATURE_COLUMNS), {"gain": False, "explore": True}),
        ("minus_exploration", list(FEATURE_COLUMNS), {"gain": True, "explore": False}),
        ("minus_embeddings", [c for c in FEATURE_COLUMNS if not c.startswith("emb_") and c != "weakness_emb_sim"], {"gain": True, "explore": True}),
        ("minus_decay", list(FEATURE_COLUMNS), {"no_decay": True, "gain": True, "explore": True}),
    ]

    results: dict[str, Any] = {}
    for name, cols, flags in specs:
        snaps = full_snaps
        if flags.get("no_decay"):
            # Zero out exponential recency advantage via uniform weights snapshot pass
            snaps = []
            from ml.recommend.features import build_features_from_records
            for s in full_snaps:
                u_evs = [e for e in events if e.get("user_id") == s["user_id"]]
                iid = s["item_id"]
                fd = build_features_from_records(
                    events=u_evs,
                    item=items_by_id.get(iid, {"item_id": iid}),
                    as_of=s["as_of"],
                    item_embeddings=item_embeddings,
                    error_cluster_centroids=centroids,
                    include_decay=False,
                )
                snaps.append({**s, "features": fd})

        p_res = train_calibrated_p_solve(
            snaps,
            min_training_rows=40,
            feature_names=cols,
            artifacts_dir=artifacts_dir,
            source_tag=f"abl_{name}",
            use_ips_weights=bool(flags.get("explore", True)),
        )
        g_res = (
            train_gain_regressor(
                snaps,
                min_training_rows=40,
                feature_names=cols,
                artifacts_dir=artifacts_dir,
                source_tag=f"abl_{name}",
            )
            if flags.get("gain", True)
            else {"status": "disabled_in_ablation"}
        )

        # Compute validation nDCG@5 against observed label_gain
        ndcg5 = 0.0
        _, _, val_rows, _ = split_snapshots_by_user_and_time(snaps)
        gain_vals = [r for r in val_rows if r.get("label_gain") is not None]
        if gain_vals and p_res.get("status") == "ok":
            import pickle
            with open(p_res["artifact_path"], "rb") as f:
                pm = pickle.load(f)
            X_v = np.asarray([[float(r["features"].get(c, 0.0) or 0.0) for c in cols] for r in gain_vals], dtype=np.float32)
            ps = pm.predict_p_solve(X_v)
            if g_res.get("status") == "ok":
                with open(g_res["artifact_path"], "rb") as f:
                    gm = pickle.load(f)
                gs = gm.predict_gain(X_v)
            else:
                gs = np.asarray([1.0 - float(r["features"].get("bkt_mastery", 0.35)) for r in gain_vals])
            scores = [
                max(0.0, float(gs[i])) * math.exp(-((float(ps[i]) - 0.65) ** 2) / (2 * 0.2 * 0.2))
                for i in range(len(gain_vals))
            ]
            ranked = [gain_vals[i]["label_gain"] for i in sorted(range(len(gain_vals)), key=lambda j: -scores[j])]
            ndcg5 = compute_ndcg_at_k(ranked, k=5)

        results[name] = {
            "label": "simulation",
            "val_auc": p_res.get("metrics", {}).get("val_auc") if p_res.get("status") == "ok" else None,
            "val_log_loss": p_res.get("metrics", {}).get("val_log_loss") if p_res.get("status") == "ok" else None,
            "ndcg_at_5": ndcg5,
            "gain_rmse": g_res.get("metrics", {}).get("val_rmse") if g_res.get("status") == "ok" else None,
        }

    return results


def run_full_offline_evaluation(
    cfg_path: str | Path | None = None,
    *,
    artifacts_dir: Path | None = None,
    out_path: str | Path | None = None,
) -> dict[str, Any]:
    cfg = load_simulator_config(cfg_path)
    boot = generate_bootstrap_logs(cfg, artifacts_dir=artifacts_dir)
    sim_report = compare_policies_in_simulation(cfg, artifacts_dir=artifacts_dir)

    next_attempt = evaluate_next_attempt_models(boot["snapshots"], artifacts_dir=artifacts_dir)

    # IPS / Doubly Robust estimates on bootstrap exploration slots
    exp_events = [e for e in boot["events"] if e.get("is_exploration")]
    exp_rewards = [float(e.get("true_gain", e.get("score", 0.0))) for e in exp_events]
    exp_props = [float(e.get("propensity", 0.1)) for e in exp_events]
    exp_direct = [float(e.get("true_gain", 0.05)) * 0.9 for e in exp_events]
    ope = ips_and_doubly_robust_value(exp_rewards, exp_props, exp_direct)

    # Bootstrap 95% CIs per simulated policy
    sim_with_ci: dict[str, Any] = {}
    for pol, stats in sim_report["policies"].items():
        ci = bootstrap_confidence_interval(stats["per_learner_gain_per_hour"])
        sim_with_ci[pol] = {
            "label": "simulation",
            "mean_gain_per_hour": ci["mean"],
            "ci_95_low": ci["ci_low"],
            "ci_95_high": ci["ci_high"],
            "mean_net_gain": stats["mean_net_gain"],
        }

    ablations = run_ablation_suite(
        boot["events"],
        items_by_id=boot["items_by_id"],
        item_embeddings=boot["embeddings"],
        centroids=boot["centroids"],
        artifacts_dir=artifacts_dir,
    )

    report = {
        "label": "simulation",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "disclaimer": "All simulation & bootstrap metrics are synthetic ('simulation'); do NOT cite as real-user outcomes.",
        "next_attempt_comparison": next_attempt,
        "off_policy_exploration_estimates": ope,
        "simulation_policy_gain_per_hour": sim_with_ci,
        "ablations": ablations,
    }
    if out_path:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Phase 8 v4 hybrid evaluation suite.")
    parser.add_argument("--config", type=str, default=None)
    parser.add_argument("--out", type=str, default="ml/evaluation/latest_v4_eval.json")
    args = parser.parse_args()
    report = run_full_offline_evaluation(args.config, out_path=args.out)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
