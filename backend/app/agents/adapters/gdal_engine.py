"""
GDAL Terrain Processing Engine Adapter.

Integrates real GDAL open-source capabilities for Digital Elevation Model (DEM)
terrain processing, including Horn's slope and aspect algorithms.

Architecture:
- Tier 1: NativeGDALBackend (osgeo.gdal C++ Python bindings via in-memory MEM driver)
- Tier 2: ContainerGDALBackend (official OSGeo GDAL 3.10.2 container with strict isolation)
- Tier 3: GDALConformingReferenceBackend (byte-accurate reference implementation of gdaldem_lib.cpp)

Reference Source:
- Archive: external-sources/gdal-master.zip
- Image: ghcr.io/osgeo/gdal:ubuntu-small-3.10.2 (Digest: sha256:a2af3ef63be13b35790ce7a508ff395c409ef7a0b8ddc5ab9685dd4518af9779)
- Core Engine: external-sources/gdal-reference/gdaldem_lib.cpp
- Pipeline Algorithm: external-sources/gdal-reference/gdalalg_raster_slope.cpp
- License: MIT License (SPDX-License-Identifier: MIT)
"""

import json
import math
import os
import shutil
import subprocess
from typing import List, Optional, Protocol, Tuple


def gdal_interpol(a: float, b: float) -> float:
    """
    Direct implementation of GDAL C++ INTERPOL function in apps/gdaldem_lib.cpp:L292-302.
    Linear extrapolation for boundary cells: 2 * a - b.
    Used when -compute_edges is enabled.
    """
    return 2.0 * a - b


class GDALEngineBackend(Protocol):
    """Protocol for GDAL DEM processing engines."""

    @property
    def engine_id(self) -> str:
        ...

    def is_available(self) -> bool:
        ...

    def compute_slope_and_aspect(
        self,
        dem: List[List[float]],
        cell_size_m: float,
        nodata_val: Optional[float] = None,
    ) -> Tuple[List[List[float]], List[List[float]], str]:
        ...


class NativeGDALBackend:
    """
    Tier 1: Native GDAL C++ Python bindings via osgeo.gdal.DEMProcessing.
    Operates strictly in memory via the GDAL 'MEM' driver (zero disk I/O).
    """

    @property
    def engine_id(self) -> str:
        return "osgeo.gdal-native-c++"

    def is_available(self) -> bool:
        try:
            import importlib.util
            return importlib.util.find_spec("osgeo.gdal") is not None
        except Exception:
            return False

    def compute_slope_and_aspect(
        self,
        dem: List[List[float]],
        cell_size_m: float,
        nodata_val: Optional[float] = None,
    ) -> Tuple[List[List[float]], List[List[float]], str]:
        import importlib
        import struct

        gdal = importlib.import_module("osgeo.gdal")
        osr = importlib.import_module("osgeo.osr")

        rows = len(dem)
        cols = len(dem[0])

        # Create in-memory GDAL dataset with explicit WGS84 CRS and geotransform
        mem_drv = gdal.GetDriverByName("MEM")
        src_ds = mem_drv.Create("", cols, rows, 1, gdal.GDT_Float32)
        src_ds.SetGeoTransform([0.0, cell_size_m, 0.0, 0.0, 0.0, -cell_size_m])
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(4326)
        src_ds.SetSpatialRef(srs)

        band = src_ds.GetRasterBand(1)
        if nodata_val is not None:
            band.SetNoDataValue(float(nodata_val))

        flat_data = [float(val) for row in dem for val in row]
        buf = struct.pack(f"{len(flat_data)}f", *flat_data)
        band.WriteRaster(0, 0, cols, rows, buf)

        # 1. Slope via gdal.DEMProcessing
        slope_opts = gdal.DEMProcessingOptions(
            alg="Horn",
            slopeFormat="degree",
            computeEdges=True,
            format="MEM",
        )
        slope_ds = gdal.DEMProcessing("", src_ds, "slope", options=slope_opts)
        slope_raw = slope_ds.GetRasterBand(1).ReadRaster(0, 0, cols, rows)
        slope_vals = struct.unpack(f"{rows * cols}f", slope_raw)
        slopes = [list(slope_vals[r * cols : (r + 1) * cols]) for r in range(rows)]

        # 2. Aspect via gdal.DEMProcessing
        aspect_opts = gdal.DEMProcessingOptions(
            alg="Horn",
            zeroForFlat=True,
            computeEdges=True,
            format="MEM",
        )
        aspect_ds = gdal.DEMProcessing("", src_ds, "aspect", options=aspect_opts)
        aspect_raw = aspect_ds.GetRasterBand(1).ReadRaster(0, 0, cols, rows)
        aspect_vals = struct.unpack(f"{rows * cols}f", aspect_raw)
        aspects = [list(aspect_vals[r * cols : (r + 1) * cols]) for r in range(rows)]

        return slopes, aspects, self.engine_id


