import pytest
from app.agents.adapters.terrain_agent import TerrainAnalysisAgent, CANONICAL_DEM_GRID
from app.agents.contract import AgentExecutionContext, AgentTaskRequest
from app.agents.dispatcher import AgentDispatcher
from app.agents.registry import AgentRegistry


@pytest.fixture
def terrain_agent():
    return TerrainAnalysisAgent()


@pytest.mark.asyncio
async def test_terrain_agent_manifest(terrain_agent):
    manifest = terrain_agent.manifest
    assert manifest.id == "terrain-analysis-agent"
    assert manifest.category == "geospatial"
    assert "analyze_terrain" in manifest.supported_task_types
    assert "assess_geospatial_suitability" in manifest.supported_task_types
    assert await terrain_agent.check_readiness() is True


@pytest.mark.asyncio
async def test_terrain_agent_canonical_computation(terrain_agent):
    """
    Verifies deterministic geospatial computation:
    - Elevation metrics (min, max, mean, relief)
    - Horn's 3x3 finite difference slope gradient
    - Aspect compass octants
    - Land-cover classification breakdown and Shannon diversity index
    - GeoJSON feature export
    """
    request = AgentTaskRequest(
        taskType="analyze_terrain",
        context=AgentExecutionContext(
            correlationId="corr-test-terrain",
            taskId="task-terrain-1",
            triggeredByUserId="usr-test-geospatial-analyst",
        ),
        parameters={
            "cellSizeM": 30.0,
            "slopeThresholdDeg": 15.0,
            "boundingBox": {
                "west": 14.250,
                "south": 49.850,
                "east": 14.350,
                "north": 49.950,
            },
        },
    )

    response = await terrain_agent.execute(request)
    assert response.status == "succeeded"
    assert response.error is None
    data = response.data

    # 1. Elevation Metrics
    elev = data["elevationMetrics"]
    assert elev["minM"] == 295.0
    assert elev["maxM"] == 385.0
    assert elev["verticalReliefM"] == 90.0
    assert 320.0 < elev["meanM"] < 330.0
    assert elev["minM"] <= elev["medianM"] <= elev["maxM"]

    # 2. Slope Metrics (Horn's algorithm)
    slope = data["slopeMetrics"]
    assert slope["algorithm"] == "Horn's 3x3 finite-difference gradient"
    assert 5.0 < slope["meanSlopeDeg"] < 25.0
    assert slope["maxSlopeDeg"] > slope["meanSlopeDeg"]
    assert slope["slopeThresholdDeg"] == 15.0
    assert 0.0 <= slope["areaExceedingThresholdPct"] <= 100.0

    # Slope distribution breakdown
    dist = slope["slopeDistribution"]
    total_pct = (
        dist["flat_under_5deg_pct"]
        + dist["gentle_5_to_15deg_pct"]
        + dist["moderate_15_to_25deg_pct"]
        + dist["steep_over_25deg_pct"]
    )
    assert 99.9 <= total_pct <= 100.1

    # 3. Aspect Metrics
    aspect = data["aspectMetrics"]
    octants = aspect["octantDistributionPct"]
    assert sum(octants.values()) >= 99.0
    assert "primaryOrientation" in aspect

    # 4. Land-Cover Metrics
    lc = data["landCoverMetrics"]
    assert "Dense Forest / Woodland" in lc["classDistributionPct"]
    assert lc["dominantClass"] in lc["classDistributionPct"]
    assert lc["shannonDiversityIndex"] > 0.5

    # 5. Data Quality
    dq = data["dataQuality"]
    assert dq["gridRows"] == 8
    assert dq["gridCols"] == 8
    assert dq["totalPixels"] == 64
    assert dq["validPixelPct"] == 100.0
    assert dq["nodataCount"] == 0

    # 6. GeoJSON export
    gj = data["geoJsonSummary"]
    assert gj["type"] == "FeatureCollection"
    assert len(gj["features"]) == 1
    poly = gj["features"][0]["geometry"]["coordinates"][0]
    assert len(poly) == 5  # Closed polygon: 4 corners + closing point
    assert gj["features"][0]["properties"]["crs"] == "EPSG:4326"

    # 7. Auditable Governance and Safety Notices
    assert len(data["assumptionsAndLimitations"]) >= 3
    assert "CONSEQUENTIAL DECISION SAFEGUARD" in data["governanceNotice"]

    # 8. Evidence Findings
    assert len(response.evidence_findings) == 1
    finding = response.evidence_findings[0]
    assert finding.credibility == "high"
    assert "Geospatial Terrain Characterization" in finding.title


