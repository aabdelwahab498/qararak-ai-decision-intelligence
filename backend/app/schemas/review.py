from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class SubmitReviewRequest(BaseModel):
    """
    Review submission payload.
    Supports either 'comment' or 'comments' for frontend compatibility.
    Any client-provided 'reviewerName' or 'reviewerId' is ignored for identity verification.
    """
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    decision: str = Field(..., description="'approved', 'rejected', or 'changes_requested'")
    comment: Optional[str] = Field(default=None, description="Review rationale text")
    comments: Optional[str] = Field(default=None, description="Frontend plural alias")
    reviewerName: Optional[str] = Field(default=None, description="Client display string (ignored for auth)")

    def get_comment(self) -> str:
        """Resolves comment from either singular or plural attribute."""
        c = self.comment or self.comments
        if not c or not c.strip():
            return "No review comments provided."
        return c.strip()


class HumanReviewResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: int
    analysisId: str = Field(..., validation_alias=AliasChoices("analysisId", "analysis_id"))
    reviewerId: str = Field(..., validation_alias=AliasChoices("reviewerId", "reviewer_id"))
    reviewerName: str = Field(..., validation_alias=AliasChoices("reviewerName", "reviewer_name"))
    decision: str
    comment: str
    comments: str  # Plural mirror for frontend domain.ts compatibility
    reviewedAt: datetime = Field(..., validation_alias=AliasChoices("reviewedAt", "reviewed_at"))


class ListReviewsResponse(BaseModel):
    items: List[HumanReviewResponse]
    total: int


class AuditEventResponse(BaseModel):
    """
    Sanitized read-only audit event representation for governance UI.
    Never exposes full lifecycleResult blobs or credentials/secrets.
    """
    model_config = ConfigDict(populate_by_name=True)

    id: int
    eventType: str = Field(..., validation_alias=AliasChoices("eventType", "event_type"))
    actorId: str = Field(..., validation_alias=AliasChoices("actorId", "actor_id"))
    targetId: str = Field(..., validation_alias=AliasChoices("targetId", "target_id"))
    summary: str
    details: Dict[str, Any] = Field(default_factory=dict)
    createdAt: datetime = Field(..., validation_alias=AliasChoices("createdAt", "created_at"))


class ListAuditEventsResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    items: List[AuditEventResponse]
    total: int
    page: int = 1
    pageSize: int = Field(default=20, validation_alias=AliasChoices("pageSize", "page_size"))