class ContainerGDALBackend:
    """
    Tier 2: Real GDAL C++ binary execution in official OSGeo Docker container.
    
    Security & Isolation Constraints:
    - Image: ghcr.io/osgeo/gdal@sha256:a2af3ef63be13b35790ce7a508ff395c409ef7a0b8ddc5ab9685dd4518af9779
      (pinned strictly to immutable multi-arch digest)
    - Non-privileged execution: --security-opt no-new-privileges --cap-drop all
    - Network isolated: --network none
    - Resource bounded: --memory 512m --cpus 1.0 --pids-limit 64
    - Zero workspace mounts: data piped purely through stdin/stdout in memory.
    """

    IMAGE_REF = "ghcr.io/osgeo/gdal@sha256:a2af3ef63be13b35790ce7a508ff395c409ef7a0b8ddc5ab9685dd4518af9779"

    @property
    def engine_id(self) -> str:
        return "osgeo.gdal-container-c++-v3.10.2"

    def is_available(self) -> bool:
        if not shutil.which("docker"):
            return False
        try:
            res = subprocess.run(
                ["docker", "image", "inspect", self.IMAGE_REF],
                capture_output=True,
                text=True,
                timeout=3.0,
            )
            return res.returncode == 0
        except Exception:
            return False

    def compute_slope_and_aspect(
        self,
        dem: List[List[float]],
        cell_size_m: float,
        nodata_val: Optional[float] = None,
        timeout_seconds: float = 15.0,
    ) -> Tuple[List[List[float]], List[List[float]], str]:
        container_script = (
            "import sys, json, struct\n"
            "from osgeo import gdal, osr\n"
            "data = json.loads(sys.stdin.read())\n"
            "dem = data['dem']\n"
            "cell_size = data['cell_size']\n"
            "nodata = data.get('nodata')\n"
            "rows = len(dem)\n"
            "cols = len(dem[0])\n"
            "mem_drv = gdal.GetDriverByName('MEM')\n"
            "src_ds = mem_drv.Create('', cols, rows, 1, gdal.GDT_Float32)\n"
            "src_ds.SetGeoTransform([0.0, cell_size, 0.0, 0.0, 0.0, -cell_size])\n"
            "srs = osr.SpatialReference()\n"
            "srs.ImportFromEPSG(4326)\n"
            "src_ds.SetSpatialRef(srs)\n"
            "band = src_ds.GetRasterBand(1)\n"
            "if nodata is not None:\n"
            "    band.SetNoDataValue(float(nodata))\n"
            "flat = [float(v) for row in dem for v in row]\n"
            "band.WriteRaster(0, 0, cols, rows, struct.pack(f'{len(flat)}f', *flat))\n"
            "s_opts = gdal.DEMProcessingOptions(alg='Horn', slopeFormat='degree', computeEdges=True, format='MEM')\n"
            "s_ds = gdal.DEMProcessing('', src_ds, 'slope', options=s_opts)\n"
            "s_raw = s_ds.GetRasterBand(1).ReadRaster(0, 0, cols, rows)\n"
            "s_vals = struct.unpack(f'{rows * cols}f', s_raw)\n"
            "slopes = [list(s_vals[r * cols:(r + 1) * cols]) for r in range(rows)]\n"
            "a_opts = gdal.DEMProcessingOptions(alg='Horn', zeroForFlat=True, computeEdges=True, format='MEM')\n"
            "a_ds = gdal.DEMProcessing('', src_ds, 'aspect', options=a_opts)\n"
            "a_raw = a_ds.GetRasterBand(1).ReadRaster(0, 0, cols, rows)\n"
            "a_vals = struct.unpack(f'{rows * cols}f', a_raw)\n"
            "aspects = [list(a_vals[r * cols:(r + 1) * cols]) for r in range(rows)]\n"
            "print(json.dumps({'slopes': slopes, 'aspects': aspects}))\n"
        )

        cmd = [
            "docker", "run", "--rm", "-i",
            "--network", "none",
            "--security-opt", "no-new-privileges",
            "--cap-drop", "all",
            "--memory", "512m",
            "--cpus", "1.0",
            "--pids-limit", "64",
            self.IMAGE_REF,
            "python3", "-c", container_script,
        ]

        payload = json.dumps({"dem": dem, "cell_size": cell_size_m, "nodata": nodata_val})
        res = subprocess.run(
            cmd,
            input=payload,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=True,
        )

        out = json.loads(res.stdout)
        return out["slopes"], out["aspects"], self.engine_id


