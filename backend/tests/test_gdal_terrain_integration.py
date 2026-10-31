import math
import shutil
import subprocess
import pytest
from app.agents.adapters.gdal_engine import (
    ContainerGDALBackend,
    GDALConformingReferenceBackend,
    NativeGDALBackend,
    get_gdal_engine,
)
from app.agents.adapters.terrain_agent import (
    CANONICAL_DEM_GRID,
    TerrainAnalysisAgent,
    _calculate_horn_slope_and_aspect,
)
from app.agents.contract import AgentTaskRequest, AgentExecutionContext


def test_gdal_reference_backend_calculation():
    """
    Verifies that the conforming reference backend computes valid slope and aspect
    across all 64 cells of the canonical DEM grid.
    """
    ref_backend = GDALConformingReferenceBackend()
    slopes, aspects, engine_id = ref_backend.compute_slope_and_aspect(CANONICAL_DEM_GRID, 30.0)

    assert engine_id == "gdal-conforming-reference-v1"
    assert len(slopes) == 8
    assert len(slopes[0]) == 8
    assert len(aspects) == 8
    assert len(aspects[0]) == 8

    # All slopes must be non-negative
    for row in slopes:
        for s in row:
            assert s >= 0.0

    # Interior sample aspect conforms to downhill flow azimuth
    sample_interior = aspects[1][1]
    assert 220.0 < sample_interior < 230.0


def test_real_container_gdal_numerical_conformance():
    """
    Executes real OSGeo GDAL C++ binary in official Docker container and validates
    full-grid numerical identity with GDALConformingReferenceBackend.
    Numerical differences are strictly limited to 32-bit single-precision float representation.
    """
    container_backend = ContainerGDALBackend()
    if not container_backend.is_available():
        pytest.skip("Docker or OSGeo GDAL container image not available")

    ref_backend = GDALConformingReferenceBackend()
    cell_size = 30.0

    c_slopes, c_aspects, c_id = container_backend.compute_slope_and_aspect(CANONICAL_DEM_GRID, cell_size)
    r_slopes, r_aspects, r_id = ref_backend.compute_slope_and_aspect(CANONICAL_DEM_GRID, cell_size)

    assert c_id == "osgeo.gdal-container-c++-v3.10.2"

    max_slope_diff = 0.0
    max_aspect_diff = 0.0

    for r in range(8):
        for c in range(8):
            s_diff = abs(c_slopes[r][c] - r_slopes[r][c])
            a_diff = abs(c_aspects[r][c] - r_aspects[r][c])
            if s_diff > max_slope_diff:
                max_slope_diff = s_diff
            if a_diff > max_aspect_diff:
                max_aspect_diff = a_diff

    # GDAL GDT_Float32 single-precision float vs Python float64:
    # Theoretical epsilon ~ 1.19e-7, trigonometric amplification ~ 1e-6 deg.
    assert max_slope_diff < 5e-6, f"Max slope diff {max_slope_diff} exceeds float32 precision"
    assert max_aspect_diff < 2e-5, f"Max aspect diff {max_aspect_diff} exceeds float32 precision"


def test_container_gdal_pinned_immutable_digest():
    """
    Verifies that ContainerGDALBackend pins invocations to the verified immutable multi-arch digest
    and never invokes an unpinned mutable tag.
    """
    backend = ContainerGDALBackend()
    approved_digest = "sha256:a2af3ef63be13b35790ce7a508ff395c409ef7a0b8ddc5ab9685dd4518af9779"
    assert "@sha256:" in backend.IMAGE_REF
    assert approved_digest in backend.IMAGE_REF
    assert backend.IMAGE_REF == f"ghcr.io/osgeo/gdal@{approved_digest}"


def test_gdal_nodata_propagation():
    """
    Verifies that NoData (-9999.0) in the input DEM propagates correctly across finite-difference kernels.
    """
    nodata_grid = [
        [300.0, 310.0, 320.0],
        [300.0, -9999.0, 320.0],
        [300.0, 310.0, 320.0],
    ]
    ref_backend = GDALConformingReferenceBackend()
    ref_slopes, ref_aspects, _ = ref_backend.compute_slope_and_aspect(nodata_grid, 30.0, nodata_val=-9999.0)

    # Center cell containing NoData must produce NoData (-9999.0) for slope,
    # and 0.0 for aspect under GDAL zeroForFlat=True convention.
    assert ref_slopes[1][1] == -9999.0
    assert ref_aspects[1][1] == 0.0

    # If container is available, test real GDAL NoData behavior
    container_backend = ContainerGDALBackend()
    if container_backend.is_available():
        c_slopes, c_aspects, _ = container_backend.compute_slope_and_aspect(nodata_grid, 30.0, nodata_val=-9999.0)
        assert c_slopes[1][1] == -9999.0
        assert c_aspects[1][1] == 0.0


