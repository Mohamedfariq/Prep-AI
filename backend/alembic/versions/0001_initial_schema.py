"""initial_schema baseline adoption

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-17 12:55:00
"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy import inspect

from app.database.postgres import Base
import app.models  # noqa: F401

revision: str = "0001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BASELINE_TABLES = [
    "users",
    "candidate_profiles",
    "skill_profiles",
    "candidate_target_companies",
    "companies",
    "diagnostic_questions",
    "questions",
    "source_registry",
    "raw_documents",
    "interview_experiences",
    "oa_attempts",
    "oa_question_results",
    "performance_history",
    "technical_interviews",
    "interview_messages",
    "llm_calls",
]


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing = set(inspector.get_table_names())
    # Create only missing baseline tables cleanly (safe adoption of existing production schema)
    missing = [
        Base.metadata.tables[name]
        for name in BASELINE_TABLES
        if name in Base.metadata.tables and name not in existing
    ]
    if missing:
        Base.metadata.create_all(bind=bind, tables=missing, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing = set(inspector.get_table_names())
    to_drop = [
        Base.metadata.tables[name]
        for name in reversed(BASELINE_TABLES)
        if name in Base.metadata.tables and name in existing
    ]
    if to_drop:
        Base.metadata.drop_all(bind=bind, tables=to_drop, checkfirst=True)
