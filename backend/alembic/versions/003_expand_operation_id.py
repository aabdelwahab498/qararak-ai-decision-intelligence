"""Expand workflow transition operation_id capacity.

Revision ID: 003_expand_operation_id
Revises: 002_orchestrator
"""

from alembic import op
import sqlalchemy as sa

revision = "003_expand_operation_id"
down_revision = "002_orchestrator"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column(
        "workflow_task_transitions",
        "operation_id",
        existing_type=sa.String(length=64),
        type_=sa.String(length=255),
        existing_nullable=False,
    )


def downgrade():
    op.alter_column(
        "workflow_task_transitions",
        "operation_id",
        existing_type=sa.String(length=255),
        type_=sa.String(length=64),
        existing_nullable=False,
    )
