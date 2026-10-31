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

# Canonical 8x8 sample Digital Elevation Model (DEM) in meters (30m resolution)
# Represents a typical rolling valley-to-ridge terrain transition for non-sensitive demonstration
CANONICAL_DEM_GRID: List[List[float]] = [
    [310.5, 312.0, 315.5, 322.0, 335.0, 350.5, 368.0, 385.0],
    [308.0, 310.5, 313.0, 319.5, 331.0, 347.0, 364.5, 382.0],
    [305.0, 307.0, 310.0, 316.0, 326.5, 342.0, 360.0, 378.5],
    [302.5, 304.0, 306.5, 312.0, 321.0, 336.5, 354.0, 372.0],
    [300.0, 301.5, 303.5, 308.0, 316.0, 330.0, 347.5, 365.0],
    [298.5, 299.0, 301.0, 305.0, 312.0, 324.5, 340.0, 358.5],
    [297.0, 297.5, 299.0, 302.5, 308.5, 319.0, 333.5, 351.0],
    [295.0, 296.0, 297.0, 300.0, 305.0, 314.0, 327.0, 343.5],
]

# Canonical land-cover classes matching the 8x8 DEM grid:
# 1: Water, 2: Open Grassland, 3: Shrub/Scrub, 4: Dense Forest, 5: Built/Infrastructure, 6: Bare Rock
CANONICAL_LAND_COVER_GRID: List[List[int]] = [
    [4, 4, 4, 3, 3, 2, 6, 6],
    [4, 4, 4, 3, 3, 2, 2, 6],
    [4, 4, 3, 3, 2, 2, 2, 6],
    [4, 3, 3, 2, 2, 5, 2, 2],
    [3, 3, 2, 2, 5, 5, 2, 2],
    [2, 2, 2, 2, 2, 2, 3, 3],
    [1, 2, 2, 2, 2, 3, 4, 4],
    [1, 1, 2, 2, 3, 4, 4, 4],
]

LAND_COVER_CLASS_NAMES: Dict[int, str] = {
    0: "Unclassified",
    1: "Surface Water / Wetland",
    2: "Open Grassland / Field",
    3: "Shrub / Transitional Scrub",
    4: "Dense Forest / Woodland",
    5: "Built / Paved Infrastructure",
    6: "Bare Rock / Talus",
}


from app.agents.adapters.gdal_engine import get_gdal_engine


def _calculate_horn_slope_and_aspect(
    dem: List[List[float]],
    cell_size_m: float,
) -> Tuple[List[List[float]], List[List[float]]]:
    """
    Computes slope (in degrees) and aspect (in azimuth degrees 0-360) using the active GDAL engine.
    Adheres strictly to GDAL's gdaldem_lib.cpp: Horn's algorithm, INTERPOL edge boundary extrapolation,
    and GRASS 4.1 downhill aspect azimuth convention.
    """
    engine = get_gdal_engine()
    slopes, aspects, _ = engine.compute_slope_and_aspect(dem, cell_size_m)
    return slopes, aspects



