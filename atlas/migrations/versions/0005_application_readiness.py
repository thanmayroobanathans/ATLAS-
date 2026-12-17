"""application readiness checklist

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('applications', sa.Column('readiness', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'),
                                            nullable=False, server_default='{}'))


def downgrade() -> None:
    op.drop_column('applications', 'readiness')