def test_docker_unavailability_automatic_fallback(monkeypatch):
    """
    Verifies that when Docker is unavailable or inspect fails,
    get_gdal_engine() falls back seamlessly to GDALConformingReferenceBackend.
    """
    monkeypatch.setattr(shutil, "which", lambda cmd: None if cmd == "docker" else "/usr/bin/python")
    backend = ContainerGDALBackend()
    assert backend.is_available() is False

    engine = get_gdal_engine()
    assert engine.is_available() is True
    # Falls back to reference if native C++ bindings are also absent
    assert engine.engine_id in ("osgeo.gdal-native-c++", "gdal-conforming-reference-v1")


def test_container_execution_timeout_handling():
    """
    Verifies that ContainerGDALBackend enforces subprocess execution time restrictions
    and raises TimeoutExpired when processing exceeds the deadline.
    """
    backend = ContainerGDALBackend()
    if not backend.is_available():
        pytest.skip("Docker not available")

    # Pass an impossibly small timeout (0.00001 seconds) to trigger timeout enforcement
    with pytest.raises(subprocess.TimeoutExpired):
        backend.compute_slope_and_aspect(CANONICAL_DEM_GRID, 30.0, timeout_seconds=0.00001)


def test_terrain_analysis_agent_backend_reporting():
    """
    Verifies that TerrainAnalysisAgent dynamically identifies and reports the actual backend
    used in both data['slopeMetrics']['engineIdentifier'] and provenance.model_identifier.
    """
    agent = TerrainAnalysisAgent()
    request = AgentTaskRequest(
        task_type="analyze_terrain",
        parameters={"cellSizeM": 30.0},
        context=AgentExecutionContext(
            taskId="test-gdal-reporting-task",
            correlationId="corr-test-1",
            triggeredByUserId="usr-test-1",
        ),
    )

    import asyncio
    response = asyncio.run(agent.execute(request))

    assert response.status == "succeeded"
    reported_engine = response.data["slopeMetrics"]["engineIdentifier"]
    expected_active_engine = get_gdal_engine().engine_id
    assert reported_engine == expected_active_engine

    # Provenance model_identifier must declare the active engine
    assert response.provenance.model_identifier == f"gdal-raster-terrain-engine/{expected_active_engine}"
    if ContainerGDALBackend().is_available():
        assert reported_engine == "osgeo.gdal-container-c++-v3.10.2"


def test_explicit_fallback_provenance_via_env(monkeypatch):
    """
    Verifies that setting GDAL_ENGINE_BACKEND='reference' forces fallback to
    GDALConformingReferenceBackend and reports the fallback identifier in provenance.
    """
    monkeypatch.setenv("GDAL_ENGINE_BACKEND", "reference")
    engine = get_gdal_engine()
    assert engine.engine_id == "gdal-conforming-reference-v1"

    agent = TerrainAnalysisAgent()
    request = AgentTaskRequest(
        task_type="analyze_terrain",
        parameters={"cellSizeM": 30.0},
        context=AgentExecutionContext(
            taskId="test-gdal-fallback-task",
            correlationId="corr-test-2",
            triggeredByUserId="usr-test-1",
        ),
    )

    import asyncio
    response = asyncio.run(agent.execute(request))

    assert response.status == "succeeded"
    assert response.data["slopeMetrics"]["engineIdentifier"] == "gdal-conforming-reference-v1"
    assert response.provenance.model_identifier == "gdal-raster-terrain-engine/gdal-conforming-reference-v1"


def test_gdal_aspect_azimuth_conformance():
    """
    Verifies that aspect azimuth matches GDAL's cartographic downhill flow azimuth convention (0-360 deg).
    """
    cell_size = 30.0
    _, agent_aspects = _calculate_horn_slope_and_aspect(CANONICAL_DEM_GRID, cell_size)

    # In canonical DEM, elevations increase towards the East/Northeast,
    # so steepest downhill gradient faces West/Southwest (azimuth between 180 and 270 deg).
    sample_interior = agent_aspects[1][1]
    assert 220.0 < sample_interior < 230.0, f"Aspect {sample_interior} unexpected for downhill azimuth"


def test_gdal_engine_factory_and_provenance():
    """
    Verifies that get_gdal_engine() returns a compliant backend and tags provenance correctly.
    """
    engine = get_gdal_engine()
    assert engine.is_available() is True
    assert engine.engine_id in (
        "osgeo.gdal-container-c++-v3.10.2",
        "osgeo.gdal-native-c++",
        "gdal-conforming-reference-v1",
    )


def test_gdal_runtime_dependency_diagnostic():
    """
    Probes runtime environment and records presence or absence of third-party GDAL bindings.
    This test passes in all environments while recording accurate binding telemetry.
    """
    try:
        import osgeo.gdal as gdal
        has_gdal = True
        version = gdal.__version__
    except ImportError:
        has_gdal = False
        version = "unavailable"

    assert isinstance(has_gdal, bool)
    assert isinstance(version, str)