class TerrainAnalysisAgent(BaseAgent):
    """
    Approved Strategic Decision Intelligence Agent: Terrain & Geospatial Analysis Agent.
    
    Provides deterministic geospatial analysis, elevation profiling, Horn's algorithm slope
    calculation, aspect orientation, and land-cover distribution assessment.
    
    Adheres strictly to the project safety boundary:
    Non-tactical environmental characterization; no targeting, weapon employment, or attack-routing.
    """

    def __init__(self):
        self._manifest = AgentManifest(
            id="terrain-analysis-agent",
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="geospatial",
            name="Terrain & Geospatial Analysis Agent",
            description=(
                "Performs deterministic terrain elevation profiling, Horn's slope gradient calculations, "
                "aspect orientation, and land-cover distribution analysis for strategic environmental decision support."
            ),
            capabilities=[
                "terrain_elevation_profiling",
                "slope_aspect_gradient_analysis",
                "land_cover_distribution_assessment",
                "geospatial_quality_verification",
                "geojson_analytical_export",
            ],
            supported_task_types=["analyze_terrain", "assess_geospatial_suitability"],
            input_schema={
                "type": "object",
                "properties": {
                    "gridData": {
                        "type": "array",
                        "items": {"type": "array", "items": {"type": "number"}},
                        "description": "Optional 2D elevation grid in meters. Defaults to canonical reference DEM.",
                    },
                    "landCoverGrid": {
                        "type": "array",
                        "items": {"type": "array", "items": {"type": "integer"}},
                        "description": "Optional 2D integer land cover class grid.",
                    },
                    "cellSizeM": {"type": "number", "minimum": 1.0, "default": 30.0, "description": "Cell size in meters"},
                    "slopeThresholdDeg": {"type": "number", "minimum": 1.0, "default": 15.0, "description": "Slope threshold for suitability analysis"},
                    "boundingBox": {
                        "type": "object",
                        "properties": {
                            "west": {"type": "number"},
                            "south": {"type": "number"},
                            "east": {"type": "number"},
                            "north": {"type": "number"},
                        },
                        "description": "Bounding box in WGS84 decimal degrees",
                    },
                },
                "additionalProperties": True,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "elevationMetrics": {"type": "object"},
                    "slopeMetrics": {"type": "object"},
                    "aspectMetrics": {"type": "object"},
                    "landCoverMetrics": {"type": "object"},
                    "dataQuality": {"type": "object"},
                    "geoJsonSummary": {"type": "object"},
                    "assumptionsAndLimitations": {"type": "array"},
                    "governanceNotice": {"type": "string"},
                },
                "required": [
                    "elevationMetrics",
                    "slopeMetrics",
                    "landCoverMetrics",
                    "dataQuality",
                    "geoJsonSummary",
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
        Executes real geospatial and terrain computations using Horn's algorithm.
        Outputs structured elevation, slope, aspect, land-cover, and quality statistics.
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
        raw_grid = params.get("gridData", params.get("grid_data"))
        using_canonical_grid = raw_grid is None
        is_simulated = (
            using_canonical_grid
            or bool(params.get("isSimulated", False))
            or params.get("dataMode") == "demo_simulation"
        )
        require_real_data = bool(
            params.get("requireRealData", False)
            or params.get("executionMode") == "verified_real_data"
            or params.get("allowSimulation") is False
        )

        if require_real_data and is_simulated:
            elapsed_ms = int((time.perf_counter() - start_time) * 1000)
            return AgentTaskResponse(
                task_id=request.context.task_id,
                agent_id=self._manifest.id,
                agent_version=self._manifest.implementation_version,
                status="failed",
                data={
                    "dataMode": "incomplete_unverified",
                    "isSimulated": False,
                    "terrainSource": "missing_real_dem_grid",
                },
                evidence_findings=[],
                provenance=AgentTaskProvenance(processing_time_ms=elapsed_ms),
                error=AgentTaskError(
                    code="MISSING_REAL_TERRAIN_DATA",
                    message=(
                        "Verified real-data analysis mode requires an explicit DEM raster/grid (gridData); "
                        "the canonical 8x8 demo grid is restricted to DEMO / SIMULATION mode."
                    ),
                    is_retryable=False,
                ),
            )

        dem_grid: List[List[float]] = raw_grid if raw_grid is not None else CANONICAL_DEM_GRID
        lc_grid: List[List[int]] = params.get("landCoverGrid", params.get("land_cover_grid", CANONICAL_LAND_COVER_GRID))
        cell_size: float = float(params.get("cellSizeM", params.get("cell_size_m", 30.0)))
        slope_threshold: float = float(params.get("slopeThresholdDeg", params.get("slope_threshold_deg", 15.0)))
        bbox: Dict[str, float] = params.get("boundingBox", params.get("bounding_box", {
            "west": 14.250,
            "south": 49.850,
            "east": 14.350,
            "north": 49.950,
        }))

        # 1. Validation and Data Quality Checks
        rows = len(dem_grid)
        if rows < 3 or len(dem_grid[0]) < 3:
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
                    code="INVALID_GRID_DIMENSIONS",
                    message="Elevation grid must have at least 3 rows and 3 columns for 3x3 kernel processing.",
                    is_retryable=False,
                ),
            )

        cols = len(dem_grid[0])
        all_elevations: List[float] = []
        nodata_count = 0
        for r_idx, r in enumerate(dem_grid):
            if len(r) != cols:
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
                        code="INCONSISTENT_ROW_LENGTH",
                        message=f"Row {r_idx} has {len(r)} columns, expected {cols}.",
                        is_retryable=False,
                    ),
                )
            for val in r:
                if val is None or math.isnan(val) or val <= -999.0:
                    nodata_count += 1
                else:
                    all_elevations.append(val)

        total_pixels = rows * cols
        valid_pixel_pct = round(((total_pixels - nodata_count) / total_pixels) * 100.0, 2)

        # 2. Elevation Metrics
        sorted_elev = sorted(all_elevations)
        elev_min = sorted_elev[0]
        elev_max = sorted_elev[-1]
        elev_mean = sum(sorted_elev) / len(sorted_elev)
        elev_median = sorted_elev[len(sorted_elev) // 2]
        elev_var = sum((x - elev_mean) ** 2 for x in sorted_elev) / len(sorted_elev)
        elev_std = math.sqrt(elev_var)
        relief = elev_max - elev_min

        # 3. Slope and Aspect Computation via GDAL Engine
        gdal_engine = get_gdal_engine()
        slopes, aspects, engine_id = gdal_engine.compute_slope_and_aspect(dem_grid, cell_size)
        flat_slopes = [s for sublist in slopes for s in sublist]
        mean_slope = sum(flat_slopes) / len(flat_slopes)
        max_slope = max(flat_slopes)

        # Slope Classification Breakdown (Standard Geomorphic Bins)
        slope_flat_count = sum(1 for s in flat_slopes if s < 5.0)
        slope_gentle_count = sum(1 for s in flat_slopes if 5.0 <= s < 15.0)
        slope_moderate_count = sum(1 for s in flat_slopes if 15.0 <= s < 25.0)
        slope_steep_count = sum(1 for s in flat_slopes if s >= 25.0)
        exceed_slope_count = sum(1 for s in flat_slopes if s >= slope_threshold)

        slope_classes = {
            "flat_under_5deg_pct": round((slope_flat_count / total_pixels) * 100.0, 2),
            "gentle_5_to_15deg_pct": round((slope_gentle_count / total_pixels) * 100.0, 2),
            "moderate_15_to_25deg_pct": round((slope_moderate_count / total_pixels) * 100.0, 2),
            "steep_over_25deg_pct": round((slope_steep_count / total_pixels) * 100.0, 2),
        }
        slope_exceedance_pct = round((exceed_slope_count / total_pixels) * 100.0, 2)

        # Aspect Octants
        octants = {"North": 0, "Northeast": 0, "East": 0, "Southeast": 0, "South": 0, "Southwest": 0, "West": 0, "Northwest": 0, "Flat": 0}
        for sublist in aspects:
            for a in sublist:
                if a < 0.0:
                    octants["Flat"] += 1
                elif 337.5 <= a or a < 22.5:
                    octants["North"] += 1
                elif 22.5 <= a < 67.5:
                    octants["Northeast"] += 1
                elif 67.5 <= a < 112.5:
                    octants["East"] += 1
                elif 112.5 <= a < 157.5:
                    octants["Southeast"] += 1
                elif 157.5 <= a < 202.5:
                    octants["South"] += 1
                elif 202.5 <= a < 247.5:
                    octants["Southwest"] += 1
                elif 247.5 <= a < 292.5:
                    octants["West"] += 1
                else:
                    octants["Northwest"] += 1

        aspect_percentages = {k: round((v / total_pixels) * 100.0, 2) for k, v in octants.items()}

        # 4. Land Cover Classification Metrics
        lc_counts: Dict[int, int] = {}
        for r in lc_grid:
            for code in r:
                lc_counts[code] = lc_counts.get(code, 0) + 1

        lc_percentages = {
            LAND_COVER_CLASS_NAMES.get(k, f"Class_{k}"): round((v / total_pixels) * 100.0, 2)
            for k, v in sorted(lc_counts.items())
        }
        dominant_code = max(lc_counts.items(), key=lambda item: item[1])[0]
        dominant_name = LAND_COVER_CLASS_NAMES.get(dominant_code, f"Class_{dominant_code}")

        # Shannon Diversity Index for Land Cover
        shannon_index = 0.0
        for count in lc_counts.values():
            if count > 0:
                p_i = count / total_pixels
                shannon_index -= p_i * math.log(p_i)

        # 5. GeoJSON Boundary Representation
        geojson_feature = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[
                            [bbox["west"], bbox["south"]],
                            [bbox["east"], bbox["south"]],
                            [bbox["east"], bbox["north"]],
                            [bbox["west"], bbox["north"]],
                            [bbox["west"], bbox["south"]],
                        ]],
                    },
                    "properties": {
                        "spatialResolutionMeters": cell_size,
                        "elevationRangeMeters": [round(elev_min, 1), round(elev_max, 1)],
                        "meanSlopeDegrees": round(mean_slope, 2),
                        "dominantLandCover": dominant_name,
                        "crs": "EPSG:4326",
                    },
                }
            ],
        }

        elapsed_ms = int((time.perf_counter() - start_time) * 1000)

        assumptions_list = [
            "Elevation grid assumes bilinear spatial continuity between raster sample points.",
            f"Slope calculations use GDAL Horn's algorithm with cell size {cell_size}m; sub-pixel elevation micro-relief is unrepresented.",
            "Boundary cells are evaluated using GDAL linear edge extrapolation (INTERPOL: 2*a - b).",
            "Land-cover classes are mapped to discrete categorical bins without soft classification boundaries.",
            "Georeferencing assumes WGS84 ellipsoidal model (EPSG:4326).",
        ]
        if is_simulated:
            assumptions_list.insert(
                0,
                "DEMO / SIMULATION MODE: Terrain metrics were computed over the canonical 8x8 synthetic reference DEM grid; no site-specific real-world DEM raster was supplied.",
            )

        data_mode = "demo_simulation" if is_simulated else "verified_real_data"
        terrain_source = (
            "canonical_demo_grid_simulation"
            if using_canonical_grid
            else ("simulated_custom_grid" if is_simulated else "user_supplied_dem_grid")
        )

        # 6. Structured Output Data
        data = {
            "dataMode": data_mode,
            "isSimulated": is_simulated,
            "terrainSource": terrain_source,
            "elevationMetrics": {
                "minM": round(elev_min, 2),
                "maxM": round(elev_max, 2),
                "meanM": round(elev_mean, 2),
                "medianM": round(elev_median, 2),
                "stdM": round(elev_std, 2),
                "verticalReliefM": round(relief, 2),
            },
            "slopeMetrics": {
                "algorithm": "Horn's 3x3 finite-difference gradient",
                "openSourceLibrary": "OSGeo/GDAL (gdaldem_lib.cpp)",
                "engineIdentifier": engine_id,
                "meanSlopeDeg": round(mean_slope, 2),
                "maxSlopeDeg": round(max_slope, 2),
                "slopeThresholdDeg": slope_threshold,
                "areaExceedingThresholdPct": slope_exceedance_pct,
                "slopeDistribution": slope_classes,
            },
            "aspectMetrics": {
                "octantDistributionPct": aspect_percentages,
                "primaryOrientation": max((k for k in aspect_percentages if k != "Flat"), key=lambda k: aspect_percentages[k]),
            },
            "landCoverMetrics": {
                "dominantClass": dominant_name,
                "classDistributionPct": lc_percentages,
                "shannonDiversityIndex": round(shannon_index, 3),
            },
            "dataQuality": {
                "gridRows": rows,
                "gridCols": cols,
                "totalPixels": total_pixels,
                "validPixelPct": valid_pixel_pct,
                "nodataCount": nodata_count,
                "spatialResolutionM": cell_size,
            },
            "geoJsonSummary": geojson_feature,
            "assumptionsAndLimitations": assumptions_list,
            "governanceNotice": (
                "CONSEQUENTIAL DECISION SAFEGUARD: Geospatial and terrain calculations provide physical environmental "
                "characteristics under stated data resolutions. They do not constitute operational targeting, tactical "
                "routing, or automated weapon employment recommendations. Consequential strategic site selections and "
                "operational logistics must be reviewed and authorized by designated human decision-makers."
            ),
        }

        title_prefix = "[DEMO / SIMULATION] " if is_simulated else ""
        # 7. Formulate Evidence Finding for Downstream Decision Audits
        finding = AgentEvidenceFinding(
            title=f"{title_prefix}Geospatial Terrain Characterization: {round(relief, 1)}m Relief, Mean Slope {round(mean_slope, 1)}°",
            source=(
                "DEMO / SIMULATION — Canonical 8x8 Synthetic Reference DEM (OSGeo/GDAL Engine)"
                if is_simulated
                else "OSGeo/GDAL DEM Processing Engine"
            ),
            source_type="spatial_raster",
            credibility="high",
            confidence_score=0.95,
            key_findings=[
                f"Elevation profile: {round(elev_min, 1)}m to {round(elev_max, 1)}m (Relief: {round(relief, 1)}m, Mean: {round(elev_mean, 1)}m).",
                f"Slope analysis: Mean slope is {round(mean_slope, 1)}° with {slope_exceedance_pct}% exceeding the {slope_threshold}° threshold.",
                f"Land-cover composition: Dominant class is '{dominant_name}' (Shannon Diversity: {round(shannon_index, 2)}).",
                f"Data quality verified: {valid_pixel_pct}% valid pixels across {rows}x{cols} grid at {cell_size}m resolution.",
            ],
            raw_excerpt=(
                f"Terrain analysis across {rows}x{cols} grid at {cell_size}m resolution determined relief of {round(relief, 1)}m, "
                f"mean slope of {round(mean_slope, 1)}°, and {slope_exceedance_pct}% exceedance of {slope_threshold}° slope limit."
            ),
        )

        sources_list = (
            [
                "DEMO / SIMULATION — Canonical 8x8 Synthetic Reference DEM Grid",
                "OSGeo/GDAL DEM Processing Engine (gdal-master.zip)",
            ]
            if is_simulated
            else [
                "Digital Elevation Model (DEM)",
                "OSGeo/GDAL DEM Processing Engine (gdal-master.zip)",
                "Categorical Land-Cover Classification",
            ]
        )

        return AgentTaskResponse(
            task_id=request.context.task_id,
            agent_id=self._manifest.id,
            agent_version=self._manifest.implementation_version,
            status="succeeded",
            data=data,
            evidence_findings=[finding],
            provenance=AgentTaskProvenance(
                model_identifier=f"gdal-raster-terrain-engine/{engine_id}",
                processing_time_ms=elapsed_ms,
                sources_queried=sources_list,
            ),
        )