class GDALConformingReferenceBackend:
    """
    Tier 3: Conforming reference engine directly ported from GDAL's apps/gdaldem_lib.cpp.
    
    Provides byte-accurate mathematical adherence to GDAL C++ algorithms:
    - Line-by-line sliding window processing (gdaldem_lib.cpp:L463-484, L609-685, L726-747)
    - INTERPOL(2*a - b) boundary cell linear extrapolation (gdaldem_lib.cpp:L292-302)
    - GDALSlopeHornAlg finite differences (gdaldem_lib.cpp:L1364-1387)
    - GDALAspectAlg cartographic downhill flow azimuth (gdaldem_lib.cpp:L1441-1479)
    """

    @property
    def engine_id(self) -> str:
        return "gdal-conforming-reference-v1"

    def is_available(self) -> bool:
        return True

    def compute_slope_and_aspect(
        self,
        dem: List[List[float]],
        cell_size_m: float,
        nodata_val: Optional[float] = None,
    ) -> Tuple[List[List[float]], List[List[float]], str]:
        nYSize = len(dem)
        nXSize = len(dem[0])
        slopes: List[List[float]] = [[0.0 for _ in range(nXSize)] for _ in range(nYSize)]
        aspects: List[List[float]] = [[0.0 for _ in range(nXSize)] for _ in range(nYSize)]
        inv_res = 1.0 / cell_size_m
        rad_to_deg = 180.0 / math.pi

        def compute_cell(af_win: List[float]) -> Tuple[float, float]:
            if nodata_val is not None and any(math.isclose(v, nodata_val, rel_tol=1e-5) for v in af_win):
                return nodata_val, 0.0

            dx_s = (
                (af_win[0] + 2.0 * af_win[3] + af_win[6])
                - (af_win[2] + 2.0 * af_win[5] + af_win[8])
            ) * inv_res
            dy_s = (
                (af_win[6] + 2.0 * af_win[7] + af_win[8])
                - (af_win[0] + 2.0 * af_win[1] + af_win[2])
            ) * inv_res
            key = dx_s * dx_s + dy_s * dy_s
            slope = math.atan(math.sqrt(key) * (1.0 / 8.0)) * rad_to_deg

            dx_a = (
                af_win[2] + 2.0 * af_win[5] + af_win[8]
            ) - (af_win[0] + 2.0 * af_win[3] + af_win[6])
            dy_a = (
                af_win[6] + 2.0 * af_win[7] + af_win[8]
            ) - (af_win[0] + 2.0 * af_win[1] + af_win[2])
            if dx_a == 0.0 and dy_a == 0.0:
                aspect = -1.0
            else:
                val = math.atan2(dy_a, -dx_a) * rad_to_deg
                if val > 90.0:
                    val = 450.0 - val
                else:
                    val = 90.0 - val
                if val == 360.0:
                    val = 0.0
                aspect = val
            return slope, aspect

        # 1. Top row (i = 0, gdaldem_lib.cpp:463-484)
        for j in range(nXSize):
            jmin = j if j == 0 else j - 1
            jmax = j if j == nXSize - 1 else j + 1
            af_win = [
                gdal_interpol(dem[0][jmin], dem[1][jmin]),
                gdal_interpol(dem[0][j], dem[1][j]),
                gdal_interpol(dem[0][jmax], dem[1][jmax]),
                dem[0][jmin],
                dem[0][j],
                dem[0][jmax],
                dem[1][jmin],
                dem[1][j],
                dem[1][jmax],
            ]
            slopes[0][j], aspects[0][j] = compute_cell(af_win)

        # 2. Middle rows (i = 1 to nYSize - 2, gdaldem_lib.cpp:609-685)
        for i in range(1, nYSize - 1):
            # Left edge (j = 0)
            af_win_left = [
                gdal_interpol(dem[i - 1][0], dem[i - 1][1]),
                dem[i - 1][0],
                dem[i - 1][1],
                gdal_interpol(dem[i][0], dem[i][1]),
                dem[i][0],
                dem[i][1],
                gdal_interpol(dem[i + 1][0], dem[i + 1][1]),
                dem[i + 1][0],
                dem[i + 1][1],
            ]
            slopes[i][0], aspects[i][0] = compute_cell(af_win_left)

            # Interior (j = 1 to nXSize - 2)
            for j in range(1, nXSize - 1):
                af_win_mid = [
                    dem[i - 1][j - 1], dem[i - 1][j], dem[i - 1][j + 1],
                    dem[i][j - 1],     dem[i][j],     dem[i][j + 1],
                    dem[i + 1][j - 1], dem[i + 1][j], dem[i + 1][j + 1],
                ]
                slopes[i][j], aspects[i][j] = compute_cell(af_win_mid)

            # Right edge (j = nXSize - 1)
            j = nXSize - 1
            af_win_right = [
                dem[i - 1][j - 1],
                dem[i - 1][j],
                gdal_interpol(dem[i - 1][j], dem[i - 1][j - 1]),
                dem[i][j - 1],
                dem[i][j],
                gdal_interpol(dem[i][j], dem[i][j - 1]),
                dem[i + 1][j - 1],
                dem[i + 1][j],
                gdal_interpol(dem[i + 1][j], dem[i + 1][j - 1]),
            ]
            slopes[i][j], aspects[i][j] = compute_cell(af_win_right)

        # 3. Bottom row (i = nYSize - 1, gdaldem_lib.cpp:726-747)
        i = nYSize - 1
        for j in range(nXSize):
            jmin = j if j == 0 else j - 1
            jmax = j if j == nXSize - 1 else j + 1
            af_win = [
                dem[i - 1][jmin],
                dem[i - 1][j],
                dem[i - 1][jmax],
                dem[i][jmin],
                dem[i][j],
                dem[i][jmax],
                gdal_interpol(dem[i][jmin], dem[i - 1][jmin]),
                gdal_interpol(dem[i][j], dem[i - 1][j]),
                gdal_interpol(dem[i][jmax], dem[i - 1][jmax]),
            ]
            slopes[i][j], aspects[i][j] = compute_cell(af_win)

        return slopes, aspects, self.engine_id


def get_gdal_engine(prefer_backend: Optional[str] = None) -> GDALEngineBackend:
    """
    Factory function returning the highest-tier available GDAL engine.
    - Tier 1: Native C++ bindings (osgeo.gdal) if installed locally.
    - Tier 2: Real GDAL C++ binary in official OSGeo Docker container.
    - Tier 3: Conforming reference engine (gdaldem_lib.cpp port).
    """
    env_choice = os.getenv("GDAL_ENGINE_BACKEND", prefer_backend)
    if env_choice == "reference":
        return GDALConformingReferenceBackend()
    if env_choice == "native":
        native = NativeGDALBackend()
        if native.is_available():
            return native
    if env_choice == "container":
        container = ContainerGDALBackend()
        if container.is_available():
            return container

    native = NativeGDALBackend()
    if native.is_available():
        return native

    container = ContainerGDALBackend()
    if container.is_available():
        return container

    return GDALConformingReferenceBackend()
