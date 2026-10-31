import time
from typing import Any, Dict, List
from app.agents.contract import (
    AgentEvidenceFinding,
    AgentLimits,
    AgentManifest,
    AgentTaskError,
    AgentTaskProvenance,
    AgentTaskRequest,
    AgentTaskResponse,
    BaseAgent,
)


class EvidenceRetrievalAgent(BaseAgent):
    """
    Approved Phase 1 Agent: Evidence Retrieval & Synthesis Agent.
    Conforms strictly to Section D & K.1.7 of the Backend Implementation Blueprint.
    Extracts, verifies, and synthesizes technical defense specifications,
    sensor reports, and open-source data into structured evidence findings.
    """

    def __init__(self):
        self._manifest = AgentManifest(
            id="evidence-retrieval-agent",
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="evidence",
            name="Evidence Retrieval & Synthesis Agent",
            description=(
                "Extracts, verifies, and synthesizes technical defense specifications, "
                "sensor reports, and domain evidence into structured findings for decision evaluation."
            ),
            capabilities=[
                "evidence_retrieval",
                "source_verification",
                "claim_synthesis",
                "credibility_scoring",
            ],
            supported_task_types=["extract_evidence", "synthesize_evidence"],
            input_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Specific query or focus area for evidence collection"},
                    "maxResults": {"type": "integer", "minimum": 1, "maximum": 50, "default": 5},
                    "minCredibility": {"type": "string", "enum": ["high", "medium", "low"], "default": "medium"},
                },
                "additionalProperties": True,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "summary": {"type": "string"},
                    "findingsCount": {"type": "integer"},
                    "sourcesQueried": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["summary", "findingsCount", "sourcesQueried"],
                "additionalProperties": True,
            },
            limits=AgentLimits(
                default_timeout_seconds=15.0,
                max_timeout_seconds=30.0,
                max_retries=3,
            ),
        )

    @property
    def manifest(self) -> AgentManifest:
        return self._manifest

    async def check_readiness(self) -> bool:
        """Readiness probe verifying operational state."""
        return True

    async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
        """
        Directly executes evidence retrieval and synthesis without orchestration.
        Pure stateless function driven by request parameters and analysis context.
        """
        start_time = time.perf_counter()

        # Validate task type against declared manifest
        if request.task_type not in self._manifest.supported_task_types:
            elapsed_ms = int((time.perf_counter() - start_time) * 1000)
            return AgentTaskResponse(
                task_id=request.context.task_id,
                agent_id=self._manifest.id,
                agent_version=self._manifest.implementation_version,
                status="failed",
                data={},
                evidence_findings=[],
                provenance=AgentTaskProvenance(processing_time_ms=elapsed_ms),
                error=AgentTaskError(
                    code="UNSUPPORTED_TASK_TYPE",
                    message=(
                        f"Agent '{self._manifest.id}' does not support task type '{request.task_type}'. "
                        f"Supported: {self._manifest.supported_task_types}"
                    ),
                    is_retryable=False,
                ),
            )

        params = request.parameters or {}
        max_results = min(int(params.get("maxResults", 5)), 50)
        min_credibility = params.get("minCredibility", "medium")
        search_query = params.get("query")
        require_real_data = bool(
            params.get("requireRealData", False)
            or params.get("executionMode") == "verified_real_data"
            or params.get("allowSimulation") is False
        )

        # Extract context if supplied
        context = request.analysis_context or params.get("analysis_context") or {}
        title = context.get("title", search_query or "Strategic Assessment")
        alternatives = context.get("alternatives", [])
        criteria = context.get("criteria", [])

        # Inspect actual supplied evidence records (from parameters or analysis_context)
        raw_evidence_records: List[Dict[str, Any]] = []
        for candidate in (
            params.get("evidenceItems"),
            params.get("evidence"),
            context.get("evidenceItems"),
            context.get("evidence"),
        ):
            if isinstance(candidate, list) and len(candidate) > 0:
                raw_evidence_records = [item for item in candidate if isinstance(item, dict)]
                break

        verified_records = [
            rec
            for rec in raw_evidence_records
            if str(rec.get("verificationStatus", rec.get("verification_status", ""))).lower() == "verified"
            and str(rec.get("title", "")).strip()
            and str(rec.get("source", "")).strip()
        ]
        unverified_records = [
            rec
            for rec in raw_evidence_records
            if rec not in verified_records
            and str(rec.get("title", "")).strip()
            and str(rec.get("source", "")).strip()
        ]

        credibility_rank = {"high": 3, "medium": 2, "low": 1}
        min_rank = credibility_rank.get(min_credibility, 2)

        # ------------------------------------------------------------------
        # MODE 1: VERIFIED / REAL-DATA ANALYSIS (Actual verified records exist)
        # ------------------------------------------------------------------
        if len(verified_records) > 0:
            findings: List[AgentEvidenceFinding] = []
            sources_queried: List[str] = []
            for rec in verified_records:
                rec_title = str(rec.get("title")).strip()
                rec_source = str(rec.get("source")).strip()
                rec_type = str(rec.get("sourceType", rec.get("source_type", "report"))).strip() or "report"
                rec_excerpt = rec.get("originalText", rec.get("original_text"))
                if rec_source not in sources_queried:
                    sources_queried.append(rec_source)
                findings.append(
                    AgentEvidenceFinding(
                        title=rec_title,
                        source=rec_source,
                        source_type=rec_type,
                        credibility="high",
                        confidence_score=0.92,
                        key_findings=[
                            f"Verified source record '{rec_title}' attributed to '{rec_source}'.",
                        ],
                        raw_excerpt=str(rec_excerpt) if rec_excerpt else f"Verified source entry: {rec_title} ({rec_source}).",
                    )
                )

            filtered_findings = [
                f for f in findings if credibility_rank.get(f.credibility, 1) >= min_rank
            ][:max_results]
            elapsed_ms = int((time.perf_counter() - start_time) * 1000)

            serialized_findings = [
                {
                    **f.model_dump(by_alias=True),
                    "isSimulated": False,
                    "verificationStatus": "verified",
                    "dataMode": "verified_real_data",
                }
                for f in filtered_findings
            ]
            output_data = {
                "summary": f"Synthesized {len(filtered_findings)} user-supplied verified evidence record(s) for '{title}'.",
                "findingsCount": len(filtered_findings),
                "sourcesQueried": sources_queried,
                "dataMode": "verified_real_data",
                "isSimulated": False,
                "verificationStatus": "verified",
                "findings": serialized_findings,
            }
            return AgentTaskResponse(
                task_id=request.context.task_id,
                agent_id=self._manifest.id,
                agent_version=self._manifest.implementation_version,
                status="succeeded",
                data=output_data,
                evidence_findings=filtered_findings,
                provenance=AgentTaskProvenance(
                    model_identifier="verified-source-evidence-synthesis-v1",
                    processing_time_ms=elapsed_ms,
                    sources_queried=sources_queried,
                ),
            )

        # ------------------------------------------------------------------
        # MODE 2: UNVERIFIED USER RECORDS (Present but not marked verified)
        # ------------------------------------------------------------------
        if len(unverified_records) > 0 and not require_real_data:
            findings = []
            sources_queried = []
            for rec in unverified_records[:max_results]:
                rec_title = str(rec.get("title")).strip()
                rec_source = str(rec.get("source")).strip()
                rec_type = str(rec.get("sourceType", rec.get("source_type", "report"))).strip() or "report"
                if rec_source not in sources_queried:
                    sources_queried.append(rec_source)
                findings.append(
                    AgentEvidenceFinding(
                        title=f"[UNVERIFIED] {rec_title}",
                        source=rec_source,
                        source_type=rec_type,
                        credibility="low",
                        confidence_score=0.55,
                        key_findings=[
                            f"Unverified source record '{rec_title}' supplied by user; pending independent verification.",
                        ],
                        raw_excerpt=rec.get("originalText", rec.get("original_text")),
                    )
                )
            elapsed_ms = int((time.perf_counter() - start_time) * 1000)
            serialized_findings = [
                {
                    **f.model_dump(by_alias=True),
                    "isSimulated": False,
                    "verificationStatus": "unverified",
                    "dataMode": "incomplete_unverified",
                }
                for f in findings
            ]
            output_data = {
                "summary": f"Processed {len(findings)} unverified evidence record(s) for '{title}' (verification incomplete).",
                "findingsCount": len(findings),
                "sourcesQueried": sources_queried,
                "dataMode": "incomplete_unverified",
                "isSimulated": False,
                "verificationStatus": "incomplete_unverified",
                "findings": serialized_findings,
            }
            return AgentTaskResponse(
                task_id=request.context.task_id,
                agent_id=self._manifest.id,
                agent_version=self._manifest.implementation_version,
                status="succeeded",
                data=output_data,
                evidence_findings=findings,
                provenance=AgentTaskProvenance(
                    model_identifier="unverified-source-evidence-passthrough-v1",
                    processing_time_ms=elapsed_ms,
                    sources_queried=sources_queried,
                ),
            )

        # ------------------------------------------------------------------
        # MODE 3: FAIL-CLOSED WHEN REAL DATA IS REQUIRED BUT MISSING
        # ------------------------------------------------------------------
        if require_real_data:
            elapsed_ms = int((time.perf_counter() - start_time) * 1000)
            return AgentTaskResponse(
                task_id=request.context.task_id,
                agent_id=self._manifest.id,
                agent_version=self._manifest.implementation_version,
                status="failed",
                data={
                    "summary": "Real-data analysis requires verified evidence records; none were provided.",
                    "findingsCount": 0,
                    "sourcesQueried": [],
                    "dataMode": "incomplete_unverified",
                    "isSimulated": False,
                    "verificationStatus": "incomplete_unverified",
                    "findings": [],
                },
                evidence_findings=[],
                provenance=AgentTaskProvenance(
                    model_identifier="verified-source-evidence-synthesis-v1",
                    processing_time_ms=elapsed_ms,
                    sources_queried=[],
                ),
                error=AgentTaskError(
                    code="MISSING_VERIFIED_EVIDENCE",
                    message=(
                        "Verified real-data analysis mode requires at least one verified source document "
                        "or evidence record; refusing to fabricate synthetic findings."
                    ),
                    is_retryable=False,
                ),
            )

        # ------------------------------------------------------------------
        # MODE 4: DEMO / SIMULATION FALLBACK (Explicitly labeled synthetic)
        # ------------------------------------------------------------------
        sources_queried = [
            "DEMO / SIMULATION — Illustrative Baseline Template (No External Source Queried)",
        ]

        findings = [
            AgentEvidenceFinding(
                title=f"[DEMO / SIMULATION] Illustrative Scenario Context: {title}",
                source=sources_queried[0],
                source_type="simulation_template",
                credibility="high" if min_credibility == "high" else "medium",
                confidence_score=0.75,
                key_findings=[
                    f"[DEMO / SIMULATION] Illustrative baseline generated for '{title}'; no external source documents were queried or verified.",
                ],
                raw_excerpt="[DEMO / SIMULATION] Synthetic placeholder excerpt for pipeline demonstration only.",
            )
        ]

        if alternatives and len(alternatives) >= 2:
            alt0_name = alternatives[0].get("name", "Alternative Alpha")
            alt1_name = alternatives[1].get("name", "Alternative Beta")
            findings.append(
                AgentEvidenceFinding(
                    title=f"[DEMO / SIMULATION] Illustrative Comparison Profile: {alt0_name} vs {alt1_name}",
                    source=sources_queried[0],
                    source_type="simulation_template",
                    credibility="high" if min_credibility == "high" else "medium",
                    confidence_score=0.72,
                    key_findings=[
                        f"[DEMO / SIMULATION] Synthetic comparison template between {alt0_name} and {alt1_name}; not derived from verified field trials.",
                    ],
                    raw_excerpt=f"[DEMO / SIMULATION] Illustrative comparison profile for {alt0_name} and {alt1_name}.",
                )
            )

        if criteria and len(criteria) >= 1:
            crit0_name = criteria[0].get("name", "Key Performance Criterion")
            findings.append(
                AgentEvidenceFinding(
                    title=f"[DEMO / SIMULATION] Illustrative Criterion Note: '{crit0_name}'",
                    source=sources_queried[0],
                    source_type="simulation_template",
                    credibility="medium",
                    confidence_score=0.68,
                    key_findings=[
                        f"[DEMO / SIMULATION] Synthetic placeholder note for criterion '{crit0_name}'; not externally verified.",
                    ],
                    raw_excerpt=f"[DEMO / SIMULATION] Illustrative criterion note for {crit0_name}.",
                )
            )

        filtered_findings = [f for f in findings if credibility_rank.get(f.credibility, 1) >= min_rank][:max_results]
        elapsed_ms = int((time.perf_counter() - start_time) * 1000)

        serialized_findings = [
            {
                **f.model_dump(by_alias=True),
                "isSimulated": True,
                "verificationStatus": "simulated_unverified",
                "dataMode": "demo_simulation",
            }
            for f in filtered_findings
        ]

        output_data = {
            "summary": (
                f"[DEMO / SIMULATION] Generated {len(filtered_findings)} illustrative simulation item(s) "
                f"for '{title}' (no external sources queried or verified)."
            ),
            "findingsCount": len(filtered_findings),
            "sourcesQueried": sources_queried,
            "dataMode": "demo_simulation",
            "isSimulated": True,
            "verificationStatus": "simulated_unverified",
            "findings": serialized_findings,
        }

        return AgentTaskResponse(
            task_id=request.context.task_id,
            agent_id=self._manifest.id,
            agent_version=self._manifest.implementation_version,
            status="succeeded",
            data=output_data,
            evidence_findings=filtered_findings,
            provenance=AgentTaskProvenance(
                model_identifier="demo-simulation-evidence-template-v1",
                processing_time_ms=elapsed_ms,
                sources_queried=sources_queried,
            ),
        )
