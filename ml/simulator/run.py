"""
Simulation Runner & Policy Benchmark (Phase 5).

Loads fixed YAML config (`ml/simulator/configs/hybrid_v4.yaml`), generates bootstrap logs
to test the offline ML training pipeline end to end, and evaluates policies on simulated
readiness gain per study hour. All outputs are strictly labeled `"simulation"`.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from ml.recommend.error_clusters import build_point_in_time_snapshots, fit_error_clusters_from_events
from ml.recommend.features import FEATURE_COLUMNS, build_features_from_records
from ml.recommend.train_p_solve import train_calibrated_p_solve
from ml.simulator.learners import SyntheticLearner, _sigmoid, build_synthetic_catalog

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "configs" / "hybrid_v4.yaml"


def load_simulator_config(path: str | Path | None = None) -> dict[str, Any]:
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    with open(cfg_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def generate_bootstrap_logs(cfg: dict[str, Any], artifacts_dir: Path | None = None) -> dict[str, Any]:
    """
    Runs a mixed exploration/baseline synthetic cohort to produce realistic propensity-logged
    bootstrap `AttemptEvent` logs and leak-free `feature_snapshots`, then trains `p_solve` models.
    """
    seed = int(cfg.get("seed", 20261222))
    rng = np.random.default_rng(seed)
    items, embeddings = build_synthetic_catalog(cfg, rng)
    items_by_id = {it["item_id"]: it for it in items}
    topics = cfg.get("topics") or []
    lcfg = cfg.get("learners") or {}
    n_learners = int(lcfg.get("n_bootstrap_learners", 40))
    steps = int(lcfg.get("steps_per_learner", 30))
    t0 = datetime(2026, 1, 1, 9, 0, 0, tzinfo=timezone.utc)

    all_events: list[dict[str, Any]] = []
    for u_i in range(n_learners):
        uid = f"sim-boot-{u_i}"
        learner = SyntheticLearner.create(uid, cfg, t0, rng)
        now_ts = t0
        for s_i in range(steps):
            now_ts = now_ts + timedelta(days=float(rng.uniform(0.25, 2.0)))
            unseen = [it for it in items if it["item_id"] not in learner.seen_items] or items
            # 30% uniform random exploration, 70% weak-topic tilted so propensities vary cleanly
            if rng.random() < 0.30:
                chosen = unseen[int(rng.integers(0, len(unseen)))]
                propensity = 1.0 / len(unseen)
                is_exp = True
            else:
                weights = np.array([
                    max(0.05, (1.0 - learner.bkt_est[it["topic_id"]]) * it["company_topic_weight"])
                    for it in unseen
                ])
                probs = weights / weights.sum()
                c_idx = int(rng.choice(len(unseen), p=probs))
                chosen = unseen[c_idx]
                propensity = float(0.30 / len(unseen) + 0.70 * probs[c_idx])
                is_exp = False
            ev = learner.step(chosen, now_ts, rng, propensity=propensity, is_exploration=is_exp)
            all_events.append(ev)

    ec_fit = fit_error_clusters_from_events(all_events, n_clusters=6)
    centroids = [c["centroid"] for c in ec_fit.get("clusters", [])] if ec_fit.get("status") == "ok" else None
    snapshots = build_point_in_time_snapshots(
        all_events,
        items_by_id=items_by_id,
        item_embeddings=embeddings,
        centroids=centroids,
        source="simulation",
    )

    p_solve_full = train_calibrated_p_solve(
        snapshots,
        min_training_rows=80,
        feature_names=FEATURE_COLUMNS,
        artifacts_dir=artifacts_dir,
        source_tag="sim_full",
        use_ips_weights=True,
    )
    no_bkt_cols = [c for c in FEATURE_COLUMNS if c != "bkt_mastery"]
    p_solve_no_bkt = train_calibrated_p_solve(
        snapshots,
        min_training_rows=80,
        feature_names=no_bkt_cols,
        artifacts_dir=artifacts_dir,
        source_tag="sim_nobkt",
        use_ips_weights=True,
    )

    return {
        "label": "simulation",
        "n_events": len(all_events),
        "n_snapshots": len(snapshots),
        "items": items,
        "items_by_id": items_by_id,
        "embeddings": embeddings,
        "centroids": centroids,
        "events": all_events,
        "snapshots": snapshots,
        "p_solve_full": p_solve_full,
        "p_solve_no_bkt": p_solve_no_bkt,
    }


def _select_item_for_policy(
    policy: str,
    learner: SyntheticLearner,
    candidates: list[dict[str, Any]],
    now_ts: datetime,
    rng: np.random.Generator,
    *,
    embeddings: dict[str, list[float]],
    centroids: list[list[float]] | None,
    model_full: Any,
    model_nobkt: Any,
    cfg: dict[str, Any],
) -> dict[str, Any]:
    if policy == "random":
        return candidates[int(rng.integers(0, len(candidates)))]

    if policy == "weakest_topic_first":
        return max(
            candidates,
            key=lambda it: (1.0 - learner.bkt_est[it["topic_id"]], -{"Easy": 1, "Medium": 2, "Hard": 3}[it["difficulty"]]),
        )

    if policy == "company_frequency_first":
        return max(
            candidates,
            key=lambda it: (it["company_topic_weight"] * (it["frequency_percent"] / 100.0) * it["confidence"]),
        )

    if policy == "difficulty_ladder":
        def _ladder_score(it: dict[str, Any]) -> float:
            bkt = learner.bkt_est[it["topic_id"]]
            target_d = 1 if bkt < 0.45 else (2 if bkt < 0.72 else 3)
            d = {"Easy": 1, "Medium": 2, "Hard": 3}[it["difficulty"]]
            return -abs(d - target_d) + 0.1 * it["company_topic_weight"]

        return max(candidates, key=_ladder_score)

    if policy == "bkt_linear_baseline":
        return max(
            candidates,
            key=lambda it: (
                0.35 * it["company_topic_weight"]
                + 0.35 * (1.0 - learner.bkt_est[it["topic_id"]])
                + 0.15 * (it["frequency_percent"] / 100.0)
                + 0.15 * (1.0 - abs(learner.bkt_est[it["topic_id"]] - {"Easy": 0.3, "Medium": 0.55, "Hard": 0.8}[it["difficulty"]]))
            ),
        )

    # ML rankers (`ml_without_bkt` or `hybrid_ranker`)
    scfg = cfg.get("scoring") or {}
    p_target = float(scfg.get("p_solve_target", 0.65))
    p_sigma = float(scfg.get("p_solve_sigma", 0.20))
    use_bkt = policy == "hybrid_ranker"
    model_obj = model_full if use_bkt else model_nobkt
    feat_cols = model_obj.feature_names if model_obj is not None else FEATURE_COLUMNS

    feats_list = [
        build_features_from_records(
            events=learner.events,
            item=it,
            as_of=now_ts,
            item_embeddings=embeddings,
            error_cluster_centroids=centroids,
            include_bkt=use_bkt,
        )
        for it in candidates
    ]
    if model_obj is not None:
        X = np.asarray([[float(fd.get(c, 0.0) or 0.0) for c in feat_cols] for fd in feats_list], dtype=np.float32)
        p_solves = model_obj.predict_p_solve(X)
    else:
        p_solves = np.array([
            _sigmoid(4.0 * (learner.bkt_est[it["topic_id"]] - {"Easy": 0.3, "Medium": 0.55, "Hard": 0.8}[it["difficulty"]]))
            for it in candidates
        ])

    best_it = candidates[0]
    best_score = -1.0
    for idx, it in enumerate(candidates):
        p_s = float(p_solves[idx])
        bkt = learner.bkt_est[it["topic_id"]] if use_bkt else float(feats_list[idx]["decayed_topic_success"])
        gain_est = max(0.01, 1.0 - bkt)
        zpd = math.exp(-((p_s - p_target) ** 2) / (2.0 * p_sigma * p_sigma))
        score = (it["company_topic_weight"] * gain_est * zpd) / max(5.0, float(it["expected_minutes"]))
        if score > best_score:
            best_score = score
            best_it = it
    return best_it


def compare_policies_in_simulation(
    cfg: dict[str, Any] | None = None,
    *,
    artifacts_dir: Path | None = None,
) -> dict[str, Any]:
    """
    Runs every policy in `cfg['policies']` on identical initial synthetic learners (paired seeds)
    and computes readiness gain per hour. Strictly labeled `"simulation"`.
    """
    import pickle

    cfg = cfg or load_simulator_config()
    boot = generate_bootstrap_logs(cfg, artifacts_dir=artifacts_dir)
    model_full = None
    model_nobkt = None
    if boot["p_solve_full"].get("status") == "ok":
        with open(boot["p_solve_full"]["artifact_path"], "rb") as f:
            model_full = pickle.load(f)
    if boot["p_solve_no_bkt"].get("status") == "ok":
        with open(boot["p_solve_no_bkt"]["artifact_path"], "rb") as f:
            model_nobkt = pickle.load(f)

    seed = int(cfg.get("seed", 20261222)) + 1000
    items = boot["items"]
    embeddings = boot["embeddings"]
    centroids = boot["centroids"]
    topics = cfg.get("topics") or []
    lcfg = cfg.get("learners") or {}
    n_eval = int(lcfg.get("n_eval_learners", 30))
    steps = int(lcfg.get("steps_per_learner", 30))
    policies = list(cfg.get("policies") or ["random", "bkt_linear_baseline", "hybrid_ranker"])
    t0 = datetime(2026, 4, 1, 9, 0, 0, tzinfo=timezone.utc)

    policy_results: dict[str, dict[str, Any]] = {}
    for pol in policies:
        rng_pol = np.random.default_rng(seed)  # identical learner cohort across all policies
        learner_gph: list[float] = []
        total_gains: list[float] = []
        total_hours_list: list[float] = []

        for u_i in range(n_eval):
            learner = SyntheticLearner.create(f"eval-{u_i}", cfg, t0, rng_pol)
            now_ts = t0
            for _ in range(steps):
                now_ts = now_ts + timedelta(days=float(rng_pol.uniform(0.25, 1.5)))
                candidates = [it for it in items if it["item_id"] not in learner.seen_items] or items
                chosen = _select_item_for_policy(
                    pol,
                    learner,
                    candidates,
                    now_ts,
                    rng_pol,
                    embeddings=embeddings,
                    centroids=centroids,
                    model_full=model_full,
                    model_nobkt=model_nobkt,
                    cfg=cfg,
                )
                learner.step(chosen, now_ts, rng_pol)

            end_prof = learner.current_weighted_proficiency(topics, now_ts)
            net_gain = end_prof - learner.initial_weighted_prof
            study_hours = max(0.25, sum(float(e["time_s"]) for e in learner.events) / 3600.0)
            learner_gph.append(net_gain / study_hours)
            total_gains.append(net_gain)
            total_hours_list.append(study_hours)

        policy_results[pol] = {
            "label": "simulation",
            "n_learners": n_eval,
            "mean_gain_per_hour": round(float(np.mean(learner_gph)), 5),
            "std_gain_per_hour": round(float(np.std(learner_gph)), 5),
            "mean_net_gain": round(float(np.mean(total_gains)), 5),
            "mean_hours": round(float(np.mean(total_hours_list)), 3),
            "per_learner_gain_per_hour": [round(float(x), 6) for x in learner_gph],
        }

    return {
        "label": "simulation",
        "disclaimer": "Synthetic learner simulation outputs only; NOT evidence of real-user outcomes.",
        "config_seed": int(cfg.get("seed", 20261222)),
        "bootstrap": {
            "n_events": boot["n_events"],
            "n_snapshots": boot["n_snapshots"],
            "p_solve_full_metrics": (boot["p_solve_full"].get("metrics") if boot["p_solve_full"].get("status") == "ok" else None),
            "p_solve_no_bkt_metrics": (boot["p_solve_no_bkt"].get("metrics") if boot["p_solve_no_bkt"].get("status") == "ok" else None),
        },
        "policies": policy_results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run v4 hybrid simulation benchmark.")
    parser.add_argument("--config", type=str, default=str(DEFAULT_CONFIG_PATH))
    parser.add_argument("--out", type=str, default="")
    args = parser.parse_args()
    cfg = load_simulator_config(args.config)
    report = compare_policies_in_simulation(cfg)
    payload = json.dumps({k: v for k, v in report.items()}, indent=2)
    if args.out:
        Path(args.out).write_text(payload, encoding="utf-8")
    print(payload)


if __name__ == "__main__":
    main()
