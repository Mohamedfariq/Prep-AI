"""phase2_phase3_recommender_and_planner

Revision ID: 0003_phase2_phase3_rec_plan
Revises: 0002_phase1_skill_pgvec
Create Date: 2026-12-17 13:20:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

from app.database.postgres import Base
import app.models  # noqa: F401

revision: str = "0003_phase2_phase3_rec_plan"
down_revision: Union[str, Sequence[str], None] = "0002_phase1_skill_pgvec"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    # 1. Extend recommendations with Phase 2 metadata
    if "recommendations" in existing_tables:
        rec_cols = {c["name"] for c in inspector.get_columns("recommendations")}
        if "estimated_minutes" not in rec_cols:
            op.add_column(
                "recommendations",
                sa.Column("estimated_minutes", sa.Integer(), server_default="30", nullable=False),
            )
        if "score_breakdown" not in rec_cols:
            op.add_column(
                "recommendations",
                sa.Column("score_breakdown", sa.JSON(), nullable=True),
            )
        if "ablation_mode" not in rec_cols:
            op.add_column(
                "recommendations",
                sa.Column("ablation_mode", sa.String(length=64), server_default="full", nullable=False),
            )
        if "selected_in_budget" not in rec_cols:
            op.add_column(
                "recommendations",
                sa.Column("selected_in_budget", sa.Boolean(), server_default=sa.true(), nullable=False),
            )

    # 2. Extend candidate_profiles with daily/weekly study budget defaults
    if "candidate_profiles" in existing_tables:
        cp_cols = {c["name"] for c in inspector.get_columns("candidate_profiles")}
        if "daily_study_minutes" not in cp_cols:
            op.add_column(
                "candidate_profiles",
                sa.Column("daily_study_minutes", sa.Integer(), server_default="60", nullable=False),
            )
        if "weekly_study_hours" not in cp_cols:
            op.add_column(
                "candidate_profiles",
                sa.Column("weekly_study_hours", sa.Float(), server_default="10.0", nullable=False),
            )
        if "preferred_ablation_mode" not in cp_cols:
            op.add_column(
                "candidate_profiles",
                sa.Column("preferred_ablation_mode", sa.String(length=64), nullable=True),
            )

    # 3. Create versioned preparation_plans table (Module 10)
    if "preparation_plans" not in existing_tables:
        prep_table = Base.metadata.tables.get("preparation_plans")
        if prep_table is not None:
            prep_table.create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "preparation_plans" in existing_tables:
        op.drop_table("preparation_plans")

    if "candidate_profiles" in existing_tables:
        cp_cols = {c["name"] for c in inspector.get_columns("candidate_profiles")}
        for col in ("preferred_ablation_mode", "weekly_study_hours", "daily_study_minutes"):
            if col in cp_cols:
                op.drop_column("candidate_profiles", col)

    if "recommendations" in existing_tables:
        rec_cols = {c["name"] for c in inspector.get_columns("recommendations")}
        for col in ("selected_in_budget", "ablation_mode", "score_breakdown", "estimated_minutes"):
            if col in rec_cols:
                op.drop_column("recommendations", col)
