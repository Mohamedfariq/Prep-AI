"""
Synthetic Learner Environment (Phase 5).
Every result generated here is synthetic and strictly labeled `"simulation"`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import math
from typing import Any, Sequence

import numpy as np

from ml.recommend.features import _bkt_step


def _sigmoid(x: float) -> float:
    x = max(-20.0, min(20.0, float(x)))
    return 1.0 / (1.0 + math.exp(-x))


def build_synthetic_catalog(cfg: dict[str, Any], rng: np.random.Generator) -> tuple[list[dict[str, Any]], dict[str, list[float]]]:
    topics = cfg.get("topics") or []
    cat_cfg = cfg.get("catalog") or {}
    per_topic = int(cat_cfg.get("items_per_topic", 10))
    emb_dim = int(cat_cfg.get("embedding_dim", 384))

    items: list[dict[str, Any]] = []
    embeddings: dict[str, list[float]] = {}
    difficulties = ["Easy", "Medium", "Hard"]
    diff_exp_min = {"Easy": 15.0, "Medium": 30.0, "Hard": 45.0}

    for t_idx, t_info in enumerate(topics):
        tid = str(t_info["id"])
        c_weight = float(t_info["company_weight"])
        # Orthogonal-ish topic base vector + small noise
        base_vec = np.zeros(emb_dim, dtype=np.float64)
        block = max(4, emb_dim // max(1, len(topics)))
        start = (t_idx * block) % emb_dim
        end = min(emb_dim, start + block)
        base_vec[start:end] = 1.0

        for i in range(per_topic):
            diff = difficulties[min(2, i // max(1, per_topic // 3))]
            iid = f"sim-{tid}-{i}"
            noise = rng.normal(0.0, 0.12, size=emb_dim)
            vec = base_vec + noise
            norm = float(np.linalg.norm(vec))
            if norm > 1e-12:
                vec = vec / norm
            emb_list = [round(float(v), 6) for v in vec]
            embeddings[iid] = emb_list
            items.append({
                "item_id": iid,
                "question_id": iid,
                "topic": tid,
                "topic_id": tid,
                "topics": [tid],
                "difficulty": diff,
                "expected_minutes": diff_exp_min[diff],
                "expected_time_s": diff_exp_min[diff] * 60.0,
                "frequency_percent": round(float(rng.uniform(35.0, 95.0)), 2),
                "confidence": round(float(rng.uniform(0.65, 0.98)), 3),
                "company_topic_weight": c_weight,
                "embedding": emb_list,
            })
    return items, embeddings


@dataclass
class SyntheticLearner:
    """Simulated learner with per-topic true proficiency, learning w/ diminishing returns, forgetting, slip, guess, and noisy time."""

    user_id: str
    true_prof: dict[str, float]
    bkt_est: dict[str, float]
    topic_attempts: dict[str, int]
    last_practiced: dict[str, datetime]
    learning_rate: float
    diminishing_power: float
    forgetting_half_life_days: float
    slip: float
    guess: float
    time_sigma: float
    seen_items: set[str] = field(default_factory=set)
    events: list[dict[str, Any]] = field(default_factory=list)
    initial_weighted_prof: float = 0.0

    @classmethod
    def create(cls, user_id: str, cfg: dict[str, Any], start_ts: datetime, rng: np.random.Generator) -> "SyntheticLearner":
        topics = cfg.get("topics") or []
        lcfg = cfg.get("learners") or {}
        true_prof: dict[str, float] = {}
        bkt_est: dict[str, float] = {}
        topic_attempts: dict[str, int] = {}
        last_practiced: dict[str, datetime] = {}

        base_skill = float(rng.uniform(0.20, 0.65))
        weighted_sum = 0.0
        for t in topics:
            tid = str(t["id"])
            p = float(np.clip(base_skill + rng.normal(0.0, 0.12), 0.10, 0.78))
            true_prof[tid] = p
            bkt_est[tid] = 0.35
            topic_attempts[tid] = 0
            last_practiced[tid] = start_ts
            weighted_sum += float(t["company_weight"]) * p

        return cls(
            user_id=user_id,
            true_prof=true_prof,
            bkt_est=bkt_est,
            topic_attempts=topic_attempts,
            last_practiced=last_practiced,
            learning_rate=float(lcfg.get("learning_rate", 0.16)),
            diminishing_power=float(lcfg.get("diminishing_returns_power", 0.40)),
            forgetting_half_life_days=float(lcfg.get("forgetting_half_life_days", 21.0)),
            slip=float(lcfg.get("slip", 0.08)),
            guess=float(lcfg.get("guess", 0.18)),
            time_sigma=float(lcfg.get("time_lognormal_sigma", 0.30)),
            initial_weighted_prof=weighted_sum,
        )

    def current_weighted_proficiency(self, topics: Sequence[dict[str, Any]], as_of: datetime) -> float:
        total = 0.0
        for t in topics:
            tid = str(t["id"])
            p = self._decayed_prof(tid, as_of)
            total += float(t["company_weight"]) * p
        return total

    def _decayed_prof(self, topic_id: str, now_ts: datetime) -> float:
        p0 = float(self.true_prof[topic_id])
        last_ts = self.last_practiced[topic_id]
        elapsed_days = max(0.0, (now_ts - last_ts).total_seconds() / 86400.0)
        # Small realistic decay floor at 0.08 so learners don't collapse to 0
        decayed = 0.08 + (p0 - 0.08) * math.pow(0.5, elapsed_days / max(1.0, self.forgetting_half_life_days))
        return max(0.05, min(0.98, decayed))

    def step(
        self,
        item: dict[str, Any],
        now_ts: datetime,
        rng: np.random.Generator,
        *,
        propensity: float = 1.0,
        is_exploration: bool = False,
    ) -> dict[str, Any]:
        tid = str(item["topic_id"])
        diff_str = str(item.get("difficulty") or "Medium")
        diff_level = {"Easy": 0.28, "Medium": 0.55, "Hard": 0.80}.get(diff_str, 0.55)

        eff_prof = self._decayed_prof(tid, now_ts)
        self.true_prof[tid] = eff_prof

        p_mastery_exec = _sigmoid(5.0 * (eff_prof - diff_level))
        p_solve_true = p_mastery_exec * (1.0 - self.slip) + (1.0 - p_mastery_exec) * self.guess
        solved = bool(rng.random() < p_solve_true)
        score = 1.0 if solved else round(float(rng.uniform(0.0, 0.45)), 3)

        # Noisy completion time around expected time (slower when gap large)
        exp_s = float(item.get("expected_time_s") or 1800.0)
        skill_mult = max(0.6, min(1.8, 1.15 - 0.5 * (eff_prof - diff_level)))
        time_s = float(exp_s * skill_mult * math.exp(rng.normal(0.0, self.time_sigma)))

        verdict = "Accepted" if solved else ("Time Limit Exceeded" if time_s > exp_s * 1.15 else "Wrong Answer")
        err_tags: list[str] = []
        if not solved:
            if "Time Limit" in verdict:
                err_tags = ["tle", "complexity"]
            elif diff_str == "Hard":
                err_tags = ["dp_state" if "dp" in tid or "dynamic" in tid else "edge_case", "wrong_answer"]
            else:
                err_tags = ["wrong_answer", "edge_case"]

        # True proficiency gain (zone of proximal development + diminishing returns)
        n_att = self.topic_attempts[tid]
        zpd_factor = math.exp(-((p_mastery_exec - 0.65) ** 2) / (2.0 * 0.25 * 0.25))
        learn_mult = 1.0 if solved else 0.45
        raw_gain = (
            self.learning_rate
            * learn_mult
            * zpd_factor
            * (1.0 - eff_prof)
            / ((1.0 + n_att) ** self.diminishing_power)
        )
        self.true_prof[tid] = min(0.98, eff_prof + raw_gain)
        self.bkt_est[tid] = _bkt_step(self.bkt_est[tid], solved)
        self.topic_attempts[tid] = n_att + 1
        self.last_practiced[tid] = now_ts
        self.seen_items.add(str(item["item_id"]))

        ev = {
            "user_id": self.user_id,
            "item_id": str(item["item_id"]),
            "item_type": "coding",
            "topic_id": tid,
            "difficulty": diff_str,
            "verdict": verdict,
            "score": round(score, 4),
            "partial": round(score, 4),
            "time_s": round(time_s, 1),
            "expected_time_s": exp_s,
            "error_tags": err_tags,
            "source": "simulation",
            "ts": now_ts,
            "propensity": float(propensity),
            "is_exploration": bool(is_exploration),
            "true_gain": round(raw_gain, 6),
        }
        self.events.append(ev)
        return ev
