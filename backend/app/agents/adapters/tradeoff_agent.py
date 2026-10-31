"""
Trade-Off & Multi-Criteria Decision Analysis (MCDA) Agent.

Approved Decision Intelligence Agent: TradeOffAnalysisAgent.
Evaluates competing strategic alternatives across multiple weighted criteria
using established, deterministic MCDA algorithms:
1. Weighted Sum Model (WSM) with min-max normalization.
2. Technique for Order Preference by Similarity to Ideal Solution (TOPSIS).
3. Criteria-weight sensitivity analysis (evaluating rank stability under perturbation).

Safety & Governance:
Enforces consequential decision support guardrails. Rankings and trade-off
scores are advisory mathematical preference models and never autonomous decisions.
"""

import math
import time
from typing import Any, Dict, List, Optional, Tuple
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


class TradeOffAnalysisAgent(BaseAgent):
    """
    Approved Decision Intelligence Agent: Trade-Off & Multi-Criteria Decision Analysis Agent.
    Category: 'decision'
    
    Provides mathematically grounded multi-criteria trade-off evaluations between competing
    strategic alternatives, supporting Weighted Sum Model (WSM), TOPSIS, criteria contribution
    decomposition, and rank stability sensitivity testing.
    """

    def __init__(self):
        self._manifest = AgentManifest(
            id="tradeoff-analysis-agent",
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="decision",
            name="Trade-Off & Multi-Criteria Decision Analysis Agent",
            description=(
                "Evaluates competing alternatives across multiple weighted criteria using "
                "Weighted Sum Model (WSM) and TOPSIS, calculating relative closeness, "
                "criterion contributions, and criteria-weight sensitivity bounds."
            ),
            capabilities=[
                "multi_criteria_decision_analysis",
                "weighted_sum_model",
                "topsis_ranking",
                "tradeoff_evaluation",
                "criteria_sensitivity_analysis",
            ],
            supported_task_types=["evaluate_tradeoffs", "rank_alternatives", "analyze_criteria_sensitivity"],
            input_schema={
                "type": "object",
                "properties": {
                    "alternatives": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "name": {"type": "string"},
                                "description": {"type": "string"},
                            },
                            "required": ["id", "name"],
                        },
                        "description": "List of competing strategic alternatives (minimum 2)",
                    },
                    "criteria": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "name": {"type": "string"},
                                "weight": {"type": "number", "minimum": 0.0},
                                "direction": {
                                    "type": "string",
                                    "enum": ["benefit", "cost", "max", "min"],
                                    "default": "benefit",
                                },
                            },
                            "required": ["id", "name", "weight"],
                        },
                        "description": "List of decision criteria with weights and benefit/cost directions",
                    },
                    "performanceMatrix": {
                        "type": "object",
                        "description": "Matrix mapping alternative_id -> {criterion_id: float_value}",
                    },
                    "method": {
                        "type": "string",
                        "enum": ["topsis", "wsm", "both"],
                        "default": "both",
                    },
                    "perturbationPercent": {
                        "type": "number",
                        "minimum": 0.01,
                        "maximum": 0.50,
                        "default": 0.20,
                    },
                },
                "required": ["alternatives", "criteria", "performanceMatrix"],
                "additionalProperties": True,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "method": {"type": "string"},
                    "rankings": {"type": "array"},
                    "rankStability": {"type": "object"},
                    "idealSolutions": {"type": "object"},
                    "assumptionsAndLimitations": {"type": "array"},
                    "governanceNotice": {"type": "string"},
                },
                "required": [
                    "method",
                    "rankings",
                    "assumptionsAndLimitations",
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
        Executes deterministic multi-criteria trade-off analysis.
        Pure mathematical computation without external dependencies.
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

        # 1. Input Extraction
        alternatives: List[Dict[str, Any]] = params.get("alternatives", [])
        criteria: List[Dict[str, Any]] = params.get("criteria", [])
        matrix_input: Any = params.get("performanceMatrix", params.get("performance_matrix", {}))
        method: str = str(params.get("method", "both")).lower()
        perturb_pct: float = float(params.get("perturbationPercent", params.get("perturbation_percent", 0.20)))
        is_simulated = (
            bool(params.get("isSimulated", False))
            or params.get("dataMode") == "demo_simulation"
            or params.get("matrixSource") == "synthetic_demo_profile"
        )
        require_real_data = bool(
            params.get("requireRealData", False)
            or params.get("executionMode") == "verified_real_data"
            or params.get("allowSimulation") is False
        )

        if require_real_data and (is_simulated or not matrix_input):
            elapsed_ms = int((time.perf_counter() - start_time) * 1000)
            return AgentTaskResponse(
                task_id=request.context.task_id,
                agent_id=self._manifest.id,
                agent_version=self._manifest.implementation_version,
                status="failed",
                data={
                    "dataMode": "incomplete_unverified",
                    "isSimulated": False,
                    "matrixSource": "missing_or_synthetic_performance_matrix",
                },
                evidence_findings=[],
                provenance=AgentTaskProvenance(processing_time_ms=elapsed_ms),
                error=AgentTaskError(
                    code="SYNTHETIC_OR_MISSING_PERFORMANCE_MATRIX",
                    message=(
                        "Verified real-data analysis mode requires measured, user-supplied criterion scores in performanceMatrix; "
                        "synthetic generated matrices are restricted to DEMO / SIMULATION mode."
                    ),
                    is_retryable=False,
                ),
            )

        # 2. Input Validation
        if len(alternatives) < 2:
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
                    code="INVALID_ALTERNATIVES_COUNT",
                    message=f"Multi-criteria trade-off evaluation requires at least 2 alternatives (received {len(alternatives)}).",
                    is_retryable=False,
                ),
            )

        if len(criteria) < 1:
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
                    code="INVALID_CRITERIA_COUNT",
                    message=f"At least 1 criterion is required for trade-off evaluation (received {len(criteria)}).",
                    is_retryable=False,
                ),
            )

        # Validate weights
        total_weight = 0.0
        normalized_criteria: List[Dict[str, Any]] = []
        for c in criteria:
            cid = c.get("id")
            cname = c.get("name", cid)
            w = float(c.get("weight", 1.0))
            if w < 0.0:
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
                        code="INVALID_CRITERIA_WEIGHT",
                        message=f"Criterion '{cid}' has negative weight {w}. Weights must be non-negative.",
                        is_retryable=False,
                    ),
                )
            direction = str(c.get("direction", "benefit")).lower()
            is_cost = direction in ("cost", "min")
            total_weight += w
            normalized_criteria.append({
                "id": cid,
                "name": cname,
                "weight": w,
                "is_cost": is_cost,
                "direction": "cost" if is_cost else "benefit",
            })

        if total_weight <= 0.0:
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
                    code="ZERO_TOTAL_WEIGHT",
                    message="Total sum of criteria weights must be strictly positive.",
                    is_retryable=False,
                ),
            )

        # Normalize weights so they sum to 1.0
        for c in normalized_criteria:
            c["norm_weight"] = c["weight"] / total_weight

        # 3. Construct and validate Performance Matrix
        clean_matrix: Dict[str, Dict[str, float]] = {}

        for alt in alternatives:
            aid = alt["id"]
            clean_matrix[aid] = {}
            alt_scores = matrix_input.get(aid, {})
            if not isinstance(alt_scores, dict):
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
                        code="INVALID_PERFORMANCE_MATRIX",
                        message=f"Performance matrix missing entry or invalid format for alternative '{aid}'.",
                        is_retryable=False,
                    ),
                )
            for c in normalized_criteria:
                cid = c["id"]
                if cid not in alt_scores:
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
                            code="MISSING_MATRIX_VALUE",
                            message=f"Alternative '{aid}' missing value for criterion '{cid}'.",
                            is_retryable=False,
                        ),
                    )
                val = alt_scores[cid]
                if val is None or math.isnan(float(val)) or math.isinf(float(val)):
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
                            code="NON_NUMERIC_MATRIX_VALUE",
                            message=f"Non-numeric or infinite score for alternative '{aid}', criterion '{cid}': {val}.",
                            is_retryable=False,
                        ),
                    )
                clean_matrix[aid][cid] = float(val)

        # 4. Execute Selected Algorithms
        wsm_results: Dict[str, Dict[str, Any]] = {}
        topsis_results: Dict[str, Dict[str, Any]] = {}
        ideal_solutions: Dict[str, Any] = {}

        if method in ("wsm", "both"):
            wsm_results = self._compute_wsm(alternatives, normalized_criteria, clean_matrix)

        if method in ("topsis", "both"):
            topsis_results, ideal_solutions = self._compute_topsis(alternatives, normalized_criteria, clean_matrix)

        # 5. Composite Ranking Formulation
        rankings = []
        for alt in alternatives:
            aid = alt["id"]
            aname = alt["name"]
            wsm_info = wsm_results.get(aid, {})
            topsis_info = topsis_results.get(aid, {})

            if method == "wsm":
                primary_score = wsm_info.get("wsmScore", 0.0)
            elif method == "topsis":
                primary_score = topsis_info.get("closenessScore", 0.0)
            else:
                primary_score = topsis_info.get("closenessScore", 0.0)

            rankings.append({
                "alternativeId": aid,
                "alternativeName": aname,
                "score": round(primary_score, 4),
                "wsmScore": round(wsm_info.get("wsmScore", 0.0), 4) if wsm_info else None,
                "topsisCloseness": round(topsis_info.get("closenessScore", 0.0), 4) if topsis_info else None,
                "distanceToIdeal": round(topsis_info.get("distanceToIdeal", 0.0), 4) if topsis_info else None,
                "distanceToAntiIdeal": round(topsis_info.get("distanceToAntiIdeal", 0.0), 4) if topsis_info else None,
                "criterionContributions": wsm_info.get("contributions", {}),
            })

        # Deterministic sorting with stable tie-breaking by alternative ID
        rankings.sort(key=lambda r: (-r["score"], r["alternativeId"]))
        for rank_idx, r in enumerate(rankings, start=1):
            r["rank"] = rank_idx

        # 6. Sensitivity Analysis across Criteria Weights
        sensitivity_report = self._compute_sensitivity(
            alternatives=alternatives,
            criteria=normalized_criteria,
            matrix=clean_matrix,
            method="topsis" if method in ("topsis", "both") else "wsm",
            perturb_pct=perturb_pct,
            baseline_top_id=rankings[0]["alternativeId"],
        )

        elapsed_ms = int((time.perf_counter() - start_time) * 1000)

        # 7. Formulate Structured Output
        top_alt = rankings[0]
        tradeoff_assumptions = [
            "Assumes linear compensatory utility among decision criteria under normalized weights.",
            "Vector normalization in TOPSIS assumes Euclidean metric distance in normalized attribute space.",
            "Zero-variance criteria maintain degenerate stability without biasing relative closeness.",
        ]
        if is_simulated:
            tradeoff_assumptions.insert(
                0,
                "DEMO / SIMULATION MODE: Multi-criteria rankings were computed from a synthetic demonstration performance matrix rather than measured alternative scores.",
            )

        data = {
            "dataMode": "demo_simulation" if is_simulated else "verified_real_data",
            "isSimulated": is_simulated,
            "matrixSource": "synthetic_demo_profile" if is_simulated else "user_supplied_performance_matrix",
            "method": method,
            "alternativesEvaluated": len(alternatives),
            "criteriaEvaluated": len(normalized_criteria),
            "topRecommendedAlternative": {
                "id": top_alt["alternativeId"],
                "name": top_alt["alternativeName"],
                "score": top_alt["score"],
            },
            "rankings": rankings,
            "criteriaSpecification": [
                {
                    "id": c["id"],
                    "name": c["name"],
                    "originalWeight": c["weight"],
                    "normalizedWeight": round(c["norm_weight"], 4),
                    "direction": c["direction"],
                }
                for c in normalized_criteria
            ],
            "idealSolutions": ideal_solutions if ideal_solutions else None,
            "rankStability": sensitivity_report,
            "assumptionsAndLimitations": tradeoff_assumptions,
            "governanceNotice": (
                "CONSEQUENTIAL DECISION SAFEGUARD: Multi-criteria rankings, sensitivity bounds, and trade-off scores "
                "represent mathematical preference models under stated criteria weights. They do not constitute an automated authorization, "
                "strategic commitment, or autonomous procurement choice. Consequential trade-off decisions must be reviewed and authorized "
                "by designated human authority."
            ),
        }

        # 8. Formulate Evidence Finding for Downstream Decision Audits
        second_alt = rankings[1] if len(rankings) > 1 else None
        lead_margin = round((top_alt["score"] - second_alt["score"]) * 100.0, 2) if second_alt else 0.0

        key_findings = [
            f"Top ranked alternative: '{top_alt['alternativeName']}' (Score: {top_alt['score']:.4f}, Rank 1 of {len(rankings)}).",
            f"Lead margin over second alternative ('{second_alt['alternativeName']}'): +{lead_margin}% score delta." if second_alt else "Single alternative evaluated.",
            f"Criteria weight sensitivity stability: {round(sensitivity_report['stabilityScore'] * 100.0, 1)}% across {sensitivity_report['totalPerturbationsEvaluated']} weight perturbations.",
        ]

        sim_prefix = "[DEMO / SIMULATION] " if is_simulated else ""
        finding = AgentEvidenceFinding(
            title=f"{sim_prefix}Multi-Criteria Trade-Off Evaluation (Top Alternative: {top_alt['alternativeName']})",
            source=(
                "DEMO / SIMULATION — Synthetic Performance Matrix (Trade-Off MCDA Engine)"
                if is_simulated
                else "Trade-Off & Multi-Criteria Decision Analysis Engine (WSM/TOPSIS)"
            ),
            source_type="analysis",
            credibility="high",
            confidence_score=round(sensitivity_report["stabilityScore"], 2),
            key_findings=key_findings,
            raw_excerpt=(
                f"Evaluated {len(alternatives)} alternatives across {len(normalized_criteria)} criteria using {method.upper()}. "
                f"Top choice '{top_alt['alternativeName']}' scored {top_alt['score']:.4f} with rank stability of {round(sensitivity_report['stabilityScore']*100, 1)}%."
            ),
        )

        return AgentTaskResponse(
            task_id=request.context.task_id,
            agent_id=self._manifest.id,
            agent_version=self._manifest.implementation_version,
            status="succeeded",
            data=data,
            evidence_findings=[finding],
            provenance=AgentTaskProvenance(
                model_identifier=f"mcda-{method}-decision-engine-v1",
                processing_time_ms=elapsed_ms,
                sources_queried=(
                    ["DEMO / SIMULATION — Synthetic Performance Matrix", "Calibrated Decision Criteria Weights"]
                    if is_simulated
                    else ["Direct Multi-Criteria Performance Matrix", "Calibrated Decision Criteria Weights"]
                ),
            ),
        )

    # ------------------------------------------------------------------
    # Core Mathematical Algorithm Implementations
    # ------------------------------------------------------------------

    def _compute_wsm(
        self,
        alternatives: List[Dict[str, Any]],
        criteria: List[Dict[str, Any]],
        matrix: Dict[str, Dict[str, float]],
    ) -> Dict[str, Dict[str, Any]]:
        """
        Computes Weighted Sum Model with min-max normalization.
        Benefit: r_ij = (x_ij - min) / (max - min)
        Cost:    r_ij = (max - x_ij) / (max - min)
        Degenerate: r_ij = 1.0 if max == min
        """
        crit_bounds: Dict[str, Tuple[float, float]] = {}
        for c in criteria:
            cid = c["id"]
            vals = [matrix[alt["id"]][cid] for alt in alternatives]
            crit_bounds[cid] = (min(vals), max(vals))

        results: Dict[str, Dict[str, Any]] = {}
        for alt in alternatives:
            aid = alt["id"]
            wsm_total = 0.0
            contributions: Dict[str, float] = {}

            for c in criteria:
                cid = c["id"]
                w_norm = c["norm_weight"]
                c_min, c_max = crit_bounds[cid]
                raw_val = matrix[aid][cid]

                if c_max == c_min:
                    norm_val = 1.0  # Zero variance criterion
                else:
                    if c["is_cost"]:
                        norm_val = (c_max - raw_val) / (c_max - c_min)
                    else:
                        norm_val = (raw_val - c_min) / (c_max - c_min)

                contrib = w_norm * norm_val
                wsm_total += contrib
                contributions[cid] = round(contrib, 4)

            results[aid] = {
                "wsmScore": wsm_total,
                "contributions": contributions,
            }

        return results

    def _compute_topsis(
        self,
        alternatives: List[Dict[str, Any]],
        criteria: List[Dict[str, Any]],
        matrix: Dict[str, Dict[str, float]],
    ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
        """
        Computes TOPSIS with Euclidean vector normalization.
        Vector norm: n_ij = x_ij / sqrt(sum x_kj^2)
        Weighted:    v_ij = w_j * n_ij
        Ideal A+:    max(v_ij) for benefit, min(v_ij) for cost
        Anti-Ideal A-: min(v_ij) for benefit, max(v_ij) for cost
        Closeness:   C_i = d_i^- / (d_i^+ + d_i^-)
        """
        col_norms: Dict[str, float] = {}
        for c in criteria:
            cid = c["id"]
            sum_sq = sum(matrix[alt["id"]][cid] ** 2 for alt in alternatives)
            col_norms[cid] = math.sqrt(sum_sq)

        weighted_matrix: Dict[str, Dict[str, float]] = {alt["id"]: {} for alt in alternatives}
        for c in criteria:
            cid = c["id"]
            w_norm = c["norm_weight"]
            denom = col_norms[cid]

            for alt in alternatives:
                aid = alt["id"]
                raw_val = matrix[aid][cid]
                if denom > 1e-12:
                    weighted_matrix[aid][cid] = w_norm * (raw_val / denom)
                else:
                    weighted_matrix[aid][cid] = 0.0

        ideal_pos: Dict[str, float] = {}
        ideal_neg: Dict[str, float] = {}

        for c in criteria:
            cid = c["id"]
            col_vals = [weighted_matrix[alt["id"]][cid] for alt in alternatives]
            max_v = max(col_vals)
            min_v = min(col_vals)

            if c["is_cost"]:
                ideal_pos[cid] = min_v
                ideal_neg[cid] = max_v
            else:
                ideal_pos[cid] = max_v
                ideal_neg[cid] = min_v

        results: Dict[str, Dict[str, Any]] = {}
        for alt in alternatives:
            aid = alt["id"]
            d_pos = math.sqrt(sum((weighted_matrix[aid][cid] - ideal_pos[cid]) ** 2 for cid in weighted_matrix[aid]))
            d_neg = math.sqrt(sum((weighted_matrix[aid][cid] - ideal_neg[cid]) ** 2 for cid in weighted_matrix[aid]))

            denom = d_pos + d_neg
            if denom > 1e-12:
                closeness = d_neg / denom
            else:
                closeness = 0.50

            results[aid] = {
                "closenessScore": closeness,
                "distanceToIdeal": d_pos,
                "distanceToAntiIdeal": d_neg,
            }

        ideal_summary = {
            "idealPositiveSolution": {k: round(v, 4) for k, v in ideal_pos.items()},
            "idealNegativeSolution": {k: round(v, 4) for k, v in ideal_neg.items()},
        }

        return results, ideal_summary

    def _compute_sensitivity(
        self,
        alternatives: List[Dict[str, Any]],
        criteria: List[Dict[str, Any]],
        matrix: Dict[str, Dict[str, float]],
        method: str,
        perturb_pct: float,
        baseline_top_id: str,
    ) -> Dict[str, Any]:
        """
        Evaluates sensitivity of the top choice under criteria weight perturbations (+-perturb_pct).
        Re-normalizes remaining weights proportionally.
        Calculates Rank Stability Score = (perturbations maintaining top choice) / total perturbations.
        """
        if len(criteria) <= 1:
            return {
                "stabilityScore": 1.0,
                "totalPerturbationsEvaluated": 0,
                "rankReversalsObserved": 0,
                "robustTopAlternative": True,
                "sensitivityDetails": [],
            }

        total_perturbations = 0
        stable_count = 0
        sensitivity_details = []

        directions = [("increase", 1.0 + perturb_pct), ("decrease", max(0.01, 1.0 - perturb_pct))]

        for c in criteria:
            target_cid = c["id"]
            orig_w = c["weight"]

            for dir_label, multiplier in directions:
                new_w = orig_w * multiplier
                perturbed_criteria = []

                remaining_weight_orig = sum(other["weight"] for other in criteria if other["id"] != target_cid)
                remaining_weight_target = max(0.0001, sum(other["weight"] for other in criteria) - (new_w - orig_w))

                total_p_weight = 0.0
                for other in criteria:
                    copy_c = dict(other)
                    if other["id"] == target_cid:
                        copy_c["weight"] = new_w
                    else:
                        if remaining_weight_orig > 1e-9:
                            copy_c["weight"] = other["weight"] * (remaining_weight_target / remaining_weight_orig)
                        else:
                            copy_c["weight"] = 1.0
                    total_p_weight += copy_c["weight"]
                    perturbed_criteria.append(copy_c)

                for p_c in perturbed_criteria:
                    p_c["norm_weight"] = p_c["weight"] / total_p_weight

                if method == "wsm":
                    re_eval = self._compute_wsm(alternatives, perturbed_criteria, matrix)
                    sorted_alts = sorted(re_eval.items(), key=lambda item: (-item[1]["wsmScore"], item[0]))
                else:
                    re_eval, _ = self._compute_topsis(alternatives, perturbed_criteria, matrix)
                    sorted_alts = sorted(re_eval.items(), key=lambda item: (-item[1]["closenessScore"], item[0]))

                new_top_id = sorted_alts[0][0]
                total_perturbations += 1
                is_stable = (new_top_id == baseline_top_id)
                if is_stable:
                    stable_count += 1

                sensitivity_details.append({
                    "criterionId": target_cid,
                    "criterionName": c["name"],
                    "perturbation": f"{dir_label} by {int(perturb_pct * 100)}%",
                    "topAlternativeAfterPerturbation": new_top_id,
                    "rankReversed": not is_stable,
                })

        stability_score = stable_count / total_perturbations if total_perturbations > 0 else 1.0

        return {
            "stabilityScore": round(stability_score, 4),
            "totalPerturbationsEvaluated": total_perturbations,
            "rankReversalsObserved": total_perturbations - stable_count,
            "robustTopAlternative": bool(stability_score >= 0.70),
            "sensitivityDetails": sensitivity_details,
        }
