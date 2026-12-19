"""phase1_skill_model_and_pgvector

Revision ID: 0002_phase1_skill_pgvec
Revises: 0001_initial_schema
Create Date: 2026-12-17 13:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

from app.database.postgres import Base
import app.models  # noqa: F401

revision: str = "0002_phase1_skill_pgvec"
down_revision: Union[str, Sequence[str], None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

PHASE1_TABLES = [
    "legacy_assessments",
    "candidate_attempts",
    "recommendations",
    "topic_prerequisites",
    "candidate_ratings",
    "question_ratings",
    "rating_history",
    "error_tags",
]


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    # 1. pgvector extension & questions.embedding + HNSW index
    if dialect == "postgresql":
        op.execute(sa.text("CREATE EXTENSION IF NOT EXISTS vector"))

    q_cols = {c["name"] for c in inspector.get_columns("questions")} if "questions" in existing_tables else set()
    if "questions" in existing_tables and "embedding" not in q_cols:
        if dialect == "postgresql":
            op.execute(sa.text("ALTER TABLE questions ADD COLUMN IF NOT EXISTS embedding vector(384)"))
        else:
            op.add_column("questions", sa.Column("embedding", sa.JSON(), nullable=True))

    if dialect == "postgresql" and "questions" in existing_tables:
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS ix_questions_embedding_hnsw "
                "ON questions USING hnsw (embedding vector_cosine_ops)"
            )
        )
        # Ensure performance_history composite index from AGENTS.md §7
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS ix_performance_history_user_ts "
                "ON performance_history (user_id, ts)"
            )
        )

    # 2. SkillProfile decay_constant column (non-destructive addition)
    sp_cols = {c["name"] for c in inspector.get_columns("skill_profiles")} if "skill_profiles" in existing_tables else set()
    if "skill_profiles" in existing_tables and "decay_constant" not in sp_cols:
        op.add_column(
            "skill_profiles",
            sa.Column("decay_constant", sa.Float(), nullable=False, server_default="90.0"),
        )

    # 3. Create new Phase 1 tables (Mongo consolidation + Elo + Prerequisites + ErrorTags)
    tables_to_create = [
        Base.metadata.tables[name]
        for name in PHASE1_TABLES
        if name in Base.metadata.tables and name not in existing_tables
    ]
    if tables_to_create:
        Base.metadata.create_all(bind=bind, tables=tables_to_create, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    tables_to_drop = [
        Base.metadata.tables[name]
        for name in reversed(PHASE1_TABLES)
        if name in Base.metadata.tables and name in existing_tables
    ]
    if tables_to_drop:
        Base.metadata.drop_all(bind=bind, tables=tables_to_drop, checkfirst=True)

    sp_cols = {c["name"] for c in inspector.get_columns("skill_profiles")} if "skill_profiles" in existing_tables else set()
    if "skill_profiles" in existing_tables and "decay_constant" in sp_cols:
        with op.batch_alter_table("skill_profiles") as batch_op:
            batch_op.drop_column("decay_constant")

    if dialect == "postgresql":
        op.execute(sa.text("DROP INDEX IF EXISTS ix_questions_embedding_hnsw"))
        op.execute(sa.text("DROP INDEX IF EXISTS ix_performance_history_user_ts"))

    q_cols = {c["name"] for c in inspector.get_columns("questions")} if "questions" in existing_tables else set()
    if "questions" in existing_tables and "embedding" in q_cols:
        with op.batch_alter_table("questions") as batch_op:
            batch_op.drop_column("embedding")