@pytest.mark.asyncio
async def test_terrain_agent_custom_grid(terrain_agent):
    # Custom 4x4 flat plane with slight East slope
    custom_dem = [
        [100.0, 102.0, 104.0, 106.0],
        [100.0, 102.0, 104.0, 106.0],
        [100.0, 102.0, 104.0, 106.0],
        [100.0, 102.0, 104.0, 106.0],
    ]
    request = AgentTaskRequest(
        taskType="assess_geospatial_suitability",
        context=AgentExecutionContext(
            correlationId="corr-custom-grid",
            taskId="task-custom-1",
            triggeredByUserId="usr-analyst",
        ),
        parameters={
            "gridData": custom_dem,
            "cellSizeM": 20.0,
        },
    )
    response = await terrain_agent.execute(request)
    assert response.status == "succeeded"
    assert response.data["elevationMetrics"]["minM"] == 100.0
    assert response.data["elevationMetrics"]["maxM"] == 106.0


@pytest.mark.asyncio
async def test_terrain_agent_error_handling(terrain_agent):
    # Test 1: Grid too small (<3x3)
    req_small = AgentTaskRequest(
        taskType="analyze_terrain",
        context=AgentExecutionContext(
            correlationId="corr-err",
            taskId="task-small",
            triggeredByUserId="usr-test",
        ),
        parameters={"gridData": [[1.0, 2.0], [3.0, 4.0]]},
    )
    resp_small = await terrain_agent.execute(req_small)
    assert resp_small.status == "failed"
    assert resp_small.error.code == "INVALID_GRID_DIMENSIONS"

    # Test 2: Inconsistent row length
    req_inconsistent = AgentTaskRequest(
        taskType="analyze_terrain",
        context=AgentExecutionContext(
            correlationId="corr-err",
            taskId="task-inconsistent",
            triggeredByUserId="usr-test",
        ),
        parameters={"gridData": [[1.0, 2.0, 3.0], [4.0, 5.0], [6.0, 7.0, 8.0]]},
    )
    resp_inconsistent = await terrain_agent.execute(req_inconsistent)
    assert resp_inconsistent.status == "failed"
    assert resp_inconsistent.error.code == "INCONSISTENT_ROW_LENGTH"

    # Test 3: Unsupported task type
    req_unsupported = AgentTaskRequest(
        taskType="unknown_terrain_op",
        context=AgentExecutionContext(
            correlationId="corr-err",
            taskId="task-unsupported",
            triggeredByUserId="usr-test",
        ),
    )
    resp_unsupported = await terrain_agent.execute(req_unsupported)
    assert resp_unsupported.status == "failed"
    assert resp_unsupported.error.code == "UNSUPPORTED_TASK_TYPE"


@pytest.mark.asyncio
async def test_terrain_agent_dispatcher_integration():
    registry = AgentRegistry()
    agent = TerrainAnalysisAgent()
    registry.register(agent)
    dispatcher = AgentDispatcher(registry=registry)

    request = AgentTaskRequest(
        taskType="analyze_terrain",
        context=AgentExecutionContext(
            correlationId="corr-disp",
            taskId="task-disp-geo",
            triggeredByUserId="usr-analyst",
        ),
    )

    response = await dispatcher.dispatch(agent_id="terrain-analysis-agent", request=request)
    assert response.status == "succeeded"
    assert "elevationMetrics" in response.data
