"""add_mfa_and_pg_rls

Revision ID: 7c292a4f9161
Revises: 87c676d9cd9f
Create Date: 2026-12-05 15:39:36.167221
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '7c292a4f9161'
down_revision: Union[str, None] = '87c676d9cd9f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('users', sa.Column('mfa_enabled', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('users', sa.Column('mfa_secret', sa.String(length=64), nullable=False, server_default=''))

    if op.get_bind().dialect.name == "postgresql":
        for tbl in ("children", "tasks", "point_ledger", "unlock_grants", "safety_events"):
            op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
        op.execute(
            """
            CREATE POLICY parent_child_isolation ON children
            USING (
                current_setting('app.current_parent_id', true) IS NULL
                OR parent_id::text = current_setting('app.current_parent_id', true)
            );
            """
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS parent_child_isolation ON children;")
        for tbl in ("children", "tasks", "point_ledger", "unlock_grants", "safety_events"):
            op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY;")
    op.drop_column('users', 'mfa_secret')
    op.drop_column('users', 'mfa_enabled')
