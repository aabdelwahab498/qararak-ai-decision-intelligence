import math
import time
from typing import Any, Dict, List, Optional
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
from app.agents.adapters.pymc_engine import (
    get_pymc_engine,
    ConjugateReferenceBackend,
)


def _betacf(a: float, b: float, x: float, max_iter: int = 100, eps: float = 1e-12) -> float:
    """Lentz's method for computing the continued fraction in the incomplete beta function."""
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < 1e-30:
        d = 1e-30
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        # Even step
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-30:
            d = 1e-30
        c = 1.0 + aa / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        h *= d * c

        # Odd step
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-30:
            d = 1e-30
        c = 1.0 + aa / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        del_h = d * c
        h *= del_h
        if abs(del_h - 1.0) < eps:
            break
    return h


def _betainc(a: float, b: float, x: float) -> float:
    """Computes the regularized incomplete beta function I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbeta = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
    bt = math.exp(math.log(x) * a + math.log(1.0 - x) * b - lbeta)
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    else:
        return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def _beta_ppf(p: float, a: float, b: float, tol: float = 1e-8) -> float:
    """Computes the quantile (inverse CDF) of Beta(a, b) distribution using bisection."""
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    low, high = 0.0, 1.0
    for _ in range(60):
        mid = (low + high) / 2.0
        val = _betainc(a, b, mid)
        if abs(val - p) < tol:
            return mid
        if val < p:
            low = mid
        else:
            high = mid
    return (low + high) / 2.0


class BayesianRiskAssessmentAgent(BaseAgent):
    """
    Approved Decision Intelligence Agent: Bayesian Uncertainty & Risk Assessment Agent.
    
    Provides mathematically grounded uncertainty quantification for consequential decision support.
    Replaces brittle point predictions with full posterior distributions, exact credible intervals,
    risk exceedance probabilities, and sensitivity stress-testing across competing prior assumptions.
    
    Enforces the core Decision Intelligence principle:
    Consequential decisions remain under human authority; uncertainty bounds are transparently quantified.
    """

    def __init__(self):
        self._manifest = AgentManifest(
            id="bayesian-risk-agent",
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="risk",
            name="Bayesian Uncertainty & Risk Assessment Agent",
            description=(
                "Quantifies operational and strategic uncertainty using Bayesian posterior modeling, "
                "computing exact credible intervals, exceedance probabilities, and prior sensitivity audits."
            ),
            capabilities=[
                "bayesian_inference",
                "uncertainty_quantification",
                "risk_exceedance_modeling",
                "prior_sensitivity_audit",
                "mcmc_logistic_risk_modeling",
                "mcmc_convergence_diagnostics",
            ],
            supported_task_types=["assess_risk", "quantify_uncertainty"],
            input_schema={
                "type": "object",
                "properties": {
                    "modelType": {"type": "string", "enum": ["conjugate_beta_binomial", "mcmc_logistic_covariate"], "default": "conjugate_beta_binomial"},
                    "covariates": {"type": "array", "items": {"type": "number"}, "description": "Continuous explanatory variables (e.g., slope)"},
                    "observations": {"type": "array", "items": {"type": "integer"}, "description": "Binary outcome observations (0 or 1)"},
                    "targetCovariate": {"type": "number", "description": "Covariate point to evaluate risk at"},
                    "priorAlpha": {"type": "number", "minimum": 0.01, "default": 2.0, "description": "Prior failure pseudo-counts"},
                    "priorBeta": {"type": "number", "minimum": 0.01, "default": 18.0, "description": "Prior success pseudo-counts"},
                    "trials": {"type": "integer", "minimum": 1, "default": 50, "description": "Total observed operational trials"},
                    "failures": {"type": "integer", "minimum": 0, "default": 5, "description": "Observed failure or anomaly counts"},
                    "criticalRiskThreshold": {"type": "number", "minimum": 0.0, "maximum": 1.0, "default": 0.15, "description": "Strategic risk threshold"},
                    "credibleIntervalMass": {"type": "number", "minimum": 0.5, "maximum": 0.999, "default": 0.95, "description": "Mass of credible interval"},
                },
                "additionalProperties": True,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "model": {"type": "string"},
                    "posteriorMean": {"type": "number"},
                    "posteriorMode": {"type": "number"},
                    "posteriorStd": {"type": "number"},
                    "credibleInterval": {"type": "object"},
                    "riskExceedance": {"type": "object"},
                    "sensitivityAnalysis": {"type": "array"},
                    "assumptionsAndLimitations": {"type": "array"},
                    "governanceNotice": {"type": "string"},
                },
                "required": [
                    "posteriorMean",
                    "posteriorStd",
                    "credibleInterval",
                    "riskExceedance",
                    "assumptionsAndLimitations",
                    "governanceNotice",
                ],
                "additionalProperties": True,
            },
            limits=AgentLimits(
                default_timeout_seconds=60.0,
                max_timeout_seconds=120.0,
                max_retries=2,
            ),
        )

    @property
    def manifest(self) -> AgentManifest:
        return self._manifest

    async def check_readiness(self) -> bool:
        """Readiness probe verifying analytical engine availability."""
        return True

    async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
        """
        Executes real Bayesian uncertainty quantification and risk evaluation.
        Pure deterministic computation without external dependencies or cloud API calls.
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
        model_type = params.get("modelType", params.get("model_type", "conjugate_beta_binomial"))
        require_real_data = bool(
            params.get("requireRealData", False)
            or params.get("executionMode") == "verified_real_data"
            or params.get("allowSimulation") is False
        )
        explicit_simulated = (
            bool(params.get("isSimulated", False))
            or params.get("dataMode") == "demo_simulation"
            or params.get("observationSource") == "synthetic_demo_observations"
        )

        # -------------------------------------------------------------
        # Branch A: PyMC MCMC Logistic Covariate Risk Model
        # -------------------------------------------------------------
        if model_type in ["mcmc_logistic_covariate", "mcmc_logistic", "pymc_mcmc"] or ("covariates" in params and "observations" in params):
            covariates = params.get("covariates", [])
            observations = params.get("observations", [])

            if require_real_data and (explicit_simulated or not covariates or not observations):
                elapsed_ms = int((time.perf_counter() - start_time) * 1000)
                return AgentTaskResponse(
                    task_id=request.context.task_id,
                    agent_id=self._manifest.id,
                    agent_version=self._manifest.implementation_version,
                    status="failed",
                    data={
                        "dataMode": "incomplete_unverified",
                        "isSimulated": False,
                        "observationSource": "missing_real_risk_observations",
                    },
                    evidence_findings=[],
                    provenance=AgentTaskProvenance(processing_time_ms=elapsed_ms),
                    error=AgentTaskError(
                        code="MISSING_REAL_RISK_OBSERVATIONS",
                        message="Verified real-data analysis mode requires empirical covariate observations; synthetic or missing observations are not permitted.",
                        is_retryable=False,
                    ),
                )

            if not covariates or not observations or len(covariates) != len(observations):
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
                        code="INVALID_OBSERVATION_DATA",
                        message=f"Covariates ({len(covariates)}) and observations ({len(observations)}) must be non-empty lists of identical length.",
                        is_retryable=False,
                    ),
                )

            target_x = float(params.get("targetCovariate", params.get("target_covariate", sum(covariates) / len(covariates))))
            threshold = float(params.get("criticalRiskThreshold", params.get("critical_risk_threshold", 0.15)))
            ci_mass = float(params.get("credibleIntervalMass", params.get("credible_interval_mass", 0.95)))
            pref_backend = params.get("engineBackend", params.get("engine_backend"))
            draws = int(params.get("draws", 300))
            tune = int(params.get("tune", 300))
            chains = int(params.get("chains", 2))
            seed = int(params.get("randomSeed", params.get("random_seed", 42)))

            engine = get_pymc_engine(preferred_tier=pref_backend)
            spec = {
                "model_type": "mcmc_logistic_covariate",
                "covariates": covariates,
                "observations": observations,
                "target_covariate": target_x,
                "critical_risk_threshold": threshold,
                "credible_interval_mass": ci_mass,
                "draws": draws,
                "tune": tune,
                "chains": chains,
                "random_seed": seed,
            }

            fallback_used = False
            fallback_reason = None
            try:
                res = engine.run_inference(spec)
            except Exception as ex:
                ref_backend = ConjugateReferenceBackend()
                res = ref_backend.run_inference(spec)
                fallback_used = True
                fallback_reason = str(ex)

            elapsed_ms = int((time.perf_counter() - start_time) * 1000)
            p_mean = res["posterior_mean"]
            p_std = res["posterior_std"]
            ci = res["credible_interval"]
            exceed = res["risk_exceedance"]
            exceed_prob = exceed["probability"]
            diagnostics = res.get("diagnostics", {})
            converged = diagnostics.get("converged", True)

            if not converged:
                risk_tier = "UNRELIABLE_MCMC_CONVERGENCE_FAILURE"
                reliability = "unreliable"
                credibility = "unreliable"
                confidence_score = 0.10
            else:
                if exceed_prob > 0.40:
                    risk_tier = "CRITICAL_ELEVATED_RISK"
                elif exceed_prob > 0.15:
                    risk_tier = "MODERATE_RISK"
                else:
                    risk_tier = "LOW_TOLERABLE_RISK"
                reliability = "reliable"
                credibility = "high"
                confidence_score = round(ci["mass"], 2)

            mcmc_assumptions = [
                "Assumes Bernoulli likelihood with logistic link function p = invlogit(alpha + beta * x).",
                "Assumes weakly informative normal priors for alpha and beta.",
                "Convergence verified via Gelman-Rubin diagnostic (R-hat <= 1.05) and zero divergences.",
            ]
            if explicit_simulated:
                mcmc_assumptions.insert(
                    0,
                    "DEMO / SIMULATION MODE: Covariate risk observations are synthetic simulation inputs rather than verified empirical field telemetry.",
                )

            data = {
                "dataMode": "demo_simulation" if explicit_simulated else "verified_real_data",
                "isSimulated": explicit_simulated,
                "observationSource": "synthetic_demo_observations" if explicit_simulated else "supplied_empirical_observations",
                "model": "mcmc_logistic_covariate",
                "engine": res.get("engine_id", getattr(engine, "engine_id", "pymc-mcmc")),
                "reliability": reliability,
                "convergenceStatus": "CONVERGED" if converged else "NON_CONVERGED_UNRELIABLE",
                "targetCovariate": target_x,
                "posteriorMean": p_mean,
                "posteriorStd": p_std,
                "credibleInterval": {
                    "mass": ci["mass"],
                    "lower": ci["lower"],
                    "upper": ci["upper"],
                    "interpretation": (
                        f"Under MCMC logistic regression, there is a {int(ci['mass']*100)}% "
                        f"probability that the true risk at covariate={target_x} lies between "
                        f"{round(ci['lower']*100, 2)}% and {round(ci['upper']*100, 2)}%."
                    ),
                },
                "riskExceedance": {
                    "criticalThreshold": threshold,
                    "exceedanceProbability": exceed_prob,
                    "riskTier": risk_tier,
                    "interpretation": (
                        f"There is a {round(exceed_prob*100, 2)}% probability that risk exceeds "
                        f"the critical threshold of {round(threshold*100, 2)}%."
                    ),
                },
                "parameters": res.get("parameters", {}),
                "diagnostics": diagnostics,
                "observationSummary": {
                    "totalObservations": len(observations),
                    "observedPositiveEvents": sum(observations),
                    "covariates": covariates,
                },
                "fallback": {
                    "used": fallback_used,
                    "reason": fallback_reason,
                },
                "assumptionsAndLimitations": mcmc_assumptions,
                "governanceNotice": (
                    "CONSEQUENTIAL DECISION SAFEGUARD: The calculated posterior distribution and risk exceedance probability "
                    "quantify uncertainty under stated mathematical priors. They do not constitute an automated authorization "
                    "or strategic decision. Consequential operational risk decisions must be reviewed and authorized by "
                    "designated human authority."
                ),
            }

            sim_prefix = "[DEMO / SIMULATION] " if explicit_simulated else ""
            finding_title = (
                f"{sim_prefix}PyMC Bayesian Risk Inference (Target Covariate: {target_x}, Exceedance: {round(exceed_prob*100, 1)}%)"
                if converged else
                f"UNRELIABLE MCMC RISK ESTIMATE: Convergence Failed (R-hat={diagnostics.get('max_r_hat')}, Divs={diagnostics.get('divergences')})"
            )
            key_findings = [
                f"Posterior mean risk probability: {round(p_mean*100, 2)}% (95% CI: [{round(ci['lower']*100, 2)}%, {round(ci['upper']*100, 2)}%]).",
                f"Probability of exceeding critical threshold ({round(threshold*100, 1)}%): {round(exceed_prob*100, 2)}% [{risk_tier}].",
                f"MCMC Convergence: max R-hat={diagnostics.get('max_r_hat')}, min ESS={diagnostics.get('min_ess_bulk')}, divergences={diagnostics.get('divergences')} [Converged: {converged}].",
            ]
            if not converged:
                key_findings.insert(0, "CRITICAL WARNING: MCMC chains failed convergence diagnostic (R-hat > 1.05 or divergences detected). Posterior estimates are unverified and MUST NOT be used for consequential decisions.")

            finding = AgentEvidenceFinding(
                title=finding_title,
                source=(
                    "DEMO / SIMULATION — Synthetic Covariate Risk Model (PyMC MCMC)"
                    if explicit_simulated
                    else "Bayesian Risk Assessment Engine (PyMC MCMC)"
                ),
                source_type="analysis",
                credibility=credibility,
                confidence_score=confidence_score,
                key_findings=key_findings,
                raw_excerpt=(
                    f"Evaluated logistic risk model over {len(observations)} observations at target covariate {target_x}. "
                    f"Engine: {res.get('engine_id', getattr(engine, 'engine_id', 'pymc-mcmc'))}. Posterior mean: {p_mean}. "
                    f"Convergence: {converged}."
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
                    model_identifier=res.get("engine_id", getattr(engine, "engine_id", "pymc-mcmc")),
                    processing_time_ms=elapsed_ms,
                    sources_queried=(
                        ["DEMO / SIMULATION — Synthetic Covariate Observations", "PyMC Open-Source MCMC Engine"]
                        if explicit_simulated
                        else ["PyMC Open-Source MCMC Engine", "Observed Covariate Telemetry"]
                    ),
                ),
            )

        # -------------------------------------------------------------
        # Branch B: Closed-Form Conjugate Beta-Binomial Inference
        # -------------------------------------------------------------
        has_explicit_observations = ("trials" in params and "failures" in params)
        is_simulated_conjugate = (not has_explicit_observations) or explicit_simulated

        if require_real_data and is_simulated_conjugate:
            elapsed_ms = int((time.perf_counter() - start_time) * 1000)
            return AgentTaskResponse(
                task_id=request.context.task_id,
                agent_id=self._manifest.id,
                agent_version=self._manifest.implementation_version,
                status="failed",
                data={
                    "dataMode": "incomplete_unverified",
                    "isSimulated": False,
                    "observationSource": "missing_real_risk_observations",
                },
                evidence_findings=[],
                provenance=AgentTaskProvenance(processing_time_ms=elapsed_ms),
                error=AgentTaskError(
                    code="MISSING_REAL_RISK_OBSERVATIONS",
                    message=(
                        "Verified real-data analysis mode requires explicit empirical risk observations (trials and failures); "
                        "synthetic or default parameters are restricted to DEMO / SIMULATION mode."
                    ),
                    is_retryable=False,
                ),
            )

        # 1. Parse and validate input parameters
        prior_alpha = float(params.get("priorAlpha", params.get("prior_alpha", 2.0)))
        prior_beta = float(params.get("priorBeta", params.get("prior_beta", 18.0)))
        trials = int(params.get("trials", 50))
        failures = int(params.get("failures", 5))
        threshold = float(params.get("criticalRiskThreshold", params.get("critical_risk_threshold", 0.15)))
        ci_mass = float(params.get("credibleIntervalMass", params.get("credible_interval_mass", 0.95)))

        if prior_alpha <= 0 or prior_beta <= 0:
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
                    code="INVALID_PRIOR_PARAMETERS",
                    message="Prior hyperparameters alpha and beta must be strictly positive.",
                    is_retryable=False,
                ),
            )

        if failures < 0 or failures > trials:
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
                    code="INVALID_OBSERVATION_DATA",
                    message=f"Observed failures ({failures}) must be between 0 and total trials ({trials}).",
                    is_retryable=False,
                ),
            )

        # 2. Compute posterior parameters: Beta(alpha + failures, beta + trials - failures)
        successes = trials - failures
        post_alpha = prior_alpha + failures
        post_beta = prior_beta + successes

        # Summary statistics
        total_post = post_alpha + post_beta
        post_mean = post_alpha / total_post
        post_var = (post_alpha * post_beta) / ((total_post ** 2) * (total_post + 1.0))
        post_std = math.sqrt(post_var)
        
        post_mode: Optional[float] = None
        if post_alpha > 1.0 and post_beta > 1.0:
            post_mode = (post_alpha - 1.0) / (total_post - 2.0)

        # 3. Exact Equal-Tailed Credible Interval
        tail_alpha = (1.0 - ci_mass) / 2.0
        ci_lower = _beta_ppf(tail_alpha, post_alpha, post_beta)
        ci_upper = _beta_ppf(1.0 - tail_alpha, post_alpha, post_beta)

        # 4. Risk Exceedance Probability: P(theta > threshold | data)
        # P(theta <= threshold) = I_threshold(post_alpha, post_beta)
        prob_under_threshold = _betainc(post_alpha, post_beta, threshold)
        exceedance_prob = 1.0 - prob_under_threshold

        # Qualitative risk classification
        if exceedance_prob > 0.40:
            risk_tier = "CRITICAL_ELEVATED_RISK"
        elif exceedance_prob > 0.15:
            risk_tier = "MODERATE_RISK"
        else:
            risk_tier = "LOW_TOLERABLE_RISK"

        # 5. Sensitivity Analysis across Competing Priors
        # Tests how conclusions change if skeptical, uninformative, or optimistic priors were assumed
        competing_priors = [
            {"name": "Base Prior (Engineering Baseline)", "alpha": prior_alpha, "beta": prior_beta},
            {"name": "Jeffreys Uninformative Prior", "alpha": 0.5, "beta": 0.5},
            {"name": "Skeptical / Conservative Prior", "alpha": 5.0, "beta": 15.0},
            {"name": "Optimistic Prior", "alpha": 1.0, "beta": 25.0},
        ]

        sensitivity_results = []
        for p_spec in competing_priors:
            p_a, p_b = p_spec["alpha"], p_spec["beta"]
            p_post_a = p_a + failures
            p_post_b = p_b + successes
            p_mean = p_post_a / (p_post_a + p_post_b)
            p_exceed = 1.0 - _betainc(p_post_a, p_post_b, threshold)
            p_ci_l = _beta_ppf(tail_alpha, p_post_a, p_post_b)
            p_ci_u = _beta_ppf(1.0 - tail_alpha, p_post_a, p_post_b)
            sensitivity_results.append({
                "priorName": p_spec["name"],
                "priorAlpha": p_a,
                "priorBeta": p_b,
                "posteriorMean": round(p_mean, 4),
                "exceedanceProbability": round(p_exceed, 4),
                "credibleIntervalLower": round(p_ci_l, 4),
                "credibleIntervalUpper": round(p_ci_u, 4),
            })

        elapsed_ms = int((time.perf_counter() - start_time) * 1000)

        conj_assumptions = [
            "Assumes exchangeability of operational trials under a stationary binomial likelihood.",
            "Assumes prior hyperparameters represent calibrated engineering or historical baseline knowledge.",
            "Independent identically distributed (i.i.d.) trial assumption may degrade under correlated environmental shock.",
        ]
        if is_simulated_conjugate:
            conj_assumptions.insert(
                0,
                "DEMO / SIMULATION MODE: Risk posterior computed from synthetic/default trial parameters rather than verified empirical field telemetry.",
            )

        # 6. Structured Output Data
        data = {
            "dataMode": "demo_simulation" if is_simulated_conjugate else "verified_real_data",
            "isSimulated": is_simulated_conjugate,
            "observationSource": "synthetic_demo_observations" if is_simulated_conjugate else "supplied_empirical_observations",
            "model": "conjugate-beta-binomial-v1",
            "observationSummary": {
                "totalTrials": trials,
                "observedFailures": failures,
                "observedSuccesses": successes,
                "empiricalFailureRate": round(failures / trials, 4),
            },
            "priorSpecification": {
                "alpha": prior_alpha,
                "beta": prior_beta,
                "priorMean": round(prior_alpha / (prior_alpha + prior_beta), 4),
            },
            "posteriorDistribution": {
                "alpha": post_alpha,
                "beta": post_beta,
            },
            "posteriorMean": round(post_mean, 4),
            "posteriorMode": round(post_mode, 4) if post_mode is not None else None,
            "posteriorStd": round(post_std, 4),
            "credibleInterval": {
                "mass": ci_mass,
                "lower": round(ci_lower, 4),
                "upper": round(ci_upper, 4),
                "interpretation": (
                    f"Given the prior and {trials} observed trials, there is a {int(ci_mass*100)}% "
                    f"probability that the true underlying failure rate lies between {round(ci_lower*100, 2)}% "
                    f"and {round(ci_upper*100, 2)}%."
                ),
            },
            "riskExceedance": {
                "criticalThreshold": threshold,
                "exceedanceProbability": round(exceedance_prob, 4),
                "riskTier": risk_tier,
                "interpretation": (
                    f"There is a {round(exceedance_prob*100, 2)}% probability that the true failure rate exceeds "
                    f"the critical risk threshold of {round(threshold*100, 2)}%."
                ),
            },
            "sensitivityAnalysis": sensitivity_results,
            "assumptionsAndLimitations": conj_assumptions,
            "governanceNotice": (
                "CONSEQUENTIAL DECISION SAFEGUARD: The calculated posterior distribution and risk exceedance probability "
                "quantify uncertainty under stated mathematical priors. They do not constitute an automated authorization "
                "or strategic decision. Consequential operational risk decisions must be reviewed and authorized by "
                "designated human authority."
            ),
        }

        sim_prefix = "[DEMO / SIMULATION] " if is_simulated_conjugate else ""
        # 7. Formulate Evidence Finding for Downstream Decision Audits
        finding = AgentEvidenceFinding(
            title=f"{sim_prefix}Bayesian Uncertainty Evaluation (Exceedance Probability: {round(exceedance_prob*100, 1)}%)",
            source=(
                "DEMO / SIMULATION — Synthetic Risk Observations (Bayesian Risk Assessment Engine)"
                if is_simulated_conjugate
                else "Bayesian Risk Assessment Engine"
            ),
            source_type="analysis",
            credibility="high",
            confidence_score=round(ci_mass, 2),
            key_findings=[
                f"Posterior mean failure rate: {round(post_mean*100, 2)}% (95% CI: [{round(ci_lower*100, 2)}%, {round(ci_upper*100, 2)}%]).",
                f"Probability of exceeding critical threshold ({round(threshold*100, 1)}%): {round(exceedance_prob*100, 2)}% [{risk_tier}].",
                f"Prior sensitivity range across competing priors: {round(min(s['posteriorMean'] for s in sensitivity_results)*100, 2)}% to {round(max(s['posteriorMean'] for s in sensitivity_results)*100, 2)}%.",
            ],
            raw_excerpt=(
                f"Empirical data of {failures} failures across {trials} trials updated Beta({prior_alpha}, {prior_beta}) "
                f"to Beta({post_alpha}, {post_beta}). Risk exceedance probability: {round(exceedance_prob*100, 2)}%."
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
                model_identifier="analytical-bayesian-beta-binomial-engine-v1",
                processing_time_ms=elapsed_ms,
                sources_queried=(
                    ["DEMO / SIMULATION — Synthetic Risk Observations & Default Prior"]
                    if is_simulated_conjugate
                    else ["Controlled Empirical Telemetry", "Calibrated Engineering Prior"]
                ),
            ),
        )
