from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class WorkflowExecutionModel(Base, TimestampMixin):
    """Authoritative relational record for a multi-agent workflow execution."""
    __tablename__ = "workflow_executions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    workflow_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, default="pending", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    metadata_: Mapped[Dict[str, Any]] = mapped_column("metadata_", JSONB, default=dict, nullable=False)

    tasks: Mapped[List["WorkflowTaskModel"]] = relationship(
        "WorkflowTaskModel",
        back_populates="execution",
        cascade="all, delete-orphan",
    )
    transitions: Mapped[List["WorkflowTaskTransitionModel"]] = relationship(
        "WorkflowTaskTransitionModel",
        back_populates="execution",
    )


class WorkflowTaskModel(Base, TimestampMixin):
    """Authoritative relational record for an individual workflow task."""
    __tablename__ = "workflow_tasks"

    execution_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("workflow_executions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    task_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    agent_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    task_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, default="pending", nullable=False)
    step_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    payload_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    parameters: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    result_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    result_data: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    result_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_ambiguous_outcome: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    assigned_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    execution: Mapped["WorkflowExecutionModel"] = relationship(
        "WorkflowExecutionModel",
        back_populates="tasks",
    )
    dependencies: Mapped[List["WorkflowTaskDependencyModel"]] = relationship(
        "WorkflowTaskDependencyModel",
        primaryjoin="and_(WorkflowTaskModel.execution_id==WorkflowTaskDependencyModel.execution_id, "
                    "WorkflowTaskModel.task_id==WorkflowTaskDependencyModel.task_id)",
        foreign_keys="[WorkflowTaskDependencyModel.execution_id, WorkflowTaskDependencyModel.task_id]",
        cascade="all, delete-orphan",
    )


class WorkflowTaskDependencyModel(Base):
    """Explicit dependency relation between tasks in an execution graph."""
    __tablename__ = "workflow_task_dependencies"

    execution_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    task_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    prerequisite_task_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    required_status: Mapped[str] = mapped_column(String(32), default="succeeded", nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["execution_id", "task_id"],
            ["workflow_tasks.execution_id", "workflow_tasks.task_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["execution_id", "prerequisite_task_id"],
            ["workflow_tasks.execution_id", "workflow_tasks.task_id"],
            ondelete="CASCADE",
        ),
    )


class WorkflowTaskTransitionModel(Base):
    """
    Immutable operational ledger entry recording task status changes.
    Protected at the database level by trigger preventing UPDATE and DELETE.
    """
    __tablename__ = "workflow_task_transitions"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    execution_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("workflow_executions.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    task_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    from_status: Mapped[str] = mapped_column(String(32), nullable=False)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    operation_id: Mapped[str] = mapped_column(String(255), nullable=False)
    metadata_: Mapped[Dict[str, Any]] = mapped_column("metadata_", JSONB, default=dict, nullable=False)
    transitioned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("execution_id", "task_id", "operation_id", name="uq_task_transition_operation"),
    )

    execution: Mapped["WorkflowExecutionModel"] = relationship(
        "WorkflowExecutionModel",
        back_populates="transitions",
    )
