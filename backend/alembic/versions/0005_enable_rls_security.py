"""enable_rls_security

Revision ID: 0005_enable_rls_security
Revises: 0004_v4_hybrid_schema
Create Date: 2026-12-25 18:05:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_enable_rls_security"
down_revision: Union[str, Sequence[str], None] = "0004_v4_hybrid_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    roles = {
        r[0]
        for r in bind.execute(
            sa.text("SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')")
        ).fetchall()
    }
    tables = [
        r[0]
        for r in bind.execute(
            sa.text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename")
        ).fetchall()
    ]

    for tbl in tables:
        safe_tbl = tbl.replace('"', '""')
        op.execute(sa.text(f'ALTER TABLE public."{safe_tbl}" ENABLE ROW LEVEL SECURITY'))
        if roles:
            role_list = ", ".join(sorted(roles))
            op.execute(sa.text(f'REVOKE ALL ON TABLE public."{safe_tbl}" FROM {role_list}'))
            op.execute(sa.text(f'DROP POLICY IF EXISTS "deny_public_api" ON public."{safe_tbl}"'))
            op.execute(
                sa.text(
                    f'CREATE POLICY "deny_public_api" ON public."{safe_tbl}" '
                    f"AS RESTRICTIVE FOR ALL TO {role_list} USING (false) WITH CHECK (false)"
                )
            )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    roles = {
        r[0]
        for r in bind.execute(
            sa.text("SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')")
        ).fetchall()
    }
    tables = [
        r[0]
        for r in bind.execute(
            sa.text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename")
        ).fetchall()
    ]

    for tbl in tables:
        safe_tbl = tbl.replace('"', '""')
        if roles:
            op.execute(sa.text(f'DROP POLICY IF EXISTS "deny_public_api" ON public."{safe_tbl}"'))
        op.execute(sa.text(f'ALTER TABLE public."{safe_tbl}" DISABLE ROW LEVEL SECURITY'))
