"""
Strategic Recommendation & Synthesis Agent.

Approved Decision Intelligence Agent: RecommendationSynthesisAgent.
Category: 'report'

Synthesizes evidence, geospatial terrain, Bayesian risk, MCDA trade-offs,
and QA validation into a structured, explainable decision-support briefing:
1. Clearly distinguishes facts, assumptions, uncertainties, and recommendations.
2. Preserves full traceability to underlying agent outputs.
3. Strictly respects QA blocking gates; NEVER issues an authoritative recommendation when QA fails.
4. Does not invent evidence or claim certainty unsupported by empirical data.
5. Enforces human review requirements for consequential decisions.
"""

import time
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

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


class FactItem(BaseModel):
    statement: str
    source_agent: str = Field(alias="sourceAgent")
    source_title: str = Field(alias="sourceTitle")
    credibility: str = Field(default="high")


class UncertaintyItem(BaseModel):
    metric: str
    description: str
    quantified_value: Any = Field(alias="quantifiedValue")
    source_agent: str = Field(alias="sourceAgent")
    source_field: str = Field(alias="sourceField")


class RecommendationSynthesisAgent(BaseAgent):
    """
    Approved Decision Intelligence Agent: Strategic Recommendation & Synthesis Agent.
    Category: 'report'

    Synthesizes upstream multi-agent intelligence into structured decision briefings
    for senior leadership, guaranteeing traceability, uncertainty transparency,
    and strict compliance with quality assurance gates.
    """

    def __init__(self):
        self._manifest = AgentManifest(
            id="recommendation-synthesis-agent",
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="report",
            name="Strategic Recommendation & Synthesis Agent",
            description=(
                "Synthesizes multi-agent analytical outputs (evidence, terrain, Bayesian risk, "
                "MCDA trade-offs, and QA verification) into an authoritative, structured decision-support "
                "briefing with explicit distinction between facts, assumptions, uncertainties, and recommendations."
            ),
            capabilities=[
                "decision_briefing_synthesis",
                "multi_criteria_recommendation",
                "uncertainty_and_risk_communication",
                "evidence_traceability_mapping",
                "qa_gate_enforcement",
            ],
            supported_task_types=[
                "synthesize_recommendations",
                "generate_decision_briefing",
                "synthesize_decision_memo",
            ],
            input_schema={
                "type": "object",
                "properties": {
                    "workflowOutputs": {
                        "type": "object",
                        "description": "Multi-agent task outputs including evidence, risk, tradeoff, terrain, and qa",
                    },
                    "decisionContext": {
                        "type": "string",
                        "description": "Contextual description of the strategic decision or mission problem",
                    },
                    "analysisParameters": {
                        "type": "object",
                        "description": "Optional policy constraints or weighting preferences",
                    },
                },
                "required": ["workflowOutputs"],
                "additionalProperties": True,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "recommendationStatus": {
                        "type": "string",
                        "enum": ["verified_recommendation", "conditional_recommendation", "blocked_by_qa_gates"],
                    },
                    "canProceedToAuthorization": {"type": "boolean"},
                    "executiveSummary": {"type": "string"},
                    "recommendedAlternative": {"type": "object"},
                    "facts": {"type": "array"},
                    "assumptions": {"type": "array"},
                    "uncertainties": {"type": "array"},
                    "alternativeRankings": {"type": "array"},
                    "qaVerification": {"type": "object"},
                    "governanceNotice": {"type": "string"},
                },
                "required": [
                    "recommendationStatus",
                    "canProceedToAuthorization",
                    "executiveSummary",
                    "facts",
                    "assumptions",
                    "uncertainties",
                    "governanceNotice",
                ],
                "additionalProperties": True,
            },
            limits=AgentLimits(
                default_timeout_seconds=15.0,
                max_timeout_seconds=30.0,
                max_retries=2,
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
        Synthesizes multi-agent analytical outputs into an explainable decision briefing.
        Strictly enforces QA gates and human oversight safeguards.
        """
        start_time = time.perf_counter()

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
        raw_outputs = params.get("workflowOutputs", params.get("workflow_outputs", {}))
        decision_context = params.get("decisionContext", params.get("decision_context", "Strategic Alternative Downselect"))

        if not isinstance(raw_outputs, dict):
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
                    code="INVALID_WORKFLOW_OUTPUTS",
                    message="'workflowOutputs' must be a dictionary mapping agent/task IDs to output payloads.",
                    is_retryable=False,
                ),
            )

        # 1. Normalize Outputs across Agents
        normalized = self._normalize_outputs(raw_outputs)

        evidence_data = normalized.get("evidence-retrieval-agent", {})
        risk_data = normalized.get("bayesian-risk-agent", {})
        tradeoff_data = normalized.get("tradeoff-analysis-agent", {})
        terrain_data = normalized.get("terrain-analysis-agent", {})
        qa_data = normalized.get("consistency-qa-agent", {})

        # 2. QA Gate Enforcement (CRITICAL RULE)
        # Never issue an authoritative recommendation if QA failed or blocked the decision!
        qa_status = str(qa_data.get("overallStatus", "not_evaluated")).lower()
        can_proceed_qa = bool(qa_data.get("canProceedToDecision", True))
        blocking_errors_count = int(qa_data.get("blockingErrorsCount", 0))

        is_qa_blocked = (
            qa_status == "failed"
            or not can_proceed_qa
            or blocking_errors_count > 0
        )

        # 2b. Inspect Upstream Analytical Provenance (Synthetic / Unverified / Fallback / Incomplete Gate)
        # Must NEVER return 'verified_recommendation' when any upstream input is synthetic,
        # unverified, fallback-only, or incomplete.
        synthetic_reasons: List[str] = []

        if not evidence_data or (
            int(evidence_data.get("findingsCount", len(evidence_data.get("findings", [])))) == 0
        ):
            synthetic_reasons.append("Evidence stage missing or returned zero findings")
        else:
            if (
                bool(evidence_data.get("isSimulated", False))
                or str(evidence_data.get("dataMode", "")).lower() in ("demo_simulation", "incomplete_unverified")
                or str(evidence_data.get("verificationStatus", "")).lower() in ("simulated_unverified", "incomplete_unverified", "unverified")
            ):
                synthetic_reasons.append("Evidence synthesis contains simulated or unverified records")
            else:
                for ef in evidence_data.get("findings", []):
                    if isinstance(ef, dict) and (
                        bool(ef.get("isSimulated", False))
                        or str(ef.get("verificationStatus", "")).lower() in ("simulated_unverified", "unverified")
                        or "[demo / simulation]" in str(ef.get("title", "")).lower()
                    ):
                        synthetic_reasons.append("Evidence findings contain simulated or unverified items")
                        break

        if terrain_data:
            if (
                bool(terrain_data.get("isSimulated", False))
                or str(terrain_data.get("dataMode", "")).lower() == "demo_simulation"
                or str(terrain_data.get("terrainSource", "")).lower() == "canonical_demo_grid_simulation"
            ):
                synthetic_reasons.append("Terrain analysis used canonical demo simulation grid")
            slope_eng = str(terrain_data.get("slopeMetrics", {}).get("engineUsed", terrain_data.get("engineUsed", ""))).lower()
            if "fallback" in slope_eng:
                synthetic_reasons.append("Terrain analysis executed on fallback computation engine")

        if risk_data:
            if (
                bool(risk_data.get("isSimulated", False))
                or str(risk_data.get("dataMode", "")).lower() == "demo_simulation"
                or str(risk_data.get("observationSource", "")).lower() == "synthetic_demo_observations"
            ):
                synthetic_reasons.append("Bayesian risk assessment used synthetic demo observations")
            if bool(risk_data.get("fallbackUsed", False)) or "fallback" in str(risk_data.get("engine", "")).lower():
                synthetic_reasons.append("Bayesian risk assessment used fallback analytical engine")

        if not tradeoff_data or not tradeoff_data.get("rankings"):
            synthetic_reasons.append("Trade-off performance rankings missing or incomplete")
        else:
            if (
                bool(tradeoff_data.get("isSimulated", False))
                or str(tradeoff_data.get("dataMode", "")).lower() == "demo_simulation"
                or str(tradeoff_data.get("matrixSource", "")).lower() == "synthetic_demo_profile"
            ):
                synthetic_reasons.append("Trade-off MCDA evaluation used synthetic demo performance matrix")

        if qa_data:
            if bool(qa_data.get("isSimulated", False)) or str(qa_data.get("dataMode", "")).lower() == "demo_simulation":
                synthetic_reasons.append("QA audit flagged upstream simulation/synthetic analytical inputs")

        has_synthetic_or_unverified_inputs = len(synthetic_reasons) > 0
        is_simulated_mode = (
            bool(evidence_data.get("isSimulated", False))
            or bool(terrain_data.get("isSimulated", False))
            or bool(risk_data.get("isSimulated", False))
            or bool(tradeoff_data.get("isSimulated", False))
            or bool(qa_data.get("isSimulated", False))
            or str(tradeoff_data.get("matrixSource", "")).lower() == "synthetic_demo_profile"
            or str(terrain_data.get("terrainSource", "")).lower() == "canonical_demo_grid_simulation"
            or str(risk_data.get("observationSource", "")).lower() == "synthetic_demo_observations"
        )

        # 3. Extract Facts (Empirical Data & Findings)
        facts: List[Dict[str, Any]] = []
        if evidence_data:
            findings_list = evidence_data.get("findings", [])
            for f in findings_list:
                facts.append({
                    "statement": f.get("title", ""),
                    "sourceAgent": "evidence-retrieval-agent",
                    "sourceTitle": f.get("source", "Evidence Repository"),
                    "credibility": f.get("credibility", "medium"),
                    "confidenceScore": f.get("confidenceScore", f.get("confidence_score", 0.85)),
                })

        if terrain_data:
            elev = terrain_data.get("elevationMetrics", {})
            slope = terrain_data.get("slopeMetrics", {})
            if elev:
                facts.append({
                    "statement": f"Vertical relief of {elev.get('verticalReliefM')}m (min {elev.get('minM')}m, max {elev.get('maxM')}m)",
                    "sourceAgent": "terrain-analysis-agent",
                    "sourceTitle": "Geospatial Digital Elevation Model",
                    "credibility": "high",
                })
            if slope:
                facts.append({
                    "statement": f"Mean terrain slope of {slope.get('meanSlopeDeg')} degrees (threshold {slope.get('slopeThresholdDeg')} deg)",
                    "sourceAgent": "terrain-analysis-agent",
                    "sourceTitle": "Horn's Gradient Algorithm",
                    "credibility": "high",
                })

        # 4. Extract Assumptions
        assumptions: List[Dict[str, Any]] = []
        if risk_data:
            prior = risk_data.get("priorDistribution", {})
            if prior:
                assumptions.append({
                    "description": f"Prior failure probability modeled as Beta(alpha={prior.get('alpha')}, beta={prior.get('beta')})",
                    "sourceAgent": "bayesian-risk-agent",
                    "rationale": "Historical subsystem test trials prior to operational trials",
                })

        if tradeoff_data:
            crit_specs = tradeoff_data.get("criteriaSpecification", [])
            assumptions.append({
                "description": f"Multi-criteria trade-off model weighted across {len(crit_specs)} calibrated criteria",
                "sourceAgent": "tradeoff-analysis-agent",
                "details": [
                    {"criterion": c.get("name", c.get("id")), "weight": c.get("normalizedWeight", c.get("weight")), "direction": c.get("direction", "benefit")}
                    for c in crit_specs
                ],
                "rationale": "Stakeholder mission requirements and utility preferences",
            })
            for limit_item in tradeoff_data.get("assumptionsAndLimitations", []):
                assumptions.append({
                    "description": limit_item,
                    "sourceAgent": "tradeoff-analysis-agent",
                    "rationale": "MCDA utility assumption",
                })

        # 5. Extract Quantified Uncertainties
        uncertainties: List[Dict[str, Any]] = []
        if risk_data:
            post_mean = risk_data.get("posteriorMean")
            ci = risk_data.get("credibleInterval", {})
            risk_exc = risk_data.get("riskExceedance", {})
            mcmc_diag = risk_data.get("mcmcDiagnostics", {})

            if post_mean is not None and ci:
                uncertainties.append({
                    "metric": "Posterior Failure Probability",
                    "description": f"Posterior mean failure rate of {post_mean*100:.2f}% (95% CI: [{ci.get('lower', 0)*100:.2f}%, {ci.get('upper', 0)*100:.2f}%])",
                    "quantifiedValue": {
                        "posteriorMean": post_mean,
                        "credibleIntervalLower": ci.get("lower"),
                        "credibleIntervalUpper": ci.get("upper"),
                        "mass": ci.get("mass", 0.95),
                    },
                    "sourceAgent": "bayesian-risk-agent",
                    "sourceField": "credibleInterval",
                })

            if risk_exc:
                uncertainties.append({
                    "metric": "Critical Risk Exceedance Probability",
                    "description": f"Probability of failure exceeding critical threshold ({risk_exc.get('criticalThreshold')*100:.1f}%) is {risk_exc.get('exceedanceProbability')*100:.2f}%",
                    "quantifiedValue": risk_exc.get("exceedanceProbability"),
                    "sourceAgent": "bayesian-risk-agent",
                    "sourceField": "riskExceedance",
                })

            if mcmc_diag:
                uncertainties.append({
                    "metric": "MCMC Convergence Diagnostics",
                    "description": f"Sampler diagnostics: R-hat={mcmc_diag.get('rHatMax')}, ESS={mcmc_diag.get('ess')}, divergences={mcmc_diag.get('divergences')}",
                    "quantifiedValue": mcmc_diag,
                    "sourceAgent": "bayesian-risk-agent",
                    "sourceField": "mcmcDiagnostics",
                })

        if tradeoff_data:
            stability = tradeoff_data.get("rankStability", {})
            if stability:
                uncertainties.append({
                    "metric": "MCDA Criteria-Weight Sensitivity Stability",
                    "description": f"Top alternative rank stability is {stability.get('stabilityScore', 1.0)*100:.1f}% under +/-20% criteria weight shifts",
                    "quantifiedValue": stability.get("stabilityScore"),
                    "sourceAgent": "tradeoff-analysis-agent",
                    "sourceField": "rankStability.stabilityScore",
                })

        # 6. Synthesize Recommendation
        rankings = tradeoff_data.get("rankings", [])
        top_alt = rankings[0] if len(rankings) > 0 else None
        second_alt = rankings[1] if len(rankings) > 1 else None

        if is_qa_blocked:
            # QA BLOCKED: Refuse to issue an authoritative recommendation
            recommendation_status = "blocked_by_qa_gates"
            can_proceed_auth = False
            rec_alt_block = None

            blocking_findings = [f for f in qa_data.get("findings", []) if f.get("severity") == "error"]
            blocker_reasons = "; ".join([f.get("title", "QA Defect") for f in blocking_findings]) or "QA audit rejected analytical inputs"

            exec_summary = (
                f"DECISION BRIEFING BLOCKED: Quality assurance audit failed with {blocking_errors_count} blocking error(s). "
                f"Authoritative strategic recommendation cannot be verified. Blockers: {blocker_reasons}. "
                "Resolve quality assurance defects before submitting for human decision authorization."
            )
        else:
            can_proceed_auth = True
            recommendation_status = (
                "verified_recommendation"
                if (qa_status == "passed" and not has_synthetic_or_unverified_inputs)
                else "conditional_recommendation"
            )

            if has_synthetic_or_unverified_inputs:
                assumptions.append({
                    "description": (
                        "DEMO / SIMULATION / CONDITIONAL INPUT DISCLOSURE: One or more upstream analytical stages "
                        f"used synthetic, simulation, fallback, or unverified inputs ({'; '.join(synthetic_reasons)}). "
                        "Authoritative 'verified_recommendation' status is withheld."
                    ),
                    "sourceAgent": "recommendation-synthesis-agent",
                    "rationale": "Analytical Integrity Provenance Gate",
                })

            lead_margin_pct = round((top_alt["score"] - second_alt["score"]) * 100.0, 2) if (top_alt and second_alt) else 0.0

            # Derive key strengths from top alternative's criterion contributions
            strengths = []
            if top_alt:
                contribs = top_alt.get("criterionContributions", {})
                sorted_contribs = sorted(contribs.items(), key=lambda item: -item[1])
                for cid, val in sorted_contribs[:2]:
                    strengths.append(f"High performance contribution in criterion '{cid}' (value: {val})")

            # Prescribe risk mitigations based on Bayesian risk
            risk_mitigations = []
            if risk_data:
                risk_exc = risk_data.get("riskExceedance", {})
                exc_prob = float(risk_exc.get("exceedanceProbability", 0.0))
                if exc_prob > 0.05:
                    risk_mitigations.append(f"Institute burn-in testing and redundant sensor telemetry to mitigate {exc_prob*100:.1f}% risk exceedance probability.")
                else:
                    risk_mitigations.append("Standard operational acceptance testing with telemetry monitoring.")

            rec_alt_block = {
                "id": top_alt.get("alternativeId") if top_alt else "N/A",
                "name": top_alt.get("alternativeName") if top_alt else "N/A",
                "score": top_alt.get("score") if top_alt else 0.0,
                "leadMarginPct": lead_margin_pct,
                "keyStrengths": strengths,
                "riskMitigations": risk_mitigations,
                "contingencyOption": {
                    "id": second_alt.get("alternativeId") if second_alt else None,
                    "name": second_alt.get("alternativeName") if second_alt else None,
                    "score": second_alt.get("score") if second_alt else None,
                } if second_alt else None,
            }

            stability_pct = round(tradeoff_data.get("rankStability", {}).get("stabilityScore", 1.0) * 100.0, 1)
            sim_prefix = "[DEMO / SIMULATION] " if is_simulated_mode else ""
            exec_summary = (
                f"{sim_prefix}RECOMMENDATION ({recommendation_status.replace('_', ' ').upper()}): Select '{rec_alt_block['name']}' "
                f"for '{decision_context}'. Scored {rec_alt_block['score']:.4f} with a +{lead_margin_pct}% lead margin over "
                f"contingency option '{second_alt.get('alternativeName') if second_alt else 'None'}'. "
                f"Criteria-weight stability is {stability_pct}%. QA verification status: {qa_status.upper()}."
            )

        elapsed_ms = int((time.perf_counter() - start_time) * 1000)

        # 7. Structured Response Output
        data = {
            "decisionContext": decision_context,
            "dataMode": "demo_simulation" if is_simulated_mode else "verified_real_data",
            "isSimulated": is_simulated_mode,
            "syntheticInputReasons": synthetic_reasons,
            "recommendationStatus": recommendation_status,
            "canProceedToAuthorization": can_proceed_auth,
            "executiveSummary": exec_summary,
            "recommendedAlternative": rec_alt_block,
            "facts": facts,
            "assumptions": assumptions,
            "uncertainties": uncertainties,
            "alternativeRankings": rankings,
            "qaVerification": {
                "overallStatus": qa_status,
                "canProceedToDecision": can_proceed_qa,
                "blockingErrorsCount": blocking_errors_count,
                "warningsCount": int(qa_data.get("warningsCount", 0)),
                "findings": qa_data.get("findings", []),
            },
            "governanceNotice": (
                "CONSEQUENTIAL DECISION SAFEGUARD: Strategic recommendations, uncertainty bounds, and synthesized "
                "trade-off briefings represent structured decision support. They do not constitute autonomous authorization, "
                "procurement commitment, or operational deployment choice. Formal review and approval by designated "
                "human authority is mandatory prior to action."
            ),
        }

        # 8. Evidence Finding
        conf_score = 0.95 if (can_proceed_auth and recommendation_status == "verified_recommendation") else (
            0.75 if can_proceed_auth else 0.10
        )
        finding = AgentEvidenceFinding(
            title=f"Strategic Decision Briefing: {decision_context} ({recommendation_status.upper()})",
            source="Recommendation & Synthesis Intelligence Engine (ADR-009)",
            source_type="briefing",
            credibility="high",
            confidence_score=conf_score,
            key_findings=[
                exec_summary,
                f"Recommended Choice: {rec_alt_block['name'] if rec_alt_block else 'BLOCKED'}",
                f"QA Gate Clearance: {not is_qa_blocked}",
            ],
            raw_excerpt=exec_summary,
        )

        return AgentTaskResponse(
            task_id=request.context.task_id,
            agent_id=self._manifest.id,
            agent_version=self._manifest.implementation_version,
            status="succeeded",
            data=data,
            evidence_findings=[finding],
            provenance=AgentTaskProvenance(
                model_identifier="recommendation-synthesis-engine-v1",
                processing_time_ms=elapsed_ms,
                sources_queried=list(normalized.keys()),
            ),
        )

    def _normalize_outputs(self, raw_outputs: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        """Extracts data payload from task dicts, AgentTaskResponse dicts, or workflow task models."""
        normalized = {}
        for key, val in raw_outputs.items():
            if not isinstance(val, dict):
                continue
            if "data" in val and isinstance(val["data"], dict):
                payload = val["data"]
            elif "result_data" in val and isinstance(val["result_data"], dict):
                payload = val["result_data"]
            else:
                payload = val

            normalized[key.lower()] = payload

            # Also index by recognized agent roles
            if "overallStatus" in payload or "blockingErrorsCount" in payload:
                normalized["consistency-qa-agent"] = payload
            elif "model" in payload and "posteriorDistribution" in payload:
                normalized["bayesian-risk-agent"] = payload
            elif "alternativesEvaluated" in payload and "rankings" in payload:
                normalized["tradeoff-analysis-agent"] = payload
            elif "findingsCount" in payload or ("findings" in payload and "overallStatus" not in payload):
                normalized["evidence-retrieval-agent"] = payload
            elif "elevationMetrics" in payload or "slopeMetrics" in payload:
                normalized["terrain-analysis-agent"] = payload


        return normalized
