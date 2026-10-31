from datetime import datetime, timezone
from enum import Enum
from typing import List, Optional, TYPE_CHECKING
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.review import HumanReview


class AnalysisStatus(str, Enum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    AWAITING_REVIEW = "awaiting_review"
    REVIEWED = "reviewed"


class DomainCategory(str, Enum):
    EQUIPMENT_READINESS = "equipment_readiness"
    LOGISTICS = "logistics"
    RELIABILITY_RISK = "reliability_risk"
    STRATEGIC_PLANNING = "strategic_planning"
    EVIDENCE_ANALYSIS = "evidence_analysis"
    GENERAL = "general"


class Analysis(Base, TimestampMixin):
    """Primary decision analysis entity."""
    __tablename__ = "analyses"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), default=DomainCategory.GENERAL.value, nullable=False)
    context: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    constraints: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    time_horizon: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default=AnalysisStatus.DRAFT.value, index=True, nullable=False)

    # Multilingual tracking fields
    input_language: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    document_language: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    analysis_language: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    report_language: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    # Ownership and metadata
    author_id: Mapped[str] = mapped_column(String(64), ForeignKey("users.id"), index=True, nullable=False)
    author: Mapped[str] = mapped_column(String(128), nullable=False)  # Display name for frontend compatibility
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    risk_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Relationships
    author_user: Mapped["User"] = relationship("User", back_populates="analyses")
    alternatives: Mapped[List["Alternative"]] = relationship("Alternative", back_populates="analysis", cascade="all, delete-orphan", lazy="selectin")
    criteria: Mapped[List["Criterion"]] = relationship("Criterion", back_populates="analysis", cascade="all, delete-orphan", lazy="selectin")
    evidence_items: Mapped[List["EvidenceItem"]] = relationship("EvidenceItem", back_populates="analysis", cascade="all, delete-orphan", lazy="selectin")
    reviews: Mapped[List["HumanReview"]] = relationship("HumanReview", back_populates="analysis", cascade="all, delete-orphan", order_by="desc(HumanReview.reviewed_at)", lazy="selectin")


class Alternative(Base):
    """Decision alternative option evaluating within an analysis."""
    __tablename__ = "alternatives"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    analysis_id: Mapped[str] = mapped_column(String(64), ForeignKey("analyses.id", ondelete="CASCADE"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    origin: Mapped[str] = mapped_column(String(32), default="user", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    analysis: Mapped["Analysis"] = relationship("Analysis", back_populates="alternatives")


class Criterion(Base):
    """Evaluation criterion for ranking alternatives."""
    __tablename__ = "criteria"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    analysis_id: Mapped[str] = mapped_column(String(64), ForeignKey("analyses.id", ondelete="CASCADE"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    type: Mapped[str] = mapped_column(String(32), default="benefit", nullable=False)  # "benefit" | "cost"
    weight: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    min_threshold: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    analysis: Mapped["Analysis"] = relationship("Analysis", back_populates="criteria")


class EvidenceItem(Base):
    """Individual evidence artifact attached to an analysis."""
    __tablename__ = "evidence_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    analysis_id: Mapped[str] = mapped_column(String(64), ForeignKey("analyses.id", ondelete="CASCADE"), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    source: Mapped[str] = mapped_column(String(256), nullable=False)
    source_type: Mapped[str] = mapped_column(String(64), default="report", nullable=False)
    kind: Mapped[str] = mapped_column(String(32), default="fact", nullable=False)  # "fact" | "assumption"
    verification_status: Mapped[str] = mapped_column(String(32), default="unverified", nullable=False)  # "verified" | "unverified" | "disputed"
    source_language: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    translation_status: Mapped[str] = mapped_column(String(32), default="original", nullable=False)
    original_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    date: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    analysis: Mapped["Analysis"] = relationship("Analysis", back_populates="evidence_items")
