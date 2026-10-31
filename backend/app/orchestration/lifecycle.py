"""
Multi-Agent Lifecycle Orchestration Service (ADR-009 Phase 3D).

Connects the complete decision intelligence lifecycle:
Analysis Submission -> Central Orchestrator -> Specialized Agents -> QA Validation -> Recommendation -> Human Review.

Key Architectural Guarantees:
1. Reuses existing agent implementations, contracts, and ADR-009 Central Orchestrator.
2. Supports conditional agent execution (e.g. GDAL terrain analysis for geospatial/logistics domains).
3. Preserves authorization, auditability, idempotency, and durable persistence.
4. Prevents autonomous approval and strictly prevents bypassing failed QA checks.
5. Separation of duties: Analysis author cannot review or approve their own analysis.
"""

from datetime import datetime, timezone
import time
import uuid
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.agents.registry import AgentRegistry, get_agent_registry
from app.core.exceptions import (
    AppException,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.models.analysis import Analysis, AnalysisStatus, DomainCategory
from app.models.audit import AuditEvent
from app.models.user import User, UserRole
from app.orchestration.contract import (
    TaskDependency,
    WorkflowExecution,
    WorkflowExecutionResult,
    WorkflowExecutionStatus,
    WorkflowTask,
    WorkflowTaskStatus,
)
from app.orchestration.dispatch_adapter import OrchestratorDispatchAdapter
from app.orchestration.planner import validate_task_dependencies
from app.orchestration.repository import WorkflowExecutionRepository
from app.orchestration.runner import DurableWorkflowRunner, InMemoryWorkflowRunner


class StageExecutionDetail(BaseModel):
    """Authoritative per-stage execution status and output for each of the 6 specialized agents."""
    model_config = ConfigDict(populate_by_name=True)

    stage_number: int = Field(..., alias="stageNumber")
    stage_key: str = Field(..., alias="stageKey")
    task_id: str = Field(..., alias="taskId")
    agent_id: str = Field(..., alias="agentId")
    agent_name: str = Field(..., alias="agentName")
    task_type: str = Field(..., alias="taskType")
    status: str = Field(..., description="'succeeded', 'failed', 'cancelled', 'skipped', 'running', 'pending'")
    error: Optional[str] = Field(default=None)
    data: Dict[str, Any] = Field(default_factory=dict)
    evidence_findings: List[Dict[str, Any]] = Field(default_factory=list, alias="evidenceFindings")
    provenance: Optional[Dict[str, Any]] = Field(default=None)
    completed_at: Optional[datetime] = Field(default=None, alias="completedAt")


class LifecycleExecutionResult(BaseModel):
    """Authoritative outcome of an end-to-end multi-agent analysis lifecycle."""
    model_config = ConfigDict(populate_by_name=True)

    analysis_id: str = Field(..., alias="analysisId")
    execution_id: str = Field(..., alias="executionId")
    correlation_id: str = Field(..., alias="correlationId")
    analysis_status: str = Field(..., alias="analysisStatus")
    workflow_status: str = Field(..., alias="workflowStatus")
    data_mode: str = Field(default="demo_simulation", alias="dataMode")
    is_simulated: bool = Field(default=True, alias="isSimulated")
    stages_executed: List[str] = Field(default_factory=list, alias="stagesExecuted")
    terrain_executed: bool = Field(default=False, alias="terrainExecuted")
    qa_status: str = Field(default="not_evaluated", alias="qaStatus")
    can_proceed_to_review: bool = Field(default=False, alias="canProceedToReview")
    blocking_qa_errors: List[Dict[str, Any]] = Field(default_factory=list, alias="blockingQaErrors")
    recommendation_status: Optional[str] = Field(default=None, alias="recommendationStatus")
    recommended_alternative: Optional[Dict[str, Any]] = Field(default=None, alias="recommendedAlternative")
    executive_summary: Optional[str] = Field(default=None, alias="executiveSummary")
    stage_results: List[StageExecutionDetail] = Field(default_factory=list, alias="stageResults")
    agent_outputs: Dict[str, Any] = Field(default_factory=dict, alias="agentOutputs")
    execution_log: List[str] = Field(default_factory=list, alias="executionLog")
    completed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), alias="completedAt")


