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
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.database.postgres import Base


class LegacyAssessment(Base):
    """
    PostgreSQL table replacing MongoDB `assessments` collection for `/api/assessments/*`.
    Preserves existing endpoint contracts alongside Module 4 `oa_attempts`.
    """

    __tablename__ = "legacy_assessments"

    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id = Column(String(100), nullable=True, index=True)
    duration_minutes = Column(Integer, default=45, nullable=False)
    question_ids = Column(JSON, default=list)
    answers = Column(JSON, default=list)
    status = Column(String(32), default="in_progress", index=True, nullable=False)
    score = Column(Integer, default=0)
    accuracy = Column(Float, default=0.0)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    submitted_at = Column(DateTime(timezone=True), nullable=True)


class CandidateAttempt(Base):
    """
    PostgreSQL table replacing MongoDB `candidate_attempts` collection for `/api/attempts/*`.
    Tracks per-question practice/assessment attempts with timing and topic attribution.
    """

    __tablename__ = "candidate_attempts"

    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    question_id = Column(String(255), nullable=False, index=True)
    company = Column(String(100), nullable=True, index=True)
    topic = Column(String(120), nullable=False, index=True)
    topic_id = Column(String(100), nullable=True, index=True)
    difficulty = Column(String(50), default="Medium", nullable=False)
    correct = Column(Boolean, default=False, nullable=False)
    time_taken = Column(Float, default=0.0, nullable=False)
    attempts = Column(Integer, default=1, nullable=False)
    error_tags_list = Column(JSON, default=list)
    source_type = Column(String(40), default="practice", nullable=False)  # practice, oa, interview
    timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    __table_args__ = (
        CheckConstraint("time_taken >= 0.0", name="ck_candidate_attempt_time_nonneg"),
        CheckConstraint("attempts >= 1", name="ck_candidate_attempt_count_pos"),
        Index("ix_candidate_attempts_user_topic_ts", "user_id", "topic_id", "timestamp"),
    )


class Recommendation(Base):
    """
    PostgreSQL table replacing MongoDB `recommendations` collection for `/api/recommendations/*`.
    """

    __tablename__ = "recommendations"

    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    question_id = Column(String(255), nullable=False, index=True)
    question_key = Column(String(255), nullable=True)
    title = Column(String(500), nullable=False)
    topic = Column(String(120), nullable=False, index=True)
    topic_id = Column(String(100), nullable=True, index=True)
    difficulty = Column(String(50), default="Medium", nullable=False)
    company = Column(String(120), nullable=True)
    company_relevance = Column(Float, default=0.0)
    score = Column(Float, default=0.0)
    reason = Column(Text, nullable=False)
    reasons = Column(JSON().with_variant(JSONB(), "postgresql"), default=list)
    estimated_minutes = Column(Integer, default=30, nullable=False)
    score_breakdown = Column(JSON, default=dict)
    ablation_mode = Column(String(64), default="full", nullable=False)
    selected_in_budget = Column(Boolean, default=True, nullable=False)
    p_solve = Column(Float, nullable=True)
    gain_pred = Column(Float, nullable=True)
    propensity = Column(Float, nullable=True)
    is_exploration = Column(Boolean, default=False, nullable=False)
    model_version = Column(String(100), nullable=True)
    policy = Column(String(40), default="baseline", nullable=False)
    status = Column(String(32), default="new", index=True, nullable=False)  # new, saved, dismissed
    generated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
    ts = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    __table_args__ = (
        Index("ix_recommendations_user_status_gen", "user_id", "status", "generated_at"),
        Index("ix_recommendations_user_ts", "user_id", "ts"),
    )


class TopicPrerequisite(Base):
    """Directed prerequisite edge between canonical taxonomy topics (DAG validated)."""

    __tablename__ = "topic_prerequisites"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    prerequisite_topic_id = Column(String(100), nullable=False, index=True)
    dependent_topic_id = Column(String(100), nullable=False, index=True)
    cap_strategy = Column(String(40), default="soft_min_margin", nullable=False)
    weight = Column(Float, default=1.0, nullable=False)
    metadata_json = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    __table_args__ = (
        UniqueConstraint("prerequisite_topic_id", "dependent_topic_id", name="uq_prereq_edge"),
        CheckConstraint("prerequisite_topic_id <> dependent_topic_id", name="ck_prereq_no_self_loop"),
    )


class CandidateRating(Base):
    """Elo-style problem-solving ability rating per candidate (overall when topic_id IS NULL, or per-topic)."""

    __tablename__ = "candidate_ratings"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    topic_id = Column(String(100), nullable=True, index=True)  # NULL = global candidate rating
    rating = Column(Float, default=1200.0, nullable=False)
    attempts_rated = Column(Integer, default=0, nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("user_id", "topic_id", name="uq_candidate_rating_user_topic"),
        CheckConstraint("rating >= 100.0 AND rating <= 3500.0", name="ck_candidate_rating_bounds"),
    )


class QuestionRating(Base):
    """Elo difficulty calibration rating for individual questions."""

    __tablename__ = "question_ratings"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    question_id = Column(String(255), unique=True, nullable=False, index=True)
    rating = Column(Float, default=1300.0, nullable=False)
    attempts_count = Column(Integer, default=0, nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint("rating >= 100.0 AND rating <= 3500.0", name="ck_question_rating_bounds"),
    )


class RatingHistory(Base):
    """Auditable log of Elo rating transitions with duplicate-attempt protection."""

    __tablename__ = "rating_history"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    question_id = Column(String(255), nullable=False, index=True)
    attempt_id = Column(String(100), nullable=False, index=True)
    topic_id = Column(String(100), nullable=True, index=True)
    previous_rating = Column(Float, nullable=False)
    question_rating = Column(Float, nullable=False)
    expected_score = Column(Float, nullable=False)
    observed_score = Column(Float, nullable=False)
    new_rating = Column(Float, nullable=False)
    k_factor = Column(Float, default=32.0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    __table_args__ = (
        UniqueConstraint("user_id", "attempt_id", "topic_id", name="uq_rating_history_attempt_scope"),
    )


class ErrorTag(Base):
    """Normalized error tags logged per attempt/question/topic for SQL repeated-mistake detection."""

    __tablename__ = "error_tags"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    attempt_id = Column(String(100), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    question_id = Column(String(255), nullable=False, index=True)
    topic_id = Column(String(100), nullable=False, index=True)
    tag = Column(String(120), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    __table_args__ = (
        Index("ix_error_tags_user_topic_tag_ts", "user_id", "topic_id", "tag", "created_at"),
    )
