from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class AgentLimits(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    default_timeout_seconds: float = Field(default=15.0, alias="defaultTimeoutSeconds")
    max_timeout_seconds: float = Field(default=30.0, alias="maxTimeoutSeconds")
    max_retries: int = Field(default=3, alias="maxRetries")


class AgentManifest(BaseModel):
    """
    Standard metadata and capability definition for a registered agent.
    Conforms to Section D of the Backend & Agent Implementation Blueprint.
    """
    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(description="Globally unique agent slug identifier (e.g., 'evidence-retrieval-agent')")
    contract_version: str = Field(default="1.0.0", alias="contractVersion")
    implementation_version: str = Field(default="1.0.0", alias="implementationVersion")
    category: str = Field(description="Category: 'evidence', 'document', 'risk', 'decision', 'report', 'qa'")
    name: str = Field(description="Human-readable display name")
    description: str = Field(description="Detailed scope and purpose of the agent")
    capabilities: List[str] = Field(default_factory=list, description="Declared capabilities")
    supported_task_types: List[str] = Field(default_factory=list, alias="supportedTaskTypes")
    input_schema: Dict[str, Any] = Field(default_factory=dict, alias="inputSchema")
    output_schema: Dict[str, Any] = Field(default_factory=dict, alias="outputSchema")
    limits: AgentLimits = Field(default_factory=AgentLimits)


class AgentExecutionContext(BaseModel):
    """Contextual metadata injected for each direct execution invocation."""
    model_config = ConfigDict(populate_by_name=True)

    correlation_id: str = Field(alias="correlationId")
    task_id: str = Field(alias="taskId")
    analysis_id: Optional[str] = Field(default=None, alias="analysisId")
    triggered_by_user_id: str = Field(alias="triggeredByUserId")
    deadline_utc: Optional[str] = Field(default=None, alias="deadlineUtc")


class AgentEvidenceFinding(BaseModel):
    """Structured evidence entity returned by evidence-producing agents."""
    model_config = ConfigDict(populate_by_name=True)

    title: str
    source: str
    source_type: str = Field(default="report", alias="sourceType")
    url: Optional[str] = None
    published_date: Optional[str] = Field(default=None, alias="publishedDate")
    credibility: str = Field(default="medium", description="'high', 'medium', or 'low'")
    confidence_score: float = Field(default=0.85, alias="confidenceScore")
    key_findings: List[str] = Field(default_factory=list, alias="keyFindings")
    raw_excerpt: Optional[str] = Field(default=None, alias="rawExcerpt")


class AgentTaskProvenance(BaseModel):
    """Execution provenance, model information, and performance telemetry."""
    model_config = ConfigDict(populate_by_name=True)

    model_identifier: Optional[str] = Field(default="deterministic-rule-engine", alias="modelIdentifier")
    processing_time_ms: int = Field(default=0, alias="processingTimeMs")
    sources_queried: List[str] = Field(default_factory=list, alias="sourcesQueried")


class AgentTaskError(BaseModel):
    """Structured failure representation for predictable client error handling."""
    model_config = ConfigDict(populate_by_name=True)

    code: str
    message: str
    is_retryable: bool = Field(default=False, alias="isRetryable")
    details: Optional[Dict[str, Any]] = None


class AgentTaskRequest(BaseModel):
    """Contract for directly dispatching a task to an agent."""
    model_config = ConfigDict(populate_by_name=True)

    task_type: str = Field(alias="taskType")
    context: AgentExecutionContext
    parameters: Dict[str, Any] = Field(default_factory=dict)
    analysis_context: Optional[Dict[str, Any]] = Field(default=None, alias="analysisContext")


class AgentTaskResponse(BaseModel):
    """Standardized output returned upon agent task execution."""
    model_config = ConfigDict(populate_by_name=True)

    task_id: str = Field(alias="taskId")
    agent_id: str = Field(alias="agentId")
    agent_version: str = Field(alias="agentVersion")
    status: str = Field(description="'succeeded' or 'failed'")
    data: Dict[str, Any] = Field(default_factory=dict)
    evidence_findings: List[AgentEvidenceFinding] = Field(default_factory=list, alias="evidenceFindings")
    provenance: AgentTaskProvenance = Field(default_factory=AgentTaskProvenance)
    error: Optional[AgentTaskError] = None


class BaseAgent(ABC):
    """
    Abstract interface that all registered agents must implement.
    Guarantees pure task execution without internal orchestration or chaining.
    """

    @property
    @abstractmethod
    def manifest(self) -> AgentManifest:
        """Returns the static manifest and schemas for this agent."""
        pass

    @abstractmethod
    async def check_readiness(self) -> bool:
        """Health and readiness probe."""
        pass

    @abstractmethod
    async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
        """
        Executes the requested task directly and returns validated structured output.
        Must NOT delegate to other agents or invoke an orchestrator.
        """
        pass
