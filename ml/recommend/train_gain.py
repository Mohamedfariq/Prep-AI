"""
`gain` Regressor Training, Clipped IPS Weighting & SHAP Template Reasons (Phase 6).

Trains a LightGBM regressor on `feature_snapshots` (`label_gain = next_attempt_score_in_topic - prev5_mean`)
with clipped inverse-propensity weights (`w = clip(1 / propensity, min_w, max_w)`).
Never calls any LLM: generates human-readable `reasons[]` deterministically or from `shap.TreeExplainer`.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import pickle
from typing import Any, Sequence

import numpy as np

from ml.recommend.features import FEATURE_COLUMNS
from ml.recommend.train_p_solve import DEFAULT_ARTIFACTS_ROOT, split_snapshots_by_user_and_time


class GainRegressorBundle:
    """Wraps LightGBM Regressor + metadata for offline and online serving."""

    def __init__(
        self,
        model: Any,
        feature_names: list[str],
        model_version: str,
    ) -> None:
        self.model = model
        self.feature_names = list(feature_names)
        self.model_version = model_version

    def predict_gain(self, X: np.ndarray) -> np.ndarray:
        return np.asarray(self.model.predict(X), dtype=np.float64)


def train_gain_regressor(
    snapshots: Sequence[dict[str, Any]],
    *,
    min_training_rows: int = 100,
    feature_names: Sequence[str] = FEATURE_COLUMNS,
    ips_clip_min: float = 0.05,
    ips_max_weight: float = 20.0,
    artifacts_dir: Path | str | None = None,
    mlflow_tracking_uri: str | None = None,
    experiment_name: str = "hireadapt_v4_hybrid",
    source_tag: str = "live",
) -> dict[str, Any]:
    """
    Trains LightGBM Regressor predicting `label_gain` with clipped IPS weights.
    Refuses to fabricate if labeled rows fall below `min_training_rows`.
    """
    labeled = [s for s in snapshots if s.get("label_gain") is not None]
    if len(labeled) < int(min_training_rows):
        return {
            "status": "skipped_insufficient_data",
            "reason": f"Only {len(labeled)} gain-labeled snapshots available (< min_training_rows={min_training_rows}). Keeping cold_start fallback (1 - BKT).",
            "recommended_policy": "cold_start",
            "n_rows": len(labeled),
        }

    # Reuse identical user+time split utility
    for_split = [{**s, "label_solved": 1 if float(s["label_gain"]) > 0 else 0} for s in labeled]
    train_rows, cal_rows, val_rows, split_meta = split_snapshots_by_user_and_time(for_split)
    combined_train = train_rows + cal_rows
    if len(combined_train) < 15 or len(val_rows) < 5:
        return {
            "status": "skipped_insufficient_data",
            "reason": f"Unable to form valid user+time split for gain regressor: {split_meta}",
            "recommended_policy": "cold_start",
            "n_rows": len(labeled),
        }

    X_train = np.asarray(
        [[float(r["features"].get(c, 0.0) or 0.0) for c in feature_names] for r in combined_train],
        dtype=np.float32,
    )
    y_train = np.asarray([float(r["label_gain"]) for r in combined_train], dtype=np.float64)
    props = np.asarray([max(float(ips_clip_min), float(r.get("propensity") or 1.0)) for r in combined_train], dtype=np.float64)
    w_train = np.clip(1.0 / props, 0.1, float(ips_max_weight))

    X_val = np.asarray(
        [[float(r["features"].get(c, 0.0) or 0.0) for c in feature_names] for r in val_rows],
        dtype=np.float32,
    )
    y_val = np.asarray([float(r["label_gain"]) for r in val_rows], dtype=np.float64)

    import lightgbm as lgb
    import mlflow

    version = datetime.now(timezone.utc).strftime(f"gain-{source_tag}-%Y%m%d%H%M%S")
    reg = lgb.LGBMRegressor(
        n_estimators=100,
        learning_rate=0.05,
        num_leaves=15,
        min_child_samples=max(5, min(20, len(combined_train) // 10)),
        subsample=0.85,
        colsample_bytree=0.85,
        random_state=42,
        verbose=-1,
    )
    reg.fit(X_train, y_train, sample_weight=w_train)

    preds_val = np.asarray(reg.predict(X_val), dtype=np.float64)
    rmse = float(np.sqrt(np.mean((preds_val - y_val) ** 2)))
    mae = float(np.mean(np.abs(preds_val - y_val)))

    bundle = GainRegressorBundle(
        model=reg,
        feature_names=list(feature_names),
        model_version=version,
    )

    art_root = Path(artifacts_dir) if artifacts_dir else DEFAULT_ARTIFACTS_ROOT
    models_dir = art_root / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    model_path = models_dir / f"{version}.pkl"
    with open(model_path, "wb") as f:
        pickle.dump(bundle, f)

    tracking_uri = mlflow_tracking_uri or f"sqlite:///{(art_root / 'mlflow.db').as_posix()}"
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(experiment_name)
    run_id: str | None = None
    with mlflow.start_run(run_name=version) as run:
        run_id = run.info.run_id
        mlflow.log_params({
            "model_name": "gain",
            "version": version,
            "ips_clip_min": ips_clip_min,
            "ips_max_weight": ips_max_weight,
            "n_train": len(combined_train),
            "n_val": len(val_rows),
        })
        mlflow.log_metrics({"val_rmse": rmse, "val_mae": mae})
        mlflow.log_artifact(str(model_path))

    return {
        "status": "ok",
        "model_name": "gain",
        "version": version,
        "mlflow_run_id": run_id,
        "artifact_path": str(model_path),
        "feature_names": list(feature_names),
        "split": split_meta,
        "metrics": {"val_rmse": round(rmse, 5), "val_mae": round(mae, 5)},
        "source_policy": "hybrid" if source_tag == "live" else "simulation_bootstrap",
    }


def _render_feature_reason_template(feat_name: str, val: float, feat_dict: dict[str, Any]) -> str:
    """Deterministic SHAP/feature -> human-readable explanation template (zero LLM)."""
    if feat_name == "bkt_mastery":
        return f"BKT mastery {round(val * 100)}%"
    if feat_name == "decayed_topic_success":
        return f"14-day decayed topic success {round(val * 100)}%"
    if feat_name == "trend_last5_vs_prev5":
        sign = "+" if val >= 0 else ""
        return f"Recent performance trend {sign}{round(val * 100)}% vs prior 5 attempts"
    if feat_name == "days_since_last_attempt":
        if val >= 300:
            return "Unpracticed topic — build baseline fluency"
        return f"Last practiced {int(round(val))} days ago"
    if feat_name == "time_ratio":
        return f"Solving pace ratio {round(val, 2)}x vs expected time"
    if feat_name.startswith("err_cluster_") or feat_name == "total_error_count":
        cnt = int(round(val)) if val >= 1 else int(round(float(feat_dict.get("total_error_count") or 1)))
        return f"{max(1, cnt)} recent wrong/mistake pattern matches"
    if feat_name == "weakness_emb_sim":
        return "Matches your recent missed-question pattern"
    if feat_name == "target_company_weight":
        return f"Company topic priority {round(val * 100)}%"
    if feat_name == "item_company_freq_conf":
        return f"Frequently reported company problem ({round(val * 100)}% score)"
    if feat_name == "item_difficulty_num":
        diff_label = "Easy" if val <= 1.2 else ("Hard" if val >= 2.6 else "Medium")
        return f"{diff_label} difficulty fits target challenge zone"
    if feat_name == "interview_avg_coverage":
        return f"Interview concept coverage {round(val * 100)}%"
    if feat_name == "interview_missing_concept_count":
        return f"{int(round(val))} interview concept gaps identified"
    clean_label = feat_name.replace("_", " ").capitalize()
    return f"{clean_label}: {round(val, 2)}"


def generate_shap_reasons(
    feat_dicts: Sequence[dict[str, float]],
    *,
    tree_model: Any | None = None,
    feature_names: Sequence[str] = FEATURE_COLUMNS,
    top_k: int = 3,
    is_exploration_flags: Sequence[bool] | None = None,
) -> list[list[str]]:
    """
    Computes top 2–3 SHAP reasons rendered through deterministic templates.
    If `tree_model` is unavailable (e.g. cold_start), selects top informative feature templates cleanly.
    """
    n_rows = len(feat_dicts)
    if n_rows == 0:
        return []

    shap_vals_matrix: np.ndarray | None = None
    if tree_model is not None:
        try:
            import shap

            X = np.asarray(
                [[float(fd.get(c, 0.0) or 0.0) for c in feature_names] for fd in feat_dicts],
                dtype=np.float32,
            )
            explainer = shap.TreeExplainer(tree_model)
            sv = explainer.shap_values(X)
            if isinstance(sv, list):
                sv = sv[-1]
            arr = np.asarray(sv, dtype=np.float64)
            if arr.ndim == 2 and arr.shape == (n_rows, len(feature_names)):
                shap_vals_matrix = arr
        except Exception:
            shap_vals_matrix = None

    all_reasons: list[list[str]] = []
    priority_fallback_cols = [
        "bkt_mastery",
        "target_company_weight",
        "total_error_count",
        "weakness_emb_sim",
        "decayed_topic_success",
        "item_company_freq_conf",
        "days_since_last_attempt",
    ]
    for idx, fd in enumerate(feat_dicts):
        reasons: list[str] = []
        seen_templates: set[str] = set()
        if shap_vals_matrix is not None:
            row_sv = np.abs(shap_vals_matrix[idx])
            ranked_cols = sorted(
                range(len(feature_names)),
                key=lambda j: -float(row_sv[j]),
            )
            for j in ranked_cols:
                cname = feature_names[j]
                # Skip raw opaque emb dims or zero counts when prettier features exist
                if cname.startswith("emb_") or cname == "item_topic_hash":
                    continue
                if cname.startswith("err_cluster_") and float(fd.get(cname, 0.0)) < 0.5:
                    continue
                msg = _render_feature_reason_template(cname, float(fd.get(cname, 0.0)), fd)
                if msg not in seen_templates:
                    seen_templates.add(msg)
                    reasons.append(msg)
                if len(reasons) >= top_k:
                    break

        if len(reasons) < max(2, top_k):
            for cname in priority_fallback_cols:
                if cname == "total_error_count" and float(fd.get(cname, 0.0)) < 1.0:
                    continue
                if cname == "weakness_emb_sim" and float(fd.get(cname, 0.0)) <= 0.05:
                    continue
                msg = _render_feature_reason_template(cname, float(fd.get(cname, 0.0)), fd)
                if msg not in seen_templates:
                    seen_templates.add(msg)
                    reasons.append(msg)
                if len(reasons) >= top_k:
                    break

        if is_exploration_flags and idx < len(is_exploration_flags) and is_exploration_flags[idx]:
            reasons = ["Exploration slot via Thompson sampling", *reasons[: max(1, top_k - 1)]]

        all_reasons.append(reasons[:top_k])

    return all_reasons
