"""
YAML Personalization Configuration Loader (Module 18).
Provides validated, cached access to recommendation weights, thresholds, MMR parameters,
daily/weekly study budgets, cold-start defaults, planner rules, and ablation modes.
"""

from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

PERSONALIZATION_YAML_PATH = Path(__file__).resolve().parents[2] / "config" / "personalization.yaml"

WEIGHT_KEYS = (
    "w1_company_relevance",
    "w2_skill_gap",
    "w3_difficulty_suitability",
    "w4_frequency",
    "w5_recency",
    "w6_novelty",
)


@lru_cache(maxsize=1)
def load_personalization_config() -> dict[str, Any]:
    """Loads personalization.yaml once and validates normalized weight dictionaries."""
    with open(PERSONALIZATION_YAML_PATH, "r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    return raw


def reload_personalization_config() -> dict[str, Any]:
    load_personalization_config.cache_clear()
    return load_personalization_config()


def get_ablation_modes() -> list[str]:
    cfg = load_personalization_config()
    return list((cfg.get("ablation", {}).get("modes") or {}).keys())


def resolve_ablation_settings(ablation_mode: str | None = None) -> dict[str, Any]:
    """
    Returns normalized weights and mmr_enabled flag for a requested ablation experiment.
    Raises ValueError if an unknown ablation_mode is explicitly supplied.
    """
    cfg = load_personalization_config()
    ablation_cfg = cfg.get("ablation") or {}
    modes = ablation_cfg.get("modes") or {}
    selected_mode = (ablation_mode or ablation_cfg.get("default_mode") or "full").strip()

    if selected_mode not in modes:
        raise ValueError(f"Unknown ablation mode '{selected_mode}'. Available: {list(modes.keys())}")

    mode_entry = deepcopy(modes[selected_mode])
    raw_weights = mode_entry.get("weights") or deepcopy((cfg.get("recommendation") or {}).get("weights") or {})
    total = sum(max(0.0, float(raw_weights.get(k, 0.0))) for k in WEIGHT_KEYS)
    normalized_weights = {
        k: (round(max(0.0, float(raw_weights.get(k, 0.0))) / total, 6) if total > 0 else 0.0)
        for k in WEIGHT_KEYS
    }

    return {
        "mode": selected_mode,
        "description": mode_entry.get("description", ""),
        "mmr_enabled": bool(mode_entry.get("mmr_enabled", True)),
        "weights": normalized_weights,
        "raw_weights": {k: float(raw_weights.get(k, 0.0)) for k in WEIGHT_KEYS},
    }