class AnalysisLifecycleResultsResponse(BaseModel):
    """Read-only response wrapper for retrieving persisted multi-agent lifecycle results."""
    model_config = ConfigDict(populate_by_name=True)

    analysis_id: str = Field(..., alias="analysisId")
    analysis_status: str = Field(..., alias="analysisStatus")
    has_results: bool = Field(..., alias="hasResults")
    lifecycle_result: Optional[LifecycleExecutionResult] = Field(default=None, alias="lifecycleResult")


class AnalysisLifecycleOrchestrator:
    """
    Central Orchestrator integrating all six specialized agents under ADR-009:
    1. EvidenceRetrievalAgent
    2. TerrainAnalysisAgent (GDAL) [Conditional]
    3. BayesianRiskAssessmentAgent (PyMC)
    4. TradeOffAnalysisAgent
    5. ConsistencyQAAgent
    6. RecommendationSynthesisAgent
    """

    def __init__(
        self,
        registry: Optional[AgentRegistry] = None,
        dispatch_adapter: Optional[OrchestratorDispatchAdapter] = None,
        repository: Optional[WorkflowExecutionRepository] = None,
        session_factory: Optional[async_sessionmaker[AsyncSession]] = None,
    ):
        self._registry = registry or get_agent_registry()
        self._adapter = dispatch_adapter or OrchestratorDispatchAdapter()
        self._repo = repository or WorkflowExecutionRepository()
        self._session_factory = session_factory

    def should_execute_terrain(
        self,
        analysis: Analysis,
        explicit_flag: Optional[bool] = None,
    ) -> bool:
        """
        Determines whether TerrainAnalysisAgent should be conditionally executed.
        - True if caller explicitly enabled it.
        - True if domain category is geospatial/logistics/equipment readiness.
        - True if context or constraints contain geospatial terrain keywords or coordinates.
        - False otherwise.
        """
        if explicit_flag is not None:
            return explicit_flag

        geo_categories = {
            DomainCategory.EQUIPMENT_READINESS.value,
            DomainCategory.LOGISTICS.value,
        }
        if analysis.category in geo_categories:
            return True

        content_to_check = f"{analysis.context or ''} {analysis.constraints or ''} {analysis.objective or ''}".lower()
        geo_keywords = {"terrain", "elevation", "slope", "bounding_box", "coordinates", "gdal", "dem"}
        return any(kw in content_to_check for kw in geo_keywords)

    def build_lifecycle_dag(
        self,
        analysis: Analysis,
        current_user: User,
        correlation_id: str,
        include_terrain: Optional[bool] = None,
        synthetic_qa_flaw: Optional[Dict[str, Any]] = None,
    ) -> tuple[WorkflowExecution, bool]:
        """
        Builds the 6-stage (or 5-stage if terrain omitted) multi-agent workflow DAG.
        Returns (WorkflowExecution, terrain_included_boolean).
        """
        terrain_required = self.should_execute_terrain(analysis, explicit_flag=include_terrain)
        exec_id = f"exec-lifecycle-{analysis.id}-{int(time.time() * 1000) % 1000000}"

        tasks: List[WorkflowTask] = []

        # -----------------------------------------------------------------
        # Stage 1: Evidence Retrieval & Synthesis Agent
        # -----------------------------------------------------------------
        query_text = f"{analysis.title}. Objective: {analysis.objective}"
        serialized_evidence = [
            {
                "id": ev.id,
                "title": ev.title,
                "source": ev.source,
                "sourceType": ev.source_type,
                "kind": ev.kind,
                "verificationStatus": ev.verification_status,
                "originalText": ev.original_text,
                "notes": ev.notes,
            }
            for ev in (analysis.evidence_items or [])
        ]
        task_evidence = WorkflowTask(
            task_id="stage1-evidence-synthesis",
            agent_id="evidence-retrieval-agent",
            task_type="synthesize_evidence",
            parameters={
                "query": query_text,
                "maxResults": max(2, len(serialized_evidence) or 3),
                "minCredibility": "medium",
                "evidenceItems": serialized_evidence,
                "analysis_context": {
                    "analysisId": analysis.id,
                    "title": analysis.title,
                    "objective": analysis.objective,
                    "category": analysis.category,
                    "alternatives": [{"name": a.name} for a in (analysis.alternatives or [])],
                    "evidence": serialized_evidence,
                },
            },
            dependencies=[],
            status=WorkflowTaskStatus.PENDING,
        )
        tasks.append(task_evidence)

        # -----------------------------------------------------------------
        # Stage 2: Terrain Analysis Agent (GDAL) — CONDITIONAL
        # -----------------------------------------------------------------
        if terrain_required:
            task_terrain = WorkflowTask(
                task_id="stage2-terrain-analysis",
                agent_id="terrain-analysis-agent",
                task_type="analyze_terrain",
                parameters={
                    "cellSizeM": 30.0,
                    "slopeThresholdDeg": 15.0,
                    "isSimulated": True,
                    "dataMode": "demo_simulation",
                    "terrainSource": "canonical_demo_grid_simulation",
                    "boundingBox": {
                        "west": 14.250,
                        "south": 49.850,
                        "east": 14.350,
                        "north": 49.950,
                    },
                },
                dependencies=[],
                status=WorkflowTaskStatus.PENDING,
            )
            tasks.append(task_terrain)

        # -----------------------------------------------------------------
        # Stage 3: Bayesian Risk Assessment Agent (PyMC)
        # -----------------------------------------------------------------
        risk_dependencies = [
            TaskDependency(task_id="stage1-evidence-synthesis", required_status=WorkflowTaskStatus.SUCCEEDED)
        ]
        if terrain_required:
            risk_dependencies.append(
                TaskDependency(task_id="stage2-terrain-analysis", required_status=WorkflowTaskStatus.SUCCEEDED)
            )

        task_risk = WorkflowTask(
            task_id="stage3-bayesian-risk",
            agent_id="bayesian-risk-agent",
            task_type="assess_risk",
            parameters={
                "priorAlpha": 2.0,
                "priorBeta": 20.0,
                "trials": 50,
                "failures": 5,
                "criticalRiskThreshold": 0.15,
                "credibleIntervalMass": 0.95,
                "isSimulated": True,
                "dataMode": "demo_simulation",
                "observationSource": "synthetic_demo_observations",
            },
            dependencies=risk_dependencies,
            status=WorkflowTaskStatus.PENDING,
        )
        tasks.append(task_risk)

        # -----------------------------------------------------------------
        # Stage 4: Trade-Off Analysis Agent (MCDA: TOPSIS + WSM)
        # -----------------------------------------------------------------
        alternatives_param = [
            {"id": a.id, "name": a.name}
            for a in (analysis.alternatives or [])
        ]
        criteria_param = [
            {
                "id": c.id,
                "name": c.name,
                "weight": c.weight / 100.0 if c.weight > 1.0 else c.weight,
                "direction": "cost" if ("cost" in c.name.lower() or "risk" in c.name.lower()) else "benefit",
            }
            for c in (analysis.criteria or [])
        ]

        # Construct synthetic performance matrix based on alternatives and criteria
        perf_matrix: Dict[str, Dict[str, float]] = {}
        for idx, alt in enumerate(analysis.alternatives or []):
            perf_matrix[alt.id] = {}
            for c_idx, crit in enumerate(analysis.criteria or []):
                # Deterministic normalized scoring profile (DEMO / SIMULATION)
                val = 10.0 + (idx + 1) * 5.0 + (c_idx + 1) * 2.0
                perf_matrix[alt.id][crit.id] = float(val)

        task_tradeoff = WorkflowTask(
            task_id="stage4-tradeoff-analysis",
            agent_id="tradeoff-analysis-agent",
            task_type="evaluate_tradeoffs",
            parameters={
                "alternatives": alternatives_param,
                "criteria": criteria_param,
                "performanceMatrix": perf_matrix,
                "method": "both",
                "perturbationPercent": 0.20,
                "isSimulated": True,
                "dataMode": "demo_simulation",
                "matrixSource": "synthetic_demo_profile",
            },
            dependencies=[
                TaskDependency(task_id="stage1-evidence-synthesis", required_status=WorkflowTaskStatus.SUCCEEDED),
                TaskDependency(task_id="stage3-bayesian-risk", required_status=WorkflowTaskStatus.SUCCEEDED),
            ],
            status=WorkflowTaskStatus.PENDING,
        )
        tasks.append(task_tradeoff)

        # -----------------------------------------------------------------
        # Stage 5: Consistency & Quality Assurance Agent (QA Gate)
        # -----------------------------------------------------------------
        qa_dependencies = [
            TaskDependency(task_id="stage1-evidence-synthesis", required_status=WorkflowTaskStatus.SUCCEEDED),
            TaskDependency(task_id="stage3-bayesian-risk", required_status=WorkflowTaskStatus.SUCCEEDED),
            TaskDependency(task_id="stage4-tradeoff-analysis", required_status=WorkflowTaskStatus.SUCCEEDED),
        ]
        if terrain_required:
            qa_dependencies.append(
                TaskDependency(task_id="stage2-terrain-analysis", required_status=WorkflowTaskStatus.SUCCEEDED)
            )

        qa_parameters: Dict[str, Any] = {
            "resolve_upstream_outputs": True,
            "workflowOutputs": {},
        }
        if synthetic_qa_flaw:
            qa_parameters["workflowOutputs"] = synthetic_qa_flaw

        task_qa = WorkflowTask(
            task_id="stage5-quality-assurance",
            agent_id="consistency-qa-agent",
            task_type="audit_workflow_outputs",
            parameters=qa_parameters,
            dependencies=qa_dependencies,
            status=WorkflowTaskStatus.PENDING,
        )
        tasks.append(task_qa)

        # -----------------------------------------------------------------
        # Stage 6: Strategic Recommendation & Synthesis Agent
        # -----------------------------------------------------------------
        rec_dependencies = [
            TaskDependency(task_id="stage5-quality-assurance", required_status=WorkflowTaskStatus.SUCCEEDED),
        ]

        task_rec = WorkflowTask(
            task_id="stage6-recommendation-synthesis",
            agent_id="recommendation-synthesis-agent",
            task_type="generate_decision_briefing",
            parameters={
                "decisionContext": f"{analysis.title}: {analysis.objective}",
                "resolve_upstream_outputs": True,
                "workflowOutputs": {},
            },
            dependencies=rec_dependencies,
            status=WorkflowTaskStatus.PENDING,
        )
        tasks.append(task_rec)

        metadata = {
            "analysis_id": analysis.id,
            "user_id": current_user.id,
            "owner_id": current_user.id,
            "author": current_user.username,
            "triggered_by_user_id": current_user.id,
            "terrain_included": terrain_required,
            "stages_count": len(tasks),
        }

        workflow = WorkflowExecution(
            execution_id=exec_id,
            workflow_version="1.0.0",
            correlation_id=correlation_id,
            status=WorkflowExecutionStatus.PENDING,
            tasks=tasks,
            metadata=metadata,
        )

        validate_task_dependencies(tasks=workflow.tasks, registry=self._registry)
        return workflow, terrain_required

    async def execute_analysis_lifecycle(
        self,
        analysis_id: str,
        current_user: User,
        db: AsyncSession,
        correlation_id: Optional[str] = None,
        include_terrain: Optional[bool] = None,
        max_concurrency: int = 4,
        synthetic_qa_flaw: Optional[Dict[str, Any]] = None,
        use_durable_runner: bool = False,
    ) -> LifecycleExecutionResult:
        """
        Executes the authoritative complete multi-agent lifecycle:
        1. Validates caller authorization and analysis readiness.
        2. Dispatches Central Multi-Agent Orchestrator (ADR-009).
        3. Executes Specialized Agents (Evidence, Risk, Tradeoff, Terrain [conditional]).
        4. Enforces QA Validation Gate.
        5. Synthesizes Recommendation Briefing.
        6. Updates Analysis State:
           - If QA fails: Sets status to FAILED and BLOCKS human approval.
           - If QA passes: Sets status to AWAITING_REVIEW with attached findings.
        7. Records immutable AuditEvents at all boundaries.
        """
        # 1. Fetch analysis with row-level lock
        stmt = (
            select(Analysis)
            .options(
                selectinload(Analysis.alternatives),
                selectinload(Analysis.criteria),
                selectinload(Analysis.evidence_items),
                selectinload(Analysis.reviews),
            )
            .where(Analysis.id == analysis_id)
            .with_for_update()
        )
        res = await db.execute(stmt)
        analysis = res.scalars().first()
        if not analysis:
            raise NotFoundError("Analysis", analysis_id)

        # 2. Authorization Check (Author or Administrator)
        if analysis.author_id != current_user.id and current_user.role != UserRole.ADMINISTRATOR.value:
            raise ForbiddenError(
                "Access denied: Only the analysis author or an administrator can submit an analysis for multi-agent evaluation.",
                details={"authorId": analysis.author_id, "userId": current_user.id},
            )

        # 3. Entity Completeness Checks
        if not analysis.objective or not analysis.objective.strip():
            raise ValidationError("Analysis objective must not be empty upon submission.")
        if len(analysis.alternatives or []) < 2:
            raise ValidationError("Submission requires at least 2 alternatives for evaluation.")
        if len(analysis.criteria or []) < 1:
            raise ValidationError("Submission requires at least 1 evaluation criterion.")

        # 4. State validation
        if analysis.status == AnalysisStatus.REVIEWED.value:
            raise ConflictError(
                f"Analysis '{analysis_id}' is already finalized in status '{analysis.status}'.",
                details={"currentStatus": analysis.status},
            )

        # 5. Transition to processing
        analysis.status = AnalysisStatus.PROCESSING.value
        analysis.updated_at = datetime.now(timezone.utc)

        corr_id = correlation_id or f"corr-lifecycle-{uuid.uuid4().hex[:12]}"

        # Record submission audit event
        audit_submission = AuditEvent(
            event_type="ANALYSIS_SUBMISSION_ORCHESTRATED",
            actor_id=current_user.id,
            target_id=analysis_id,
            details={
                "correlationId": corr_id,
                "category": analysis.category,
                "alternativesCount": len(analysis.alternatives),
                "criteriaCount": len(analysis.criteria),
            },
            created_at=datetime.now(timezone.utc),
        )
        db.add(audit_submission)
        await db.commit()

        # 6. Build the DAG
        workflow, terrain_executed = self.build_lifecycle_dag(
            analysis=analysis,
            current_user=current_user,
            correlation_id=corr_id,
            include_terrain=include_terrain,
            synthetic_qa_flaw=synthetic_qa_flaw,
        )

        # 7. Select runner: Durable if requested and session factory available, else InMemory
        if use_durable_runner and self._session_factory:
            runner = DurableWorkflowRunner(
                session_factory=self._session_factory,
                repository=self._repo,
                dispatch_adapter=self._adapter,
                registry=self._registry,
                max_concurrency=max_concurrency,
            )
            wf_result: WorkflowExecutionResult = await runner.run(workflow)
        else:
            runner = InMemoryWorkflowRunner(
                dispatch_adapter=self._adapter,
                registry=self._registry,
                max_concurrency=max_concurrency,
            )
            wf_result: WorkflowExecutionResult = await runner.run(workflow, db=None)

        # 8. Evaluate Stage Outcomes & Construct Authoritative Six-Agent Results
        stages_executed = [t.task_id for t in wf_result.tasks]
        task_by_id: Dict[str, WorkflowTask] = {t.task_id: t for t in wf_result.tasks}

        canonical_stages = [
            (1, "evidence", "stage1-evidence-synthesis", "evidence-retrieval-agent", "Evidence Retrieval & Synthesis Agent", "synthesize_evidence"),
            (2, "terrain", "stage2-terrain-analysis", "terrain-analysis-agent", "Terrain & Geospatial Analysis Agent", "analyze_terrain"),
            (3, "risk", "stage3-bayesian-risk", "bayesian-risk-agent", "Bayesian Uncertainty & Risk Assessment Agent", "assess_risk"),
            (4, "tradeoff", "stage4-tradeoff-analysis", "tradeoff-analysis-agent", "Trade-Off & Multi-Criteria Decision Analysis Agent", "evaluate_tradeoffs"),
            (5, "qa", "stage5-quality-assurance", "consistency-qa-agent", "Consistency & Quality Assurance Agent", "audit_workflow_outputs"),
            (6, "recommendation", "stage6-recommendation-synthesis", "recommendation-synthesis-agent", "Strategic Recommendation & Synthesis Agent", "generate_decision_briefing"),
        ]

        stage_results: List[StageExecutionDetail] = []
        agent_outputs: Dict[str, Any] = {}

        for stage_num, stage_key, t_id, ag_id, ag_name, default_ttype in canonical_stages:
            t_obj = task_by_id.get(t_id)
            if t_obj is None:
                # Stage was conditionally skipped (e.g. GDAL terrain in non-geospatial domain)
                detail = StageExecutionDetail(
                    stageNumber=stage_num,
                    stageKey=stage_key,
                    taskId=t_id,
                    agentId=ag_id,
                    agentName=ag_name,
                    taskType=default_ttype,
                    status="skipped",
                    error=None,
                    data={},
                    evidenceFindings=[],
                    provenance=None,
                    completedAt=None,
                )
            else:
                res_obj = t_obj.result
                resp_obj = res_obj.response if res_obj else None
                raw_data = dict(resp_obj.data) if (resp_obj and resp_obj.data) else {}
                ev_findings = (
                    [f.model_dump(mode="json", by_alias=True) for f in resp_obj.evidence_findings]
                    if (resp_obj and resp_obj.evidence_findings)
                    else []
                )
                prov_dict = (
                    resp_obj.provenance.model_dump(mode="json", by_alias=True)
                    if (resp_obj and resp_obj.provenance)
                    else None
                )
                detail = StageExecutionDetail(
                    stageNumber=stage_num,
                    stageKey=stage_key,
                    taskId=t_obj.task_id,
                    agentId=t_obj.agent_id,
                    agentName=ag_name,
                    taskType=t_obj.task_type,
                    status=t_obj.status.value,
                    error=res_obj.error if res_obj else None,
                    data=raw_data,
                    evidenceFindings=ev_findings,
                    provenance=prov_dict,
                    completedAt=res_obj.completed_at if res_obj else None,
                )

            stage_results.append(detail)
            serialized_detail = detail.model_dump(mode="json", by_alias=True)
            agent_outputs[stage_key] = serialized_detail
            agent_outputs[ag_id] = serialized_detail

        qa_task = task_by_id.get("stage5-quality-assurance")
        rec_task = task_by_id.get("stage6-recommendation-synthesis")
        risk_task = task_by_id.get("stage3-bayesian-risk")

        qa_data = qa_task.result.response.data if (qa_task and qa_task.result and qa_task.result.response) else {}
        rec_data = rec_task.result.response.data if (rec_task and rec_task.result and rec_task.result.response) else {}
        risk_data = risk_task.result.response.data if (risk_task and risk_task.result and risk_task.result.response) else {}

        qa_status = str(qa_data.get("overallStatus", "not_evaluated")).lower()
        can_proceed_qa = bool(qa_data.get("canProceedToDecision", False))
        blocking_errors = [f for f in qa_data.get("findings", []) if f.get("severity") == "error"]

        rec_status = rec_data.get("recommendationStatus")
        recommended_alt = rec_data.get("recommendedAlternative")
        exec_summary = rec_data.get("executiveSummary")

        # 9. Enforce QA Gate & Prevent Autonomous Approval
        now = datetime.now(timezone.utc)
        qa_blocked = (
            qa_status == "failed"
            or not can_proceed_qa
            or len(blocking_errors) > 0
            or rec_status == "blocked_by_qa_gates"
            or wf_result.status != WorkflowExecutionStatus.COMPLETED
        )

        # Refresh analysis for update
        stmt_update = select(Analysis).where(Analysis.id == analysis_id)
        analysis_locked = (await db.execute(stmt_update)).scalars().one()

        # Record sequential agent execution audit events
        for task in wf_result.tasks:
            if task.result and task.result.response:
                audit_agent = AuditEvent(
                    event_type="AGENT_EXECUTED",
                    actor_id=current_user.id,
                    target_id=analysis_id,
                    details={
                        "agentId": task.agent_id,
                        "taskId": task.task_id,
                        "status": task.result.status.value,
                        "executionId": workflow.execution_id,
                    },
                    created_at=now,
                )
                db.add(audit_agent)

        if qa_blocked:
            # QA FAILED: Prevent approval, set status to FAILED with audit event
            analysis_locked.status = AnalysisStatus.FAILED.value
            analysis_locked.requires_human_review = True
            analysis_locked.updated_at = now
        else:
            # QA PASSED: Transition to AWAITING_REVIEW for human authorization
            analysis_locked.status = AnalysisStatus.AWAITING_REVIEW.value
            analysis_locked.requires_human_review = True
            analysis_locked.updated_at = now

            # Update risk score if Bayesian risk was computed
            if risk_data and "posteriorMean" in risk_data:
                analysis_locked.risk_score = float(risk_data["posteriorMean"])

        is_simulated_lifecycle = any(
            bool(st.data.get("isSimulated", False))
            or str(st.data.get("dataMode", "")).lower() == "demo_simulation"
            for st in stage_results
            if isinstance(st.data, dict)
        )
        lifecycle_data_mode = "demo_simulation" if is_simulated_lifecycle else "verified_real_data"

        lifecycle_result = LifecycleExecutionResult(
            analysisId=analysis_id,
            executionId=workflow.execution_id,
            correlationId=corr_id,
            analysisStatus=analysis_locked.status,
            workflowStatus=wf_result.status.value,
            dataMode=lifecycle_data_mode,
            isSimulated=is_simulated_lifecycle,
            stagesExecuted=stages_executed,
            terrainExecuted=terrain_executed,
            qaStatus=qa_status,
            canProceedToReview=not qa_blocked,
            blockingQaErrors=blocking_errors,
            recommendationStatus=rec_status,
            recommendedAlternative=recommended_alt,
            executiveSummary=exec_summary,
            stageResults=stage_results,
            agentOutputs=agent_outputs,
            executionLog=wf_result.execution_log,
            completedAt=now,
        )

        serialized_lifecycle = lifecycle_result.model_dump(mode="json", by_alias=True)

        if qa_blocked:
            audit_qa_fail = AuditEvent(
                event_type="QA_GATE_REJECTED",
                actor_id=current_user.id,
                target_id=analysis_id,
                details={
                    "executionId": workflow.execution_id,
                    "correlationId": corr_id,
                    "qaStatus": qa_status,
                    "blockingErrorsCount": len(blocking_errors),
                    "blockingErrors": blocking_errors,
                    "recommendationStatus": rec_status,
                    "governanceAction": "PREVENTED_APPROVAL_AUTONOMOUS_OR_HUMAN",
                    "lifecycleResult": serialized_lifecycle,
                },
                created_at=now,
            )
            db.add(audit_qa_fail)
        else:
            audit_qa_pass = AuditEvent(
                event_type="QA_GATE_VERIFIED",
                actor_id=current_user.id,
                target_id=analysis_id,
                details={
                    "executionId": workflow.execution_id,
                    "correlationId": corr_id,
                    "qaStatus": qa_status,
                    "recommendationStatus": rec_status,
                    "recommendedAlternative": recommended_alt.get("name") if recommended_alt else None,
                    "riskScore": analysis_locked.risk_score,
                    "lifecycleResult": serialized_lifecycle,
                },
                created_at=now,
            )
            db.add(audit_qa_pass)

        await db.commit()

        return lifecycle_result

    async def get_latest_lifecycle_result(
        self,
        analysis_id: str,
        current_user: User,
        db: AsyncSession,
    ) -> AnalysisLifecycleResultsResponse:
        """
        Retrieves the latest authoritative multi-agent lifecycle result for an analysis.
        Enforces object-level authorization and role restrictions:
        - Analysis author (analyst): permitted for own analyses only.
        - Independent reviewer / administrator: permitted for review & governance oversight.
        - Other analysts or unrecognized roles: rejected with 403 ForbiddenError.
        Raises NotFoundError if the analysis does not exist.
        """
        stmt_anl = select(Analysis).where(Analysis.id == analysis_id)
        analysis = (await db.execute(stmt_anl)).scalars().first()
        if not analysis:
            raise NotFoundError("Analysis", analysis_id)

        allowed_roles = {
            UserRole.ANALYST.value,
            UserRole.REVIEWER.value,
            UserRole.ADMINISTRATOR.value,
        }
        if current_user.role not in allowed_roles:
            raise ForbiddenError(
                f"Role '{current_user.role}' is not permitted to access analysis lifecycle results.",
                details={"requiredRoles": sorted(allowed_roles), "currentRole": current_user.role},
            )

        if (
            current_user.role == UserRole.ANALYST.value
            and analysis.author_id != current_user.id
        ):
            raise ForbiddenError(
                "Object-level authorization denied: Analysts may only access lifecycle results for analyses they authored.",
                details={
                    "analysisId": analysis.id,
                    "authorId": analysis.author_id,
                    "userId": current_user.id,
                },
            )

        if (
            current_user.role == UserRole.REVIEWER.value
            and analysis.author_id != current_user.id
            and analysis.status == AnalysisStatus.DRAFT.value
            and (analysis.version or 1) <= 1
        ):
            raise ForbiddenError(
                "Object-level authorization denied: Reviewers may only access submitted analyses, not private unsubmitted drafts.",
                details={
                    "analysisId": analysis.id,
                    "status": analysis.status,
                    "version": analysis.version,
                },
            )

        stmt_audit = (
            select(AuditEvent)
            .where(
                AuditEvent.target_id == analysis_id,
                AuditEvent.event_type.in_(["QA_GATE_VERIFIED", "QA_GATE_REJECTED"]),
            )
            .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        )
        latest_event = (await db.execute(stmt_audit)).scalars().first()
        if not latest_event or not isinstance(latest_event.details, dict):
            return AnalysisLifecycleResultsResponse(
                analysisId=analysis.id,
                analysisStatus=analysis.status,
                hasResults=False,
                lifecycleResult=None,
            )

        stored_result = latest_event.details.get("lifecycleResult")
        if isinstance(stored_result, dict):
            parsed = LifecycleExecutionResult.model_validate(stored_result)
            # Keep analysisStatus synchronized with current authoritative DB status
            parsed.analysis_status = analysis.status
            return AnalysisLifecycleResultsResponse(
                analysisId=analysis.id,
                analysisStatus=analysis.status,
                hasResults=True,
                lifecycleResult=parsed,
            )

        return AnalysisLifecycleResultsResponse(
            analysisId=analysis.id,
            analysisStatus=analysis.status,
            hasResults=False,
            lifecycleResult=None,
        )


default_lifecycle_orchestrator = AnalysisLifecycleOrchestrator()


def get_lifecycle_orchestrator() -> AnalysisLifecycleOrchestrator:
    """FastAPI dependency yielding the singleton AnalysisLifecycleOrchestrator."""
    return default_lifecycle_orchestrator
