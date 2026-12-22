"""v4_hybrid_schema

Revision ID: 0004_v4_hybrid_schema
Revises: 0003_phase2_phase3_rec_plan
Create Date: 2026-12-22 10:55:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

from app.database.postgres import Base
import app.models  # noqa: F401

revision: str = "0004_v4_hybrid_schema"
down_revision: Union[str, Sequence[str], None] = "0003_phase2_phase3_rec_plan"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())
    is_pg = bind.dialect.name == "postgresql"

    # 1. skill_profiles: add bkt_mastery and proficiency without altering mastery_probability
    if "skill_profiles" in existing_tables:
        sp_cols = {c["name"] for c in inspector.get_columns("skill_profiles")}
        if "bkt_mastery" not in sp_cols:
            op.add_column(
                "skill_profiles",
                sa.Column("bkt_mastery", sa.Float(), server_default="0.25", nullable=False),
            )
            op.execute(
                sa.text(
                    "UPDATE skill_profiles SET bkt_mastery = COALESCE(mastery_probability, 0.25)"
                )
            )
        if "proficiency" not in sp_cols:
            op.add_column(
                "skill_profiles",
                sa.Column("proficiency", sa.Float(), server_default="0.25", nullable=False),
            )
            op.execute(
                sa.text(
                    "UPDATE skill_profiles SET proficiency = COALESCE(mastery_probability, 0.25)"
                )
            )

    # 2. recommendations: add hybrid policy/propensity/model columns, ts index, and JSONB variant on PG
    if "recommendations" in existing_tables:
        rec_cols = {c["name"]: c for c in inspector.get_columns("recommendations")}
        if "p_solve" not in rec_cols:
            op.add_column("recommendations", sa.Column("p_solve", sa.Float(), nullable=True))
        if "gain_pred" not in rec_cols:
            op.add_column("recommendations", sa.Column("gain_pred", sa.Float(), nullable=True))
        if "propensity" not in rec_cols:
            op.add_column("recommendations", sa.Column("propensity", sa.Float(), nullable=True))
        if "is_exploration" not in rec_cols:
            op.add_column(
                "recommendations",
                sa.Column("is_exploration", sa.Boolean(), server_default=sa.false(), nullable=False),
            )
        if "model_version" not in rec_cols:
            op.add_column(
                "recommendations",
                sa.Column("model_version", sa.String(length=100), nullable=True),
            )
        if "policy" not in rec_cols:
            op.add_column(
                "recommendations",
                sa.Column("policy", sa.String(length=40), server_default="baseline", nullable=False),
            )
        if "ts" not in rec_cols:
            op.add_column(
                "recommendations",
                sa.Column("ts", sa.DateTime(timezone=True), nullable=True),
            )
            op.execute(sa.text("UPDATE recommendations SET ts = COALESCE(generated_at, CURRENT_TIMESTAMP)"))
            if is_pg:
                op.alter_column("recommendations", "ts", nullable=False)
        if is_pg and "reasons" in rec_cols:
            cur_type = str(rec_cols["reasons"]["type"]).lower()
            if "jsonb" not in cur_type:
                op.execute(
                    sa.text(
                        "ALTER TABLE recommendations ALTER COLUMN reasons TYPE jsonb USING reasons::jsonb"
                    )
                )

        existing_idx = {idx["name"] for idx in inspector.get_indexes("recommendations")}
        if "ix_recommendations_user_ts" not in existing_idx:
            op.create_index("ix_recommendations_user_ts", "recommendations", ["user_id", "ts"])

    # 3. Create new additive v4 hybrid tables cleanly from SQLAlchemy metadata
    for table_name in (
        "attempt_events",
        "feature_snapshots",
        "error_clusters",
        "user_error_stats",
        "model_registry",
    ):
        if table_name not in existing_tables:
            tbl = Base.metadata.tables.get(table_name)
            if tbl is not None:
                tbl.create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())
    is_pg = bind.dialect.name == "postgresql"

    for table_name in (
        "model_registry",
        "user_error_stats",
        "error_clusters",
        "feature_snapshots",
        "attempt_events",
    ):
        if table_name in existing_tables:
            op.drop_table(table_name)

    if "recommendations" in existing_tables:
        for idx in inspector.get_indexes("recommendations"):
            col_names = idx.get("column_names") or []
            if "ts" in col_names and idx.get("name"):
                op.drop_index(idx["name"], table_name="recommendations")

        rec_cols = {c["name"] for c in inspector.get_columns("recommendations")}
        if is_pg and "reasons" in rec_cols:
            op.execute(
                sa.text(
                    "ALTER TABLE recommendations ALTER COLUMN reasons TYPE json USING reasons::json"
                )
            )
        for col in (
            "ts",
            "policy",
            "model_version",
            "is_exploration",
            "propensity",
            "gain_pred",
            "p_solve",
        ):
            if col in rec_cols:
                op.drop_column("recommendations", col)

    if "skill_profiles" in existing_tables:
        sp_cols = {c["name"] for c in inspector.get_columns("skill_profiles")}
        for col in ("proficiency", "bkt_mastery"):
            if col in sp_cols:
                op.drop_column("skill_profiles", col)
