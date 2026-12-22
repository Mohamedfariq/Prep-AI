"""
v4 Hybrid Skill & Learning-Gain Recommender Models (Modules 8, 9, & 14).
Adds unified event logging (`attempt_events`), point-in-time `feature_snapshots`,
mistake clustering (`error_clusters`, `user_error_stats`), and `model_registry`.
"""

from datetime import datetime, timezone
import uuid
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.database.postgres import Base


def _json_variant():
    return JSON().with_variant(JSONB(), "postgresql")


class AttemptEvent(Base):
    """Unified immutable event log across OA, Interview, and Recommended Practice."""

    __tablename__ = "attempt_events"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    item_id = Column(String(255), nullable=False, index=True)
    item_type = Column(String(40), nullable=False)  # coding, aptitude, cs_mcq, interview, practice
    session_id = Column(String(100), nullable=True, index=True)
    ts = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    verdict = Column(String(64), nullable=True)  # Accepted, Wrong Answer, Partial, Timed Out, Evaluated
    score = Column(Float, nullable=True)  # 0.0 to 1.0 normalized score
    partial = Column(Float, nullable=True)  # 0.0 to 1.0 partial test/rubric credit
    time_s = Column(Float, nullable=True)
    expected_time_s = Column(Float, nullable=True)
    n_submissions = Column(Integer, nullable=True)
    error_tags = Column(_json_variant(), nullable=True)
    hint_level = Column(Integer, nullable=True)
    source = Column(String(50), nullable=False)  # oa, interview, recommended, plan_mcq, backfill_*

    topic_id = Column(String(100), nullable=True, index=True)
    difficulty = Column(String(40), nullable=True)
    company_id = Column(String(100), nullable=True)
    source_event_key = Column(String(255), unique=True, nullable=True)

    __table_args__ = (
        CheckConstraint("time_s IS NULL OR time_s >= 0.0", name="ck_attempt_event_time_nonneg"),
        Index("ix_attempt_events_user_ts", "user_id", "ts"),
        Index("ix_attempt_events_user_topic_ts", "user_id", "topic_id", "ts"),
    )


class FeatureSnapshot(Base):
    """Point-in-time feature vector snapshot aligned with `ts < as_of` for offline training."""

    __tablename__ = "feature_snapshots"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    item_id = Column(String(255), nullable=False, index=True)
    topic_id = Column(String(100), nullable=True, index=True)
    as_of = Column(DateTime(timezone=True), nullable=False, index=True)
    features = Column(_json_variant(), nullable=False, default=dict)
    label_solved = Column(Integer, nullable=True)
    label_gain = Column(Float, nullable=True)
    propensity = Column(Float, nullable=True)
    source = Column(String(40), default="live", nullable=False)  # live | simulation
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    __table_args__ = (
        Index("ix_feature_snapshots_user_asof", "user_id", "as_of"),
    )


class ErrorCluster(Base):
    """K-means error cluster centroids discovered from candidate error features."""

    __tablename__ = "error_clusters"

    id = Column(Integer, primary_key=True, autoincrement=True)
    cluster_index = Column(Integer, unique=True, nullable=False, index=True)
    label = Column(String(120), nullable=False)
    centroid = Column(_json_variant(), nullable=False, default=list)
    top_error_tags = Column(_json_variant(), nullable=False, default=list)
    sample_question_ids = Column(_json_variant(), nullable=False, default=list)
    model_version = Column(String(100), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)


class UserErrorStat(Base):
    """Per-user occurrence counts mapped into discovered k-means error clusters."""

    __tablename__ = "user_error_stats"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    cluster_index = Column(Integer, nullable=False)
    error_count = Column(Integer, default=0, nullable=False)
    last_seen_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("user_id", "cluster_index", name="uq_user_error_cluster"),
    )


class ModelRegistryEntry(Base):
    """Versioned registry for p_solve, gain, and error_clusters artifacts tracked via MLflow."""

    __tablename__ = "model_registry"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    model_name = Column(String(100), nullable=False, index=True)
    version = Column(String(100), nullable=False)
    mlflow_run_id = Column(String(128), nullable=True)
    artifact_path = Column(String(500), nullable=False)
    metrics = Column(_json_variant(), nullable=False, default=dict)
    feature_names = Column(_json_variant(), nullable=False, default=list)
    is_active = Column(Boolean, default=True, nullable=False)
    source_policy = Column(String(64), default="hybrid", nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    __table_args__ = (
        UniqueConstraint("model_name", "version", name="uq_model_name_version"),
    )
