from datetime import datetime
from typing import List, Optional
from pydantic import AliasChoices, BaseModel, ConfigDict, Field
from app.schemas.review import HumanReviewResponse


# ----------------------------------------------------------------------
# Nested Input Schemas (for Create / Add operations)
# ----------------------------------------------------------------------

class CreateAlternativeInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    name: str = Field(..., min_length=1, max_length=256)
    description: Optional[str] = None
    origin: str = Field(default="user")


class CreateCriterionInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    name: str = Field(..., min_length=1, max_length=256)
    description: Optional[str] = None
    type: str = Field(default="benefit", description="'benefit' or 'cost'")
    weight: float = Field(..., description="Criterion weight")
    unit: Optional[str] = None
    minThreshold: Optional[float] = Field(default=None, validation_alias=AliasChoices("minThreshold", "min_threshold"))


class CreateEvidenceInput(BaseModel):
    """
    Evidence item creation input.
    Accepts both camelCase and snake_case property aliases.
    """
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    id: Optional[str] = None
    title: str = Field(..., min_length=1, max_length=256)
    source: str = Field(..., min_length=1, max_length=256)
    sourceType: str = Field(default="report", validation_alias=AliasChoices("sourceType", "source_type"))
    kind: str = Field(default="fact", description="'fact' or 'assumption'")
    verificationStatus: str = Field(default="unverified", validation_alias=AliasChoices("verificationStatus", "verification_status"))
    source_language: Optional[str] = Field(default=None, validation_alias=AliasChoices("source_language", "sourceLanguage"))
    translation_status: str = Field(default="original", validation_alias=AliasChoices("translation_status", "translationStatus"))
    originalText: Optional[str] = Field(default=None, validation_alias=AliasChoices("originalText", "original_text"))
    notes: Optional[str] = None
    url: Optional[str] = None
    date: Optional[str] = None


class CreateAnalysisRequest(BaseModel):
    """
    Create Analysis request payload.
    Supports hybrid casing: snake_case for multilingual fields and camelCase for domain fields.
    """
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    title: str = Field(..., min_length=1, max_length=256)
    description: Optional[str] = None
    objective: str = Field(..., min_length=1)
    category: str = Field(default="general")
    context: Optional[str] = None
    constraints: Optional[str] = None
    timeHorizon: Optional[str] = Field(default=None, validation_alias=AliasChoices("timeHorizon", "time_horizon"))

    # Multilingual snake_case fields with camelCase aliases
    input_language: Optional[str] = Field(default=None, validation_alias=AliasChoices("input_language", "inputLanguage"))
    document_language: Optional[str] = Field(default=None, validation_alias=AliasChoices("document_language", "documentLanguage"))
    analysis_language: Optional[str] = Field(default=None, validation_alias=AliasChoices("analysis_language", "analysisLanguage"))
    report_language: Optional[str] = Field(default=None, validation_alias=AliasChoices("report_language", "reportLanguage"))

    # Nested entities
    alternatives: List[CreateAlternativeInput] = Field(default_factory=list)
    criteria: List[CreateCriterionInput] = Field(default_factory=list)
    evidence: List[CreateEvidenceInput] = Field(default_factory=list)


# ----------------------------------------------------------------------
# Response Schemas (Strict camelCase for browser client)
# ----------------------------------------------------------------------

class AlternativeResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    description: Optional[str] = None
    origin: str


class CriterionResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    description: Optional[str] = None
    type: str
    weight: float
    unit: Optional[str] = None
    minThreshold: Optional[float] = Field(default=None, validation_alias=AliasChoices("minThreshold", "min_threshold"))


class EvidenceResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    title: str
    source: str
    sourceType: str = Field(..., validation_alias=AliasChoices("sourceType", "source_type"))
    kind: str
    verificationStatus: str = Field(..., validation_alias=AliasChoices("verificationStatus", "verification_status"))
    sourceLanguage: Optional[str] = Field(default=None, validation_alias=AliasChoices("sourceLanguage", "source_language"))
    translationStatus: str = Field(..., validation_alias=AliasChoices("translationStatus", "translation_status"))
    originalText: Optional[str] = Field(default=None, validation_alias=AliasChoices("originalText", "original_text"))
    notes: Optional[str] = None
    url: Optional[str] = None
    date: Optional[str] = None


class AnalysisResponse(BaseModel):
    """
    Standard analysis response entity formatted strictly in camelCase.
    Preserves invariant: evidence is always a non-null list.
    """
    model_config = ConfigDict(populate_by_name=True)

    id: str
    title: str
    description: Optional[str] = None
    objective: str
    category: str
    context: Optional[str] = None
    constraints: Optional[str] = None
    timeHorizon: Optional[str] = Field(default=None, validation_alias=AliasChoices("timeHorizon", "time_horizon"))
    status: str

    inputLanguage: Optional[str] = Field(default=None, validation_alias=AliasChoices("inputLanguage", "input_language"))
    documentLanguage: Optional[str] = Field(default=None, validation_alias=AliasChoices("documentLanguage", "document_language"))
    analysisLanguage: Optional[str] = Field(default=None, validation_alias=AliasChoices("analysisLanguage", "analysis_language"))
    reportLanguage: Optional[str] = Field(default=None, validation_alias=AliasChoices("reportLanguage", "report_language"))

    author: str
    authorId: str = Field(..., validation_alias=AliasChoices("authorId", "author_id"))
    version: int
    riskScore: float = Field(..., validation_alias=AliasChoices("riskScore", "risk_score"))
    requiresHumanReview: bool = Field(..., validation_alias=AliasChoices("requiresHumanReview", "requires_human_review"))
    createdAt: datetime = Field(..., validation_alias=AliasChoices("createdAt", "created_at"))
    updatedAt: datetime = Field(..., validation_alias=AliasChoices("updatedAt", "updated_at"))

    # Invariant: Evidence is ALWAYS a non-null array
    evidence: List[EvidenceResponse] = Field(default_factory=list)
    alternatives: List[AlternativeResponse] = Field(default_factory=list)
    criteria: List[CriterionResponse] = Field(default_factory=list)

    # Latest human review object if exists
    review: Optional[HumanReviewResponse] = None


class ListAnalysesResponse(BaseModel):
    """List analyses wrapper shape required by client analyses.ts."""
    items: List[AnalysisResponse]
    total: int


class SubmitResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    analysisId: str = Field(..., validation_alias=AliasChoices("analysisId", "analysis_id"))
    status: str
    submittedAt: datetime = Field(..., validation_alias=AliasChoices("submittedAt", "submitted_at"))
