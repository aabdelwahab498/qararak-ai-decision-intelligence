import os
import pytest
from app.agents.adapters.pymc_engine import (
    ConjugateReferenceBackend,
    ContainerPyMCBackend,
    get_pymc_engine,
)


def test_conjugate_reference_backend_beta_binomial():
    backend = ConjugateReferenceBackend()
    assert backend.engine_id == "bayesian.conjugate-reference-v1"
    assert backend.is_available() is True

    spec = {
        "model_type": "conjugate_beta_binomial",
        "prior_alpha": 2.0,
        "prior_beta": 18.0,
        "trials": 50,
        "failures": 7,
        "critical_risk_threshold": 0.15,
        "credible_interval_mass": 0.95,
    }
    res = backend.run_inference(spec)
    assert res["status"] == "success"
    assert res["engine_id"] == "bayesian.conjugate-reference-v1"
    assert res["posterior_alpha"] == 9.0
    assert res["posterior_beta"] == 61.0
    assert abs(res["posterior_mean"] - (9.0 / 70.0)) < 1e-3
    assert res["credible_interval"]["lower"] < res["posterior_mean"] < res["credible_interval"]["upper"]
    assert res["diagnostics"]["converged"] is True


def test_conjugate_reference_backend_logistic_fallback():
    backend = ConjugateReferenceBackend()
    spec = {
        "model_type": "mcmc_logistic_covariate",
        "covariates": [5.0, 10.0, 15.0, 20.0, 25.0],
        "observations": [0, 0, 1, 0, 1],
        "target_covariate": 18.0,
        "critical_risk_threshold": 0.15,
    }
    res = backend.run_inference(spec)
    assert res["status"] == "success"
    assert res["engine_id"] == "bayesian.conjugate-reference-v1"
    assert 0.0 < res["posterior_mean"] < 1.0
    assert res["credible_interval"]["lower"] <= res["posterior_mean"] <= res["credible_interval"]["upper"]
    assert res["diagnostics"]["converged"] is True


def test_get_pymc_engine_factory():
    # Explicit reference tier
    engine_ref = get_pymc_engine(preferred_tier="reference")
    assert isinstance(engine_ref, ConjugateReferenceBackend)

    # Env var override
    old_env = os.environ.get("PYMC_ENGINE_BACKEND")
    try:
        os.environ["PYMC_ENGINE_BACKEND"] = "reference"
        engine_env = get_pymc_engine()
        assert isinstance(engine_env, ConjugateReferenceBackend)
    finally:
        if old_env is not None:
            os.environ["PYMC_ENGINE_BACKEND"] = old_env
        else:
            os.environ.pop("PYMC_ENGINE_BACKEND", None)


@pytest.mark.skipif(
    not ContainerPyMCBackend().is_available(),
    reason="Docker runtime decision-intel-pymc:5.16.2 not available"
)
def test_container_pymc_backend_mcmc():
    backend = ContainerPyMCBackend()
    assert backend.engine_id == "pymc.container-nuts-v5.16.2"

    spec = {
        "model_type": "mcmc_logistic_covariate",
        "covariates": [4.0, 8.0, 12.0, 16.0, 20.0],
        "observations": [0, 0, 1, 0, 1],
        "target_covariate": 15.0,
        "draws": 200,
        "tune": 200,
        "chains": 2,
        "cores": 1,
        "random_seed": 42,
    }
    res = backend.run_inference(spec, timeout_seconds=90.0)
    assert res["status"] == "success"
    assert res["engine_id"] == "pymc.container-nuts-v5.16.2"
    assert 0.0 < res["posterior_mean"] < 1.0
    assert res["credible_interval"]["lower"] <= res["posterior_mean"] <= res["credible_interval"]["upper"]

    # Verify ArviZ convergence diagnostics
    diag = res["diagnostics"]
    assert diag["chains"] == 2
    assert diag["draws"] == 200
    assert diag["max_r_hat"] <= 1.05
    assert diag["divergences"] == 0
    assert diag["converged"] is True

    # Verify parameter posteriors
    assert "alpha" in res["parameters"]
    assert "beta" in res["parameters"]
    assert "mean" in res["parameters"]["beta"]
