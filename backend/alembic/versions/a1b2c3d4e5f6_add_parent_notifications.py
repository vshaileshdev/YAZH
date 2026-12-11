"""add_parent_notifications

Revision ID: a1b2c3d4e5f6
Revises: 704b150a6bd4
Create Date: 2026-12-11 08:12:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = '704b150a6bd4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table('parent_notifications'):
        return
    op.create_table(
        'parent_notifications',
        sa.Column('parent_id', sa.Uuid(), nullable=False),
        sa.Column('child_id', sa.Uuid(), nullable=False),
        sa.Column('event_type', sa.String(length=48), nullable=False),
        sa.Column('title', sa.String(length=160), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('entity_type', sa.String(length=48), nullable=False),
        sa.Column('entity_id', sa.String(length=64), nullable=False),
        sa.Column('dedup_key', sa.String(length=128), nullable=True),
        sa.Column('is_read', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['child_id'], ['children.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['parent_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_parent_notifications_child_id'), 'parent_notifications', ['child_id'], unique=False)
    op.create_index(op.f('ix_parent_notifications_dedup_key'), 'parent_notifications', ['dedup_key'], unique=False)
    op.create_index(op.f('ix_parent_notifications_parent_id'), 'parent_notifications', ['parent_id'], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table('parent_notifications'):
        return
    op.drop_index(op.f('ix_parent_notifications_parent_id'), table_name='parent_notifications')
    op.drop_index(op.f('ix_parent_notifications_dedup_key'), table_name='parent_notifications')
    op.drop_index(op.f('ix_parent_notifications_child_id'), table_name='parent_notifications')
    op.drop_table('parent_notifications')
