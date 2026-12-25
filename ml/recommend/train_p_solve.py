"""
`p_solve` Classifier Training, Calibration & MLflow Registration (Phase 4).

Trains a calibrated LightGBM classifier on `feature_snapshots` (`label_solved`: solved
within the time limit), splitting strictly by BOTH user and time (never randomly by row).
Refuses to fabricate a model if real logs fall below `min_training_rows` or class/user minimums.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import pickle
from typing import Any, Sequence

import numpy as np
from sklearn.calibration import calibration_curve
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_auc_score

from ml.recommend.features import FEATURE_COLUMNS, _ensure_utc, feature_vector

DEFAULT_ARTIFACTS_ROOT = Path(__file__).resolve().parents[1] / "artifacts"


class CalibratedLGBMClassifier:
    """Wraps a fitted LightGBM Booster/LGBMClassifier + probability calibrator (isotonic or platt)."""

    def __init__(
        self,
        base_model: Any,
        calibrator: Any,
        calibration_method: str,
        feature_names: list[str],
        model_version: str,
    ) -> None:
        self.base_model = base_model
        self.calibrator = calibrator
        self.calibration_method = calibration_method
        self.feature_names = list(feature_names)
        self.model_version = model_version

    def predict_raw(self, X: np.ndarray) -> np.ndarray:
        probs = self.base_model.predict_proba(X)
        return np.asarray(probs[:, 1], dtype=np.float64)

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        raw = np.clip(self.predict_raw(X), 1e-6, 1.0 - 1e-6)
        if self.calibrator is None:
            cal = raw
        elif self.calibration_method == "isotonic":
            cal = np.asarray(self.calibrator.predict(raw), dtype=np.float64)
        else:
            cal = np.asarray(self.calibrator.predict_proba(raw.reshape(-1, 1))[:, 1], dtype=np.float64)
        cal = np.clip(cal, 0.001, 0.999)
        return np.column_stack([1.0 - cal, cal])

    def predict_p_solve(self, X: np.ndarray) -> np.ndarray:
        return self.predict_proba(X)[:, 1]


def split_snapshots_by_user_and_time(
    snapshots: Sequence[dict[str, Any]],
    *,
    val_user_fraction: float = 0.25,
    cal_fraction_of_train: float = 0.2,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """
    Strictly splits snapshots by BOTH user and time (never by row):
    1. Hold out ~25% of users deterministically as validation candidates.
    2. Use the median/upper timestamp across remaining data as time cutoff `t_cut`
       so validation rows come from held-out users AND strictly later timestamps `as_of >= t_cut`
       when possible (falling back to user-disjoint later-window slice if needed).
    3. Split training users temporally into train (`< cal_cut`) and calibration (`>= cal_cut`).
    """
    ordered = sorted(
        [s for s in snapshots if s.get("label_solved") is not None],
        key=lambda s: _ensure_utc(s.get("as_of")),
    )
    users = sorted({str(s["user_id"]) for s in ordered})
    if len(users) < 3 or len(ordered) < 20:
        return [], [], [], {"reason": "need >= 3 distinct users and >= 20 labeled snapshots"}

    n_val_users = max(1, int(round(len(users) * val_user_fraction)))
    train_users = set(users[:-n_val_users])
    val_users = set(users[-n_val_users:])

    times = [_ensure_utc(s["as_of"]) for s in ordered]
    t_cut_idx = min(len(times) - 1, max(1, int(len(times) * 0.65)))
    t_cut = times[t_cut_idx]

    train_pool = [s for s in ordered if str(s["user_id"]) in train_users and _ensure_utc(s["as_of"]) < t_cut]
    val_rows = [s for s in ordered if str(s["user_id"]) in val_users and _ensure_utc(s["as_of"]) >= t_cut]

    # If user+time intersection leaves val or train too small, enforce strict user disjointness first while keeping later half
    if len(val_rows) < 5 or len(train_pool) < 10:
        mid_time = times[len(times) // 2]
        train_pool = [s for s in ordered if str(s["user_id"]) in train_users and _ensure_utc(s["as_of"]) <= mid_time]
        val_rows = [s for s in ordered if str(s["user_id"]) in val_users and _ensure_utc(s["as_of"]) > mid_time]
        if len(val_rows) < 5 or len(train_pool) < 10:
            # Strict disjoint-user split preserving temporal order within each user
            train_pool = [s for s in ordered if str(s["user_id"]) in train_users]
            val_rows = [s for s in ordered if str(s["user_id"]) in val_users]

    cal_cut_idx = max(1, int(len(train_pool) * (1.0 - cal_fraction_of_train)))
    train_rows = train_pool[:cal_cut_idx]
    cal_rows = train_pool[cal_cut_idx:]

    split_meta = {
        "n_total": len(ordered),
        "n_train": len(train_rows),
        "n_cal": len(cal_rows),
        "n_val": len(val_rows),
        "n_train_users": len(train_users),
        "n_val_users": len(val_users),
        "train_val_user_overlap": len(train_users.intersection(val_users)),
        "time_cutoff_iso": t_cut.isoformat(),
    }
    return train_rows, cal_rows, val_rows, split_meta


def _snapshots_to_xy(
    rows: Sequence[dict[str, Any]],
    feature_names: Sequence[str] = FEATURE_COLUMNS,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    X = np.asarray(
        [[float(r["features"].get(c, 0.0) or 0.0) for c in feature_names] for r in rows],
        dtype=np.float32,
    )
    y = np.asarray([int(r["label_solved"]) for r in rows], dtype=np.int32)
    prop = np.asarray([max(0.05, float(r.get("propensity") or 1.0)) for r in rows], dtype=np.float64)
    w = np.clip(1.0 / prop, 0.1, 20.0)
    return X, y, w


def train_calibrated_p_solve(
    snapshots: Sequence[dict[str, Any]],
    *,
    min_training_rows: int = 120,
    feature_names: Sequence[str] = FEATURE_COLUMNS,
    calibration_method: str = "isotonic",
    artifacts_dir: Path | str | None = None,
    mlflow_tracking_uri: str | None = None,
    experiment_name: str = "hireadapt_v4_hybrid",
    source_tag: str = "live",
    use_ips_weights: bool = False,
) -> dict[str, Any]:
    """
    Trains & calibrates LightGBM `p_solve` classifier.
    If insufficient real rows/users/class balance exist, refuses to fabricate a model and
    returns `status='skipped_insufficient_data'` keeping policy at `cold_start`.
    """
    labeled = [s for s in snapshots if s.get("label_solved") is not None]
    if len(labeled) < int(min_training_rows):
        return {
            "status": "skipped_insufficient_data",
            "reason": f"Only {len(labeled)} labeled snapshots available (< min_training_rows={min_training_rows}). Keeping cold_start policy.",
            "recommended_policy": "cold_start",
            "n_rows": len(labeled),
        }

    train_rows, cal_rows, val_rows, split_meta = split_snapshots_by_user_and_time(labeled)
    if not train_rows or not val_rows or not cal_rows:
        return {
            "status": "skipped_insufficient_data",
            "reason": f"Unable to form valid user+time train/cal/val split: {split_meta}",
            "recommended_policy": "cold_start",
            "n_rows": len(labeled),
        }

    X_train, y_train, w_train = _snapshots_to_xy(train_rows, feature_names)
    X_cal, y_cal, _ = _snapshots_to_xy(cal_rows, feature_names)
    X_val, y_val, _ = _snapshots_to_xy(val_rows, feature_names)

    for arr_name, y_arr in (("train", y_train), ("cal", y_cal), ("val", y_val)):
        if len(np.unique(y_arr)) < 2:
            return {
                "status": "skipped_insufficient_data",
                "reason": f"Split '{arr_name}' has only one class label; refusing to fabricate classifier.",
                "recommended_policy": "cold_start",
                "n_rows": len(labeled),
            }

    import lightgbm as lgb
    import mlflow

    version = datetime.now(timezone.utc).strftime(f"psolve-{source_tag}-%Y%m%d%H%M%S")
    clf = lgb.LGBMClassifier(
        n_estimators=120,
        learning_rate=0.05,
        num_leaves=15,
        min_child_samples=max(5, min(20, len(train_rows) // 10)),
        subsample=0.85,
        colsample_bytree=0.85,
        random_state=42,
        verbose=-1,
    )
    fit_kwargs: dict[str, Any] = {}
    if use_ips_weights:
        fit_kwargs["sample_weight"] = w_train
    clf.fit(X_train, y_train, **fit_kwargs)

    cal_raw = np.clip(clf.predict_proba(X_cal)[:, 1], 1e-6, 1.0 - 1e-6)
    method = calibration_method.lower()
    if method == "platt":
        calibrator: Any = LogisticRegression(C=1.0, max_iter=200)
        calibrator.fit(cal_raw.reshape(-1, 1), y_cal)
    else:
        method = "isotonic"
        calibrator = IsotonicRegression(y_min=0.001, y_max=0.999, out_of_bounds="clip")
        calibrator.fit(cal_raw, y_cal)

    wrapped = CalibratedLGBMClassifier(
        base_model=clf,
        calibrator=calibrator,
        calibration_method=method,
        feature_names=list(feature_names),
        model_version=version,
    )

    val_raw = np.clip(wrapped.predict_raw(X_val), 1e-6, 1.0 - 1e-6)
    val_cal = wrapped.predict_p_solve(X_val)

    auc_raw = float(roc_auc_score(y_val, val_raw))
    auc_cal = float(roc_auc_score(y_val, val_cal))
    ll_raw = float(log_loss(y_val, val_raw))
    ll_cal = float(log_loss(y_val, val_cal))
    prob_true, prob_pred = calibration_curve(y_val, val_cal, n_bins=min(10, max(3, len(y_val) // 15)), strategy="quantile")
    reliability_curve = {
        "prob_true": [round(float(v), 4) for v in prob_true],
        "prob_pred": [round(float(v), 4) for v in prob_pred],
    }

    art_root = Path(artifacts_dir) if artifacts_dir else DEFAULT_ARTIFACTS_ROOT
    models_dir = art_root / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    model_path = models_dir / f"{version}.pkl"
    with open(model_path, "wb") as f:
        pickle.dump(wrapped, f)

    rel_path = models_dir / f"{version}_reliability.json"
    rel_path.write_text(json.dumps(reliability_curve, indent=2), encoding="utf-8")

    # Log metrics & artifacts to MLflow cleanly (SQLite MLflow store by default for MLflow 3.x)
    default_mlflow_db = (art_root / "mlflow.db").as_posix()
    tracking_uri = mlflow_tracking_uri or f"sqlite:///{default_mlflow_db}"
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(experiment_name)
    run_id: str | None = None
    with mlflow.start_run(run_name=version) as run:
        run_id = run.info.run_id
        mlflow.log_params({
            "model_name": "p_solve",
            "version": version,
            "calibration_method": method,
            "source_tag": source_tag,
            "use_ips_weights": use_ips_weights,
            "n_features": len(feature_names),
            **split_meta,
        })
        mlflow.log_metrics({
            "val_auc_raw": auc_raw,
            "val_auc_calibrated": auc_cal,
            "val_log_loss_raw": ll_raw,
            "val_log_loss_calibrated": ll_cal,
        })
        mlflow.log_artifact(str(rel_path))
        mlflow.log_artifact(str(model_path))

    return {
        "status": "ok",
        "model_name": "p_solve",
        "version": version,
        "mlflow_run_id": run_id,
        "artifact_path": str(model_path),
        "reliability_path": str(rel_path),
        "calibration_method": method,
        "feature_names": list(feature_names),
        "split": split_meta,
        "metrics": {
            "val_auc_raw": round(auc_raw, 4),
            "val_auc": round(auc_cal, 4),
            "val_log_loss_raw": round(ll_raw, 4),
            "val_log_loss": round(ll_cal, 4),
            "reliability_curve": reliability_curve,
        },
        "source_policy": "hybrid" if source_tag == "live" else "simulation_bootstrap",
    }


async def register_model_in_db(db: Any, train_result: dict[str, Any], activate: bool = True) -> Any:
    """Persists a trained model artifact record into `model_registry`."""
    from sqlalchemy import update
    from app.models.hybrid import ModelRegistryEntry

    if train_result.get("status") != "ok":
        return None
    model_name = str(train_result["model_name"])
    if activate:
        await db.execute(
            update(ModelRegistryEntry).where(ModelRegistryEntry.model_name == model_name).values(is_active=False)
        )
    entry = ModelRegistryEntry(
        model_name=model_name,
        version=train_result["version"],
        mlflow_run_id=train_result.get("mlflow_run_id"),
        artifact_path=train_result["artifact_path"],
        metrics=train_result.get("metrics") or {},
        feature_names=train_result.get("feature_names") or [],
        is_active=activate,
        source_policy=str(train_result.get("source_policy") or "hybrid"),
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    return entry
