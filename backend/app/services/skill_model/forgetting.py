"""
Module 8 (C1): Time-Based Knowledge Forgetting Decay.
Computes effective current mastery dynamically using:
    m(t) = m0 * exp(-delta_days / decay_constant)
without mutating raw stored BKT mastery (`SkillProfile.mastery_probability`).
"""

from datetime import datetime, timezone
import math

DEFAULT_DECAY_DAYS = 90.0

CATEGORY_DECAY_DEFAULTS: dict[str, float] = {
    "DSA": 90.0,
    "CS Fundamentals": 120.0,
    "Languages": 100.0,
}

TOPIC_DECAY_OVERRIDES: dict[str, float] = {
    "arrays": 110.0,
    "dynamic-programming": 75.0,
    "graphs": 80.0,
    "dbms-core": 120.0,
    "operating-systems": 120.0,
    "computer-networks": 120.0,
}


def resolve_decay_constant(
    topic_id: str | None = None,
    category: str | None = None,
    explicit_decay: float | None = None,
) -> float:
    """Resolves the decay time constant `s` (in days), always returning a positive float."""
    if explicit_decay is not None and explicit_decay > 0.0:
        return float(explicit_decay)
    if topic_id and topic_id in TOPIC_DECAY_OVERRIDES:
        return float(TOPIC_DECAY_OVERRIDES[topic_id])
    if category and category in CATEGORY_DECAY_DEFAULTS:
        return float(CATEGORY_DECAY_DEFAULTS[category])
    return DEFAULT_DECAY_DAYS


def normalize_utc(dt: datetime | None) -> datetime | None:
    """Ensures a datetime is timezone-aware UTC; returns None when missing."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_decayed_mastery(
    raw_mastery: float,
    updated_at: datetime | None,
    decay_constant: float = DEFAULT_DECAY_DAYS,
    now: datetime | None = None,
) -> tuple[float, float]:
    """
    Dynamically computes `(effective_mastery, elapsed_days)` from `raw_mastery` and `updated_at`.
    - Handles missing `updated_at` safely (`elapsed_days = 0.0`, no decay applied).
    - Never returns higher than `raw_mastery` or outside `[0.01, 0.99]`.
    - Pure calculation: prevents repeated cumulative decay on already-decayed values.
    """
    bounded_raw = max(0.01, min(0.99, float(raw_mastery)))
    last_ts = normalize_utc(updated_at)
    if last_ts is None:
        return round(bounded_raw, 4), 0.0

    ref_now = normalize_utc(now) or datetime.now(timezone.utc)
    elapsed_seconds = max(0.0, (ref_now - last_ts).total_seconds())
    elapsed_days = elapsed_seconds / 86400.0

    s = max(1.0, float(decay_constant or DEFAULT_DECAY_DAYS))
    decayed = bounded_raw * math.exp(-elapsed_days / s)
    effective = max(0.01, min(bounded_raw, decayed))
    return round(effective, 4), round(elapsed_days, 3)
