"""
Module 10: Versioned Company-Specific Preparation Plans (PostgreSQL Model).
Guarantees immutable historical plan snapshots (`version`, `previous_version_id`, `is_current`).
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

from app.database.postgres import Base


class PreparationPlan(Base):
    __tablename__ = "preparation_plans"

    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    company_id = Column(String(100), nullable=False, index=True)
    company_name = Column(String(160), nullable=False)

    version = Column(Integer, nullable=False, default=1)
    is_current = Column(Boolean, nullable=False, default=True, index=True)
    previous_version_id = Column(String(64), ForeignKey("preparation_plans.id", ondelete="SET NULL"), nullable=True)

    trigger_reason = Column(String(64), nullable=False, default="initial")
    weekly_study_hours = Column(Float, nullable=False, default=10.0)
    plan_weeks = Column(Integer, nullable=False, default=4)

    readiness_score = Column(Float, nullable=False, default=0.0)
    readiness_breakdown = Column(JSON, default=dict)
    topic_allocations = Column(JSON, default=list)
    weekly_roadmap = Column(JSON, default=list)
    completed_tasks = Column(JSON, default=list)
    change_reasons = Column(JSON, default=list)
    diff_summary = Column(JSON, default=dict)
    personalization_snapshot = Column(JSON, default=dict)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)

    __table_args__ = (
        CheckConstraint("version >= 1", name="ck_prep_plan_version_pos"),
        CheckConstraint("weekly_study_hours > 0.0", name="ck_prep_plan_hours_pos"),
        UniqueConstraint("user_id", "company_id", "version", name="uq_prep_plan_user_comp_ver"),
        Index("ix_prep_plans_user_comp_current", "user_id", "company_id", "is_current"),
    )
