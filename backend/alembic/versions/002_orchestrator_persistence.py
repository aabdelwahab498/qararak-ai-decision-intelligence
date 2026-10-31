"""Orchestrator Durable State Persistence Schema

Revision ID: 002_orchestrator
Revises: 001_initial
Create Date: 2026-10-14 20:10:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "002_orchestrator"
down_revision: Union[str, None] = "001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. workflow_executions
    op.create_table(
        "workflow_executions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("workflow_version", sa.String(32), nullable=False, server_default="1.0.0"),
        sa.Column("correlation_id", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("metadata_", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('pending', 'planning', 'running', 'suspended', 'completed', 'failed', 'cancelled')",
            name="ck_workflow_executions_status",
        ),
    )
    op.create_index("ix_workflow_executions_correlation_id", "workflow_executions", ["correlation_id"])
    op.create_index("ix_workflow_executions_status", "workflow_executions", ["status"])

    # 2. workflow_tasks
    op.create_table(
        "workflow_tasks",
        sa.Column("execution_id", sa.String(64), nullable=False),
        sa.Column("task_id", sa.String(64), nullable=False),
        sa.Column("agent_id", sa.String(64), nullable=False),
        sa.Column("task_type", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("step_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("attempt_number", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("payload_fingerprint", sa.String(64), nullable=False),
        sa.Column("parameters", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("result_status", sa.String(32), nullable=True),
        sa.Column("result_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("result_error", sa.Text(), nullable=True),
        sa.Column("is_ambiguous_outcome", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("execution_id", "task_id", name="pk_workflow_tasks"),
        sa.ForeignKeyConstraint(["execution_id"], ["workflow_executions.id"], ondelete="CASCADE"),
        sa.CheckConstraint(
            "status IN ('pending', 'ready', 'assigned', 'running', 'succeeded', 'failed', 'cancelled')",
            name="ck_workflow_tasks_status",
        ),
    )
    op.create_index("ix_workflow_tasks_execution_status", "workflow_tasks", ["execution_id", "status"])
    op.create_index("ix_workflow_tasks_agent_id", "workflow_tasks", ["agent_id"])

    # 3. workflow_task_dependencies
    op.create_table(
        "workflow_task_dependencies",
        sa.Column("execution_id", sa.String(64), nullable=False),
        sa.Column("task_id", sa.String(64), nullable=False),
        sa.Column("prerequisite_task_id", sa.String(64), nullable=False),
        sa.Column("required_status", sa.String(32), nullable=False, server_default="succeeded"),
        sa.PrimaryKeyConstraint("execution_id", "task_id", "prerequisite_task_id", name="pk_workflow_task_dependencies"),
        sa.ForeignKeyConstraint(
            ["execution_id", "task_id"],
            ["workflow_tasks.execution_id", "workflow_tasks.task_id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["execution_id", "prerequisite_task_id"],
            ["workflow_tasks.execution_id", "workflow_tasks.task_id"],
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_workflow_task_deps_lookup", "workflow_task_dependencies", ["execution_id", "prerequisite_task_id"])

    # 4. workflow_task_transitions
    op.create_table(
        "workflow_task_transitions",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("execution_id", sa.String(64), sa.ForeignKey("workflow_executions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("task_id", sa.String(64), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("from_status", sa.String(32), nullable=False),
        sa.Column("to_status", sa.String(32), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("operation_id", sa.String(64), nullable=False),
        sa.Column("metadata_", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("transitioned_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("execution_id", "task_id", "operation_id", name="uq_task_transition_operation"),
    )
    op.create_index("ix_workflow_task_transitions_task", "workflow_task_transitions", ["execution_id", "task_id", "transitioned_at"])

    # 5. Database-enforced immutability trigger for workflow_task_transitions
    op.execute("""
    CREATE OR REPLACE FUNCTION prevent_task_transition_tampering()
    RETURNS TRIGGER AS $$
    BEGIN
        RAISE EXCEPTION 'Workflow task transitions are immutable operational ledger records. UPDATE and DELETE operations are strictly prohibited.';
    END;
    $$ LANGUAGE plpgsql;

    CREATE TRIGGER trg_workflow_task_transitions_immutable
    BEFORE UPDATE OR DELETE ON workflow_task_transitions
    FOR EACH ROW EXECUTE FUNCTION prevent_task_transition_tampering();
    """)


def downgrade() -> None:
    # 1. Drop trigger and function
    op.execute("DROP TRIGGER IF EXISTS trg_workflow_task_transitions_immutable ON workflow_task_transitions;")
    op.execute("DROP FUNCTION IF EXISTS prevent_task_transition_tampering();")

    # 2. Drop tables in reverse dependency order
    op.drop_table("workflow_task_transitions")
    op.drop_table("workflow_task_dependencies")
    op.drop_table("workflow_tasks")
    op.drop_table("workflow_executions")
