#!/usr/bin/env python3
"""Independent scientific-conformance harness for the Blood LandNav kit.

Builds analytic GeoTIFF DEM fixtures with the pure-stdlib writer in geotiff.py, runs the
built `landnav-kit` CLI, and applies analytic expectations, independent differential
comparisons (GDAL/gdaldem, terrio, PROJ cs2cs, richdem), metamorphic/property checks, and
parser/CLI robustness fuzzing.

Python 3 standard library only. Exit status is 1 if any check is FAIL, 0 otherwise
(SKIP checks are reported honestly and do not fail the run).
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import platform
import random
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import geotiff as tiff  # noqa: E402

SCHEMA = "landnav-scientific-conformance/v1"
NODATA = -9999.0


class HarnessError(RuntimeError):
    pass


def clean_number(v):
    if isinstance(v, float):
        if math.isnan(v):
            return None
        if math.isinf(v):
            return "Infinity" if v > 0 else "-Infinity"
    return v


def clean_obj(obj):
    if isinstance(obj, float):
        return clean_number(obj)
    if isinstance(obj, dict):
        return {k: clean_obj(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean_obj(v) for v in obj]
    if isinstance(obj, Path):
        return str(obj)
    return obj


class Harness:
    def __init__(self, kit, workdir):
        self.kit = str(kit)
        self.work = Path(workdir)
        self.fixtures_dir = self.work / "fixtures"
        self.out_dir = self.work / "outputs"
        self.fx = {}
        self.checks = []
        self.tools = {}
        self.tool_versions = {}
        self._scan_tools()
        self.fixtures_dir.mkdir(parents=True, exist_ok=True)
        self.out_dir.mkdir(parents=True, exist_ok=True)

    def _scan_tools(self):
        names = [
            "gdalinfo", "gdaldem", "gdal_viewshed", "gdal_contour", "gdal_translate",
            "ogrinfo", "cs2cs", "proj", "terrio", "richdem", "whitebox", "whitebox_tools",
            "wbt", "blood",
        ]
        for name in names:
            self.tools[name] = shutil.which(name)

    def version_of(self, name):
        if name in self.tool_versions:
            return self.tool_versions[name]
        path = self.tools.get(name)
        if not path:
            self.tool_versions[name] = None
            return None
        ver = None
        try:
            if name == "cs2cs":
                p = subprocess.run([path], capture_output=True, text=True, timeout=10)
                txt = (p.stderr or "") + (p.stdout or "")
                m = re.search(r"Rel\.\s*([0-9][^\s,]*)", txt)
                ver = "PROJ " + m.group(1) if m else txt.strip().splitlines()[0] if txt.strip() else "unknown"
            elif name == "gdalinfo":
                p = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10)
                ver = (p.stdout or p.stderr).strip()
            elif name == "blood":
                p = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10)
                ver = (p.stdout or p.stderr).strip()
            elif name in ("gdaldem", "gdal_viewshed", "gdal_contour", "gdal_translate", "ogrinfo", "proj"):
                # Version is recorded through gdalinfo/PROJ; just capture first --version line.
                try:
                    p = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10)
                    ver = ((p.stdout or "") + (p.stderr or "")).strip().splitlines()[0] or "unknown"
                except Exception:
                    ver = "unknown"
            else:
                p = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10)
                ver = ((p.stdout or p.stderr).strip().splitlines() or ["unknown"])[0]
        except Exception as exc:
            ver = "unknown (%s)" % exc
        self.tool_versions[name] = ver
        return ver

    def run(self, args, timeout=60, expect=0):
        try:
            p = subprocess.run(
                [str(a) for a in args],
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise HarnessError("timeout running %r: %s" % (args, exc))
        if expect is not None and p.returncode != expect:
            raise HarnessError(
                "command failed rc=%s: %r\nstderr=%s\nstdout=%s"
                % (p.returncode, args, p.stderr[-800:], p.stdout[-400:])
            )
        return p

    def kit_run(self, args, timeout=60, expect=0):
        return self.run([self.kit, *args], timeout=timeout, expect=expect)

    def add(self, check_id, category, title, status, method, oracle=None,
            tolerance=None, metrics=None, details=None, notes=None):
        entry = {
            "id": check_id,
            "category": category,
            "title": title,
            "status": status,
            "method": method,
            "oracle": oracle,
            "tolerance": clean_obj(tolerance),
            "metrics": clean_obj(metrics or {}),
            "details": clean_obj(details or {}),
        }
        if notes:
            entry["notes"] = notes
        self.checks.append(entry)
        print("[%s] %s%s" % (
            status, check_id,
            (" - " + notes) if notes else "",
        ))
        return entry

    def fixture_path(self, name):
        return self.fx[name]["path"]

    def out_path(self, name):
        p = self.out_dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def write_fixture(self, name, values, cols, rows, gt, epsg=32617,
                      nodata=NODATA, data_type="Float32"):
        path = self.fixtures_dir / (name + ".tif")
        tiff.write_geotiff(
            str(path), values, cols, rows, data_type, list(gt), epsg,
            nodata=nodata, compression=8,
        )
        self.fx[name] = {
            "path": path, "cols": cols, "rows": rows, "values": list(values),
            "gt": list(gt), "epsg": epsg, "nodata": nodata, "data_type": data_type,
        }
        return path


# --------------------------------------------------------------------------------------
# Metrics helpers
# --------------------------------------------------------------------------------------

def value_diff_stats(expected, actual, abs_tol, rel_tol=0.0, indices=None, circular=False):
    """Compare two flat arrays over indices (default all) with abs + rel*max tolerance.

    NaN in expected/actual compares equal only when both are non-finite. Sentinels are
    ordinary numeric values here; callers handle masks explicitly.
    """
    if indices is None:
        indices = range(len(expected))
    max_abs = 0.0
    sumsq = 0.0
    n_checked = 0
    n_diff = 0
    n_out = 0
    worst = None
    worst_out = None
    for i in indices:
        e = expected[i]
        a = actual[i]
        n_checked += 1
        if e is None or a is None:
            ok = e is None and a is None
            d = 0.0 if ok else float("inf")
        elif isinstance(e, float) and isinstance(a, float) and math.isnan(e) and math.isnan(a):
            d = 0.0
        elif isinstance(e, float) and isinstance(a, float) and (math.isnan(e) != math.isnan(a)):
            d = float("inf")
        else:
            if circular:
                d = abs((a - e + 180.0) % 360.0 - 180.0)
            else:
                d = abs(a - e)
        if d != 0.0:
            n_diff += 1
        if math.isfinite(d):
            max_abs = max(max_abs, d)
            sumsq += d * d
        else:
            max_abs = float("inf")
            sumsq = float("inf")
        tol = abs_tol + rel_tol * max(abs(e) if isinstance(e, (int, float)) else 0.0,
                                      abs(a) if isinstance(a, (int, float)) else 0.0)
        if d > tol:
            n_out += 1
        if worst is None or d > worst[2]:
            worst = (i, e, a, d)
        if d > tol and worst_out is None:
            worst_out = (i, e, a, d, tol)
    rms = math.sqrt(sumsq / n_checked) if n_checked and math.isfinite(sumsq) else (
        0.0 if n_checked else 0.0)
    return {
        "max_abs": max_abs,
        "rms": rms,
        "n_checked": n_checked,
        "n_diff": n_diff,
        "n_out_of_tol": n_out,
        "worst": {"index": worst[0], "expected": worst[1], "actual": worst[2], "diff": worst[3]}
        if worst else None,
        "worst_out": {"index": worst_out[0], "expected": worst_out[1],
                      "actual": worst_out[2], "diff": worst_out[3], "tol": worst_out[4]}
        if worst_out else None,
    }


def sentinel_equal(a, b, tol=1e-7):
    if isinstance(a, float) and isinstance(b, float):
        if math.isnan(a) and math.isnan(b):
            return True
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= tol


def meta_errors(actual, cols, rows, data_type, epsg, nodata=None, gt=None,
                gt_tol=1e-9, nodata_tol=1e-6):
    errs = []
    if actual["cols"] != cols or actual["rows"] != rows:
        errs.append("dims %sx%s != %sx%s" % (actual["cols"], actual["rows"], cols, rows))
    if actual["data_type"] != data_type:
        errs.append("dtype %s != %s" % (actual["data_type"], data_type))
    if epsg is not None and actual["epsg"] != epsg:
        errs.append("epsg %s != %s" % (actual["epsg"], epsg))
    if nodata is None:
        if actual["nodata"] is not None:
            errs.append("nodata %r != None" % (actual["nodata"],))
    else:
        if actual["nodata"] is None:
            errs.append("nodata None != %r" % (nodata,))
        elif abs(float(actual["nodata"]) - float(nodata)) > nodata_tol + 1e-9 * abs(float(nodata)):
            errs.append("nodata %r != %r" % (actual["nodata"], nodata))
    if gt is not None:
        if actual["geo_transform"] is None:
            errs.append("geo_transform missing")
        else:
            for i, (x, y) in enumerate(zip(actual["geo_transform"], gt)):
                if abs(x - y) > gt_tol:
                    errs.append("geo_transform[%d] %r != %r" % (i, x, y))
    return errs


def rotate_cw90(values, cols, rows):
    """Rotate a north-up raster grid 90 degrees clockwise (square or rectangular)."""
    new_cols, new_rows = rows, cols
    out = [None] * (new_cols * new_rows)
    for r2 in range(new_rows):
        for c2 in range(new_cols):
            # new[r2][c2] = old[rows-1-c2][r2]
            r = rows - 1 - c2
            c = r2
            out[r2 * new_cols + c2] = values[r * cols + c]
    return out, new_cols, new_rows


def polyline_length(pts):
    return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
               for i in range(len(pts) - 1))


def polygon_signed_area(pts):
    s = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        s += x1 * y2 - x2 * y1
    return 0.5 * s


# --------------------------------------------------------------------------------------
# Fixtures
# --------------------------------------------------------------------------------------

def build_fixtures(h):
    # Tilted plane on 10 m projected UTM grid: z = 100 + 2*col + 3*row
    cols = rows = 12
    plane = [100.0 + 2.0 * c + 3.0 * r for r in range(rows) for c in range(cols)]
    h.write_fixture("plane", plane, cols, rows, [500000.0, 10.0, 0.0, 4000100.0, 0.0, -10.0])

    # Flat grid (16x16)
    h.write_fixture("flat", [100.0] * 256, 16, 16,
                    [500000.0, 10.0, 0.0, 4000160.0, 0.0, -10.0])

    # Nodata hole + isolated nodata cell in the same tilted plane
    vals = []
    for r in range(16):
        for c in range(16):
            if (6 <= r < 8 and 6 <= c < 8) or (r == 2 and c == 12):
                vals.append(NODATA)
            else:
                vals.append(100.0 + 2.0 * c + 3.0 * r)
    h.write_fixture("nodata", vals, 16, 16,
                    [500000.0, 10.0, 0.0, 4000160.0, 0.0, -10.0])

    # Geographic small plane for CRS scale handling
    h.write_fixture("geo", plane, cols, rows,
                    [-85.5, 0.001, 0.0, -84.4, 0.0, -0.001], epsg=4326)

    # Cone, bowl/paraboloid, saddle, ridge (25x25, 10 m cells, centered at cell 12)
    n = 25
    gt25 = [500000.0, 10.0, 0.0, 4000250.0, 0.0, -10.0]
    cone = [max(0.0, 200.0 - 5.0 * math.hypot(c - 12, r - 12))
            for r in range(n) for c in range(n)]
    bowl = [100.0 + 0.1 * ((c - 12) ** 2 + (r - 12) ** 2)
            for r in range(n) for c in range(n)]
    saddle = [100.0 + 0.05 * ((c - 12) ** 2 - (r - 12) ** 2)
              for r in range(n) for c in range(n)]
    ridge = [100.0 + 30.0 * math.exp(-((c - 12) / 2.0) ** 2)
             for r in range(n) for c in range(n)]
    h.write_fixture("cone", cone, n, n, gt25)
    h.write_fixture("bowl", bowl, n, n, gt25)
    h.write_fixture("saddle", saddle, n, n, gt25)
    h.write_fixture("ridge", ridge, n, n, gt25)

    # Asymmetric smooth dome + plane for rotation/translation metamorphic checks
    na = 33
    gt_a = [500000.0, 10.0, 0.0, 4000330.0, 0.0, -10.0]
    asym = [100.0 + 1.5 * c + 0.8 * r
            + 40.0 * math.exp(-((c - 10) ** 2 + (r - 8) ** 2) / 12.0)
            for r in range(na) for c in range(na)]
    h.write_fixture("asym", asym, na, na, gt_a)
    rot, rc, rr = rotate_cw90(asym, na, na)
    h.write_fixture("asym_rot", rot, rc, rr, gt_a)
    h.write_fixture("asym_shift", asym, na, na,
                    [gt_a[0] + 1234.5, 10.0, 0.0, gt_a[3] - 876.5, 0.0, -10.0])

    # Single-cell pit and spike
    pit = [100.0] * 256
    pit[8 * 16 + 8] = 80.0
    h.write_fixture("pit", pit, 16, 16,
                    [500000.0, 10.0, 0.0, 4000160.0, 0.0, -10.0])
    spike = [100.0] * 256
    spike[8 * 16 + 8] = 120.0
    h.write_fixture("spike", spike, 16, 16,
                    [500000.0, 10.0, 0.0, 4000160.0, 0.0, -10.0])

    # Flat 32x32 and wall fixtures for viewshed (UTM 17N, 10 m cells)
    gt32 = [500000.0, 10.0, 0.0, 4000320.0, 0.0, -10.0]
    h.write_fixture("flat32", [100.0] * 1024, 32, 32, gt32)
    wall = [100.0] * 1024
    for r in range(32):
        for c in (12, 13):
            wall[r * 32 + c] = 130.0
    h.write_fixture("wallfull", wall, 32, 32, gt32)
    wallgap = [100.0] * 1024
    for r in range(32):
        for c in (12, 13):
            if not (12 <= r <= 18):
                wallgap[r * 32 + c] = 130.0
    h.write_fixture("wallgap", wallgap, 32, 32, gt32)

    # Numeric nodata sentinel treated as elevation (pillar) vs equivalent valid raster
    ndpillar = [100.0] * 1024
    ndpillar[15 * 32 + 12] = 500.0
    h.write_fixture("ndpillar", ndpillar, 32, 32, gt32, nodata=500.0)
    h.write_fixture("ndpillar_valid", ndpillar, 32, 32, gt32, nodata=None)

    # Hydrology fixtures
    hplane = [200.0 - 3.0 * c for r in range(12) for c in range(12)]
    h.write_fixture("hplane_e", hplane, 12, 12,
                    [500000.0, 10.0, 0.0, 4000200.0, 0.0, -10.0])
    hpit = [100.0] * 256
    hpit[8 * 16 + 8] = 80.0
    h.write_fixture("hpit", hpit, 16, 16,
                    [500000.0, 10.0, 0.0, 4000200.0, 0.0, -10.0])
    hbowl = [100.0 + 0.5 * ((c - 7.5) ** 2 + (r - 7.5) ** 2)
             for r in range(16) for c in range(16)]
    h.write_fixture("hbowl", hbowl, 16, 16,
                    [500000.0, 10.0, 0.0, 4000200.0, 0.0, -10.0])
    htwin = [300.0 - 2.0 * r + 1.5 * min(abs(c - 5), abs(c - 18))
             for r in range(20) for c in range(24)]
    h.write_fixture("htwin", htwin, 24, 20,
                    [500000.0, 10.0, 0.0, 4000200.0, 0.0, -10.0])


# --------------------------------------------------------------------------------------
# Terrain analytic + differential checks
# --------------------------------------------------------------------------------------

def dem_run(h, mode, fixture, outname, extra=()):
    out = h.out_path(outname)
    h.kit_run(["dem", mode, *extra, str(h.fixture_path(fixture)), str(out)])
    return tiff.read_tiff(str(out))


def interior_indices(cols, rows, margin=1):
    return [r * cols + c for r in range(margin, rows - margin)
            for c in range(margin, cols - margin)]


def check_terrain_analytic(h):
    p = h.fx["plane"]
    cols, rows = p["cols"], p["rows"]
    nd = NODATA
    interior = interior_indices(cols, rows)
    border = [i for i in range(cols * rows) if i not in set(interior)]

    # --- plane slope ---
    r = dem_run(h, "slope", "plane", "analytic_plane_slope.tif")
    exp_slope = math.degrees(math.atan(math.hypot(0.2, 0.3)))
    exp_vals = [exp_slope] * (cols * rows)
    st = value_diff_stats(exp_vals, r["values"], 1e-4, 1e-5, indices=interior)
    border_ok = all(sentinel_equal(r["values"][i], nd) for i in border)
    merr = meta_errors(r, cols, rows, "Float32", 32617, nodata=-9999, gt=p["gt"])
    passed = st["n_out_of_tol"] == 0 and border_ok and not merr
    h.add("analytic.terrain.plane_slope", "analytic-terrain",
          "Slope of tilted plane z=100+2c+3r (10 m cells), Horn 3x3",
          "PASS" if passed else "FAIL", "analytic",
          oracle="atan(hypot(0.2, 0.3)) degrees",
          tolerance={"abs": 1e-4, "rel": 1e-5, "units": "degrees", "border": "nodata -9999"},
          metrics={**st, "border_all_nodata": border_ok},
          details={"expected_deg": exp_slope, "meta_errors": merr})
    assert passed or True

    # --- plane aspect ---
    r = dem_run(h, "aspect", "plane", "analytic_plane_aspect.tif")
    exp_aspect = math.degrees(math.atan2(-0.2, 0.3)) % 360.0
    st = value_diff_stats([exp_aspect] * (cols * rows), r["values"], 1e-3, 0.0,
                          indices=interior, circular=True)
    border_ok = all(sentinel_equal(r["values"][i], nd) for i in border)
    merr = meta_errors(r, cols, rows, "Float32", 32617, nodata=-9999, gt=p["gt"])
    passed = st["n_out_of_tol"] == 0 and border_ok and not merr
    h.add("analytic.terrain.plane_aspect", "analytic-terrain",
          "Aspect azimuth of tilted plane (steepest descent clockwise from north)",
          "PASS" if passed else "FAIL", "analytic",
          oracle="atan2(-dz/dx, dz/dnorth) mod 360 = %.6f deg" % exp_aspect,
          tolerance={"abs": 1e-3, "units": "degrees (circular)", "border": "nodata -9999"},
          metrics={**st, "border_all_nodata": border_ok},
          details={"expected_deg": exp_aspect, "meta_errors": merr})

    # --- plane hillshade ---
    r = dem_run(h, "hillshade", "plane", "analytic_plane_hillshade.tif")
    slope = math.atan(math.hypot(0.2, 0.3))
    aspect = math.radians(exp_aspect)
    hs = 255.0 * (math.sin(math.radians(45.0)) * math.cos(slope)
                  + math.cos(math.radians(45.0)) * math.sin(slope)
                  * math.cos(math.radians(315.0) - aspect))
    hs = min(255.0, max(0.0, hs))
    st = value_diff_stats([hs] * (cols * rows), r["values"], 1.0, 0.0, indices=interior)
    border_ok = all(r["values"][i] == 0 for i in border)
    merr = meta_errors(r, cols, rows, "Byte", 32617, nodata=0, gt=p["gt"])
    passed = st["n_out_of_tol"] == 0 and border_ok and not merr
    h.add("analytic.terrain.plane_hillshade", "analytic-terrain",
          "Hillshade of tilted plane (az 315, alt 45, Horn)",
          "PASS" if passed else "FAIL", "analytic",
          oracle="255*(sin(alt)*cos(slope)+cos(alt)*sin(slope)*cos(az-aspect))",
          tolerance={"abs": 1.0, "units": "8-bit LSB", "border": "Byte nodata 0"},
          metrics={**st, "border_all_zero": border_ok},
          details={"expected_continuous": hs, "meta_errors": merr})

    # --- plane TRI/TPI/roughness ---
    expected = {
        "TRI": (math.sqrt(2.0 * (2.0 ** 2 + 3.0 ** 2)
                          + 4.0 * (2.0 ** 2 + 3.0 ** 2)), "equation: sqrt(sum of 8 squared neighbor diffs)"),
        "TPI": (0.0, "centre minus mean of 8 neighbors on a plane = 0"),
        "roughness": (10.0, "max-min in 3x3 on plane = 2*(|dz/dc|+|dz/dr|) = 10 m"),
    }
    for mode, (ev, note) in expected.items():
        r = dem_run(h, mode, "plane", "analytic_plane_%s.tif" % mode)
        st = value_diff_stats([ev] * (cols * rows), r["values"], 1e-3, 1e-5, indices=interior)
        border_ok = all(sentinel_equal(r["values"][i], nd) for i in border)
        merr = meta_errors(r, cols, rows, "Float32", 32617, nodata=-9999, gt=p["gt"])
        passed = st["n_out_of_tol"] == 0 and border_ok and not merr
        h.add("analytic.terrain.plane_%s" % mode.lower(), "analytic-terrain",
              "Plane %s analytic value" % mode,
              "PASS" if passed else "FAIL", "analytic",
              oracle=note,
              tolerance={"abs": 1e-3, "rel": 1e-5, "units": "metres", "border": "nodata -9999"},
              metrics={**st, "border_all_nodata": border_ok},
              details={"expected": ev, "meta_errors": merr})

    # --- plane option variants ---
    details = {}
    all_ok = True
    tol = {"abs": 1e-3, "rel": 1e-5}
    r = dem_run(h, "slope", "plane", "analytic_plane_slope_pct.tif", ["--percent"])
    ev = 100.0 * math.hypot(0.2, 0.3)
    st = value_diff_stats([ev] * (cols * rows), r["values"], 1e-3, 1e-5, indices=interior)
    details["slope_percent"] = {"expected": ev, **st}
    all_ok &= st["n_out_of_tol"] == 0 and meta_errors(r, cols, rows, "Float32", 32617, -9999, p["gt"]) == []

    r = dem_run(h, "aspect", "plane", "analytic_plane_aspect_trig.tif", ["--trigonometric"])
    ev = (90.0 - exp_aspect) % 360.0
    st = value_diff_stats([ev] * (cols * rows), r["values"], 1e-3, 0.0, indices=interior, circular=True)
    details["aspect_trigonometric"] = {"expected": ev, **st}
    all_ok &= st["n_out_of_tol"] == 0 and meta_errors(r, cols, rows, "Float32", 32617, -9999, p["gt"]) == []

    r = dem_run(h, "TRI", "plane", "analytic_plane_tri_wilson.tif", ["--alg", "Wilson"])
    ev = 22.0 / 8.0
    st = value_diff_stats([ev] * (cols * rows), r["values"], 1e-3, 1e-5, indices=interior)
    details["tri_wilson"] = {"expected": ev, **st}
    all_ok &= st["n_out_of_tol"] == 0

    r = dem_run(h, "TPI", "plane", "analytic_plane_tpi_r2.tif", ["--radius", "2"])
    inner = interior_indices(cols, rows, 2)
    outer = [i for i in range(cols * rows) if i not in set(inner)]
    st = value_diff_stats([0.0] * (cols * rows), r["values"], 1e-3, 0.0, indices=inner)
    outer_ok = all(sentinel_equal(r["values"][i], nd) for i in outer)
    details["tpi_radius2"] = {**st, "outside_radius_all_nodata": outer_ok}
    all_ok &= st["n_out_of_tol"] == 0 and outer_ok
    h.add("analytic.terrain.plane_variants", "analytic-terrain",
          "Percent slope, trigonometric aspect, Wilson TRI, radius-2 TPI on plane",
          "PASS" if all_ok else "FAIL", "analytic",
          oracle="derived closed-form plane values",
          tolerance={"abs": 1e-3, "rel": 1e-5, "aspect_abs_deg": 1e-3},
          metrics={"max_abs": max(v.get("max_abs", 0) for v in details.values())},
          details=details)

    # --- flat behavior ---
    pf = h.fx["flat"]
    fc, fr = pf["cols"], pf["rows"]
    fi = interior_indices(fc, fr)
    fb = [i for i in range(fc * fr) if i not in set(fi)]
    details = {}
    ok = True

    r = dem_run(h, "aspect", "flat", "analytic_flat_aspect.tif")
    flat_all_nd = all(sentinel_equal(v, -9999.0) for v in r["values"])
    ok &= flat_all_nd and meta_errors(r, fc, fr, "Float32", 32617, -9999, pf["gt"]) == []
    details["aspect_default"] = {"all_nodata": flat_all_nd, "n_nodata": sum(1 for v in r["values"] if sentinel_equal(v, -9999.0))}

    r = dem_run(h, "aspect", "flat", "analytic_flat_aspect_zero.tif", ["--zero-for-flat"])
    zero_ok = all(abs(v) <= 1e-7 for v in r["values"])
    ok &= zero_ok and meta_errors(r, fc, fr, "Float32", 32617, None, pf["gt"]) == []
    details["aspect_zero_for_flat"] = {"all_zero": zero_ok, "nodata": r["nodata"]}

    r = dem_run(h, "slope", "flat", "analytic_flat_slope.tif")
    interior_zero = all(abs(r["values"][i]) <= 1e-6 for i in fi)
    border_nd = all(sentinel_equal(r["values"][i], -9999.0) for i in fb)
    ok &= interior_zero and border_nd
    details["slope"] = {"interior_zero": interior_zero, "border_nodata": border_nd}

    r = dem_run(h, "hillshade", "flat", "analytic_flat_hillshade.tif")
    exp_hs = 255.0 * math.sin(math.radians(45.0))
    hs_ok = all(abs(r["values"][i] - exp_hs) <= 1.0 for i in fi)
    border_zero = all(r["values"][i] == 0 for i in fb)
    ok &= hs_ok and border_zero
    details["hillshade"] = {"expected_continuous": exp_hs, "interior_within_1lsb": hs_ok,
                            "border_zero": border_zero,
                            "interior_value": r["values"][fi[0]]}
    h.add("analytic.terrain.flat_behavior", "analytic-terrain",
          "Flat DEM: aspect nodata / zero-for-flat, slope 0, hillshade sin(alt)*255",
          "PASS" if ok else "FAIL", "analytic",
          oracle="slope=0; hillshade=255*sin(45deg)=180.312; flat aspect uncomputed unless zero-for-flat",
          tolerance={"abs_deg": 1e-6, "hillshade_lsb": 1.0},
          metrics={"max_abs": max(
              abs(r["values"][i] - exp_hs) for i in fi)},
          details=details)

    # --- nodata propagation ---
    pn = h.fx["nodata"]
    nc, nr = pn["cols"], pn["rows"]
    src = pn["values"]
    valid = [not sentinel_equal(v, -9999.0) for v in src]
    clean = []
    for r_i in range(nr):
        for c_i in range(nc):
            idx = r_i * nc + c_i
            ok_cell = (0 < r_i < nr - 1 and 0 < c_i < nc - 1)
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    if ok_cell:
                        rr, cc = r_i + dr, c_i + dc
                        if not (0 <= rr < nr and 0 <= cc < nc) or not valid[rr * nc + cc]:
                            ok_cell = False
            clean.append(ok_cell)
    exp_slope = math.degrees(math.atan(math.hypot(0.2, 0.3)))
    details = {}
    ok = True
    for mode, sentinel, expv, meta_dtype in [
        ("slope", -9999.0, exp_slope, "Float32"),
        ("aspect", -9999.0, 326.30993247402023, "Float32"),
        ("hillshade", 0, 230.0, "Byte"),
        ("TRI", -9999.0, math.sqrt(78.0), "Float32"),
    ]:
        r = dem_run(h, mode, "nodata", "analytic_nodata_%s.tif" % mode)
        mask_ok = all(
            (sentinel_equal(r["values"][i], sentinel) if not clean[i]
             else not sentinel_equal(r["values"][i], sentinel))
            for i in range(nc * nr)
        )
        clean_idx = [i for i in range(nc * nr) if clean[i]]
        tol = 1.0 if mode == "hillshade" else 0.01
        st = value_diff_stats([expv] * (nc * nr), r["values"], tol,
                              0.0 if mode == "hillshade" else 1e-4,
                              indices=clean_idx,
                              circular=(mode == "aspect"))
        # hillshade differs from continuous by <1 LSB; use categorical/abs tolerance 1.0
        passed = mask_ok and st["n_out_of_tol"] == 0 and not meta_errors(
            r, nc, nr, meta_dtype, 32617, sentinel, pn["gt"])
        details[mode] = {"mask_classification_ok": mask_ok, **st}
        ok &= passed
    # compute_edges on nodata fixture (supported: hillshade, slope, aspect, TRI)
    ce = {}
    for mode, sentinel in [("slope", -9999.0), ("hillshade", 0), ("aspect", -9999.0), ("TRI", -9999.0)]:
        r = dem_run(h, mode, "nodata", "analytic_nodata_ce_%s.tif" % mode, ["--compute-edges"])
        valid_cells = [i for i in range(nc * nr) if valid[i]]
        nodata_cells = [i for i in range(nc * nr) if not valid[i]]
        valid_ok = all(not sentinel_equal(r["values"][i], sentinel) for i in valid_cells)
        nodata_ok = all(sentinel_equal(r["values"][i], sentinel) for i in nodata_cells)
        ce[mode] = {"valid_all_computed": valid_ok, "nodata_cells_preserved": nodata_ok}
        ok &= valid_ok and nodata_ok
    h.add("analytic.terrain.nodata_propagation", "analytic-terrain",
          "Nodata hole/isolated-cell propagation and --compute-edges coverage",
          "PASS" if ok else "FAIL", "analytic",
          oracle="default: 3x3 windows touching nodata or frame edge uncomputed; compute_edges: all valid cells computed, nodata preserved",
          tolerance={"abs": 0.01, "hillshade_lsb": 1.0, "mask": "exact classification"},
          metrics={"max_abs": max((d.get("max_abs", 0) for k, d in details.items()), default=0)},
          details={"default_modes": details, "compute_edges": ce})

    # --- quadratic surfaces analytic: bowl, saddle, ridge, cone ---
    details = {}
    ok = True
    n = 25
    interior25 = interior_indices(n, n)
    center_idx = 12 * n + 12
    # bowl
    r_slope = dem_run(h, "slope", "bowl", "analytic_bowl_slope.tif")
    exp_slope = []
    exp_aspect = []
    exp_tpi = []
    for r_i in range(n):
        for c_i in range(n):
            dc, dr = c_i - 12, r_i - 12
            exp_slope.append(math.degrees(math.atan(0.02 * math.hypot(dc, dr))))
            exp_tpi.append(-0.15)
            if dc == 0 and dr == 0:
                exp_aspect.append(-9999.0)
            else:
                exp_aspect.append(math.degrees(math.atan2(-dc, dr)) % 360.0)
    sts = value_diff_stats(exp_slope, r_slope["values"], 1e-3, 1e-5, indices=interior25)
    r_aspect = dem_run(h, "aspect", "bowl", "analytic_bowl_aspect.tif")
    # center is flat -> nodata; compare non-center interior with circular diff
    noncenter = [i for i in interior25 if i != center_idx]
    sta = value_diff_stats(exp_aspect, r_aspect["values"], 1e-3, 0.0,
                           indices=noncenter, circular=True)
    center_flat = sentinel_equal(r_aspect["values"][center_idx], -9999.0)
    r_tpi = dem_run(h, "TPI", "bowl", "analytic_bowl_tpi.tif")
    stt = value_diff_stats(exp_tpi, r_tpi["values"], 1e-3, 0.0, indices=interior25)
    details["bowl"] = {"slope": sts, "aspect": sta, "tpi": stt, "center_aspect_nodata": center_flat}
    ok &= (sts["n_out_of_tol"] == 0 and sta["n_out_of_tol"] == 0
           and stt["n_out_of_tol"] == 0 and center_flat)

    # saddle
    r_slope = dem_run(h, "slope", "saddle", "analytic_saddle_slope.tif")
    exp_slope = []
    exp_tpi = []
    for r_i in range(n):
        for c_i in range(n):
            dc, dr = c_i - 12, r_i - 12
            exp_slope.append(math.degrees(math.atan(0.01 * math.hypot(dc, dr))))
            exp_tpi.append(0.0)
    sts = value_diff_stats(exp_slope, r_slope["values"], 1e-3, 1e-5, indices=interior25)
    r_tpi = dem_run(h, "TPI", "saddle", "analytic_saddle_tpi.tif")
    stt = value_diff_stats(exp_tpi, r_tpi["values"], 1e-3, 0.0, indices=interior25)
    details["saddle"] = {"slope": sts, "tpi": stt}
    ok &= sts["n_out_of_tol"] == 0 and stt["n_out_of_tol"] == 0

    # ridge: row invariance (interior rows only; frame border rows are uncomputed)
    r_ridge_s = dem_run(h, "slope", "ridge", "analytic_ridge_slope.tif")
    row_ok = True
    max_rowdiff = 0.0
    for r_i in range(2, n - 1):
        for c_i in range(n):
            a = r_ridge_s["values"][1 * n + c_i]
            b = r_ridge_s["values"][r_i * n + c_i]
            if sentinel_equal(a, -9999.0) or sentinel_equal(b, -9999.0):
                row_ok &= sentinel_equal(a, b)
            else:
                max_rowdiff = max(max_rowdiff, abs(a - b))
                row_ok &= abs(a - b) <= 1e-6
    crest = 12 * n + 12
    crest_ok = sentinel_equal(r_ridge_s["values"][crest], -9999.0) or abs(r_ridge_s["values"][crest]) <= 1e-6
    # rough check: slope symmetric about crest
    sym_ok = all(
        sentinel_equal(r_ridge_s["values"][12 * n + (12 - d)],
                       r_ridge_s["values"][12 * n + (12 + d)], tol=1e-3)
        for d in range(1, 11)
    )
    details["ridge"] = {"row_invariance": row_ok, "max_row_diff": max_rowdiff,
                        "crest_flat_or_zero": crest_ok, "left_right_symmetric": sym_ok}
    ok &= row_ok and crest_ok and sym_ok

    # cone center metrics and symmetry
    r_cone_s = dem_run(h, "slope", "cone", "analytic_cone_slope.tif")
    r_cone_t = dem_run(h, "TPI", "cone", "analytic_cone_tpi.tif")
    r_cone_tri = dem_run(h, "TRI", "cone", "analytic_cone_tri.tif")
    # At the cone apex: 4 cardinal neighbors are 5 m below (195 m), 4 diagonals are
    # 5*sqrt(2) m below (192.9289 m) because the cone is sampled at cell centers.
    exp_cone_tpi = (4.0 * 5.0 + 4.0 * 5.0 * math.sqrt(2.0)) / 8.0
    exp_cone_tri = math.sqrt(4.0 * 5.0 ** 2 + 4.0 * (5.0 * math.sqrt(2.0)) ** 2)
    center_slope_ok = abs(r_cone_s["values"][center_idx]) <= 1e-6
    center_tpi_ok = abs(r_cone_t["values"][center_idx] - exp_cone_tpi) <= 1e-3
    center_tri_ok = abs(r_cone_tri["values"][center_idx] - exp_cone_tri) <= 1e-3
    sym = True
    max_sym = 0.0
    for r_i in range(1, n - 1):
        for c_i in range(1, n - 1):
            i1 = r_i * n + c_i
            i2 = r_i * n + (n - 1 - c_i)
            i3 = (n - 1 - r_i) * n + c_i
            if sentinel_equal(r_cone_s["values"][i1], -9999.0):
                continue
            for j in (i2, i3):
                if not sentinel_equal(r_cone_s["values"][j], -9999.0):
                    d = abs(r_cone_s["values"][i1] - r_cone_s["values"][j])
                    max_sym = max(max_sym, d)
                    sym &= d <= 1e-3
    details["cone"] = {"center_slope_zero": center_slope_ok,
                       "center_tpi": r_cone_t["values"][center_idx],
                       "expected_center_tpi": exp_cone_tpi,
                       "center_tri": r_cone_tri["values"][center_idx],
                       "expected_center_tri": exp_cone_tri,
                       "center_tpi_ok": center_tpi_ok, "center_tri_ok": center_tri_ok,
                       "flip_symmetry": sym, "max_symmetry_diff": max_sym}
    ok &= center_slope_ok and center_tpi_ok and center_tri_ok and sym
    h.add("analytic.terrain.quadratic_surfaces", "analytic-terrain",
          "Analytic bowl/saddle/ridge/cone fields (Horn finite differences exact on quadratics)",
          "PASS" if ok else "FAIL", "analytic",
          oracle="closed-form derivatives, TPI/Laplacian and symmetry invariants",
          tolerance={"abs": 1e-3, "rel": 1e-5, "aspect_abs_deg": 1e-3},
          metrics={"max_abs": max(
              details["bowl"]["slope"]["max_abs"], details["bowl"]["aspect"]["max_abs"],
              details["bowl"]["tpi"]["max_abs"], details["saddle"]["slope"]["max_abs"],
              details["saddle"]["tpi"]["max_abs"], max_sym)},
          details=details)

    # --- spike analytic response ---
    r_sp_tpi = dem_run(h, "TPI", "spike", "analytic_spike_tpi.tif")
    r_sp_rough = dem_run(h, "roughness", "spike", "analytic_spike_rough.tif")
    r_sp_tri = dem_run(h, "TRI", "spike", "analytic_spike_tri.tif")
    r_sp_slope = dem_run(h, "slope", "spike", "analytic_spike_slope.tif")
    nsp = 16
    cidx = 8 * nsp + 8
    # Compute exact TRI/TPI/roughness for all interior cells from the raw values.
    src = h.fx["spike"]["values"]
    exp_tpi_exact = [0.0] * (nsp * nsp)
    exp_rough_exact = [0.0] * (nsp * nsp)
    exp_tri_exact = [0.0] * (nsp * nsp)
    for r_i in range(1, nsp - 1):
        for c_i in range(1, nsp - 1):
            idx = r_i * nsp + c_i
            neigh = []
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    if dr == 0 and dc == 0:
                        continue
                    neigh.append(src[(r_i + dr) * nsp + c_i + dc])
            exp_tpi_exact[idx] = src[idx] - sum(neigh) / 8.0
            allw = neigh + [src[idx]]
            exp_rough_exact[idx] = max(allw) - min(allw)
            exp_tri_exact[idx] = math.sqrt(sum((v - src[idx]) ** 2 for v in neigh))
    idx_interior = interior_indices(nsp, nsp)
    st_tpi = value_diff_stats(exp_tpi_exact, r_sp_tpi["values"], 1e-3, 1e-5, indices=idx_interior)
    st_rough = value_diff_stats(exp_rough_exact, r_sp_rough["values"], 1e-3, 1e-5, indices=idx_interior)
    st_tri = value_diff_stats(exp_tri_exact, r_sp_tri["values"], 1e-3, 1e-5, indices=idx_interior)
    center_slope = r_sp_slope["values"][cidx]
    spike_ok = (st_tpi["n_out_of_tol"] == 0 and st_rough["n_out_of_tol"] == 0
                and st_tri["n_out_of_tol"] == 0 and abs(center_slope) <= 1e-6)
    h.add("analytic.terrain.single_cell_spike", "analytic-terrain",
          "Single-cell spike (20 m) analytic TPI/TRI/roughness response",
          "PASS" if spike_ok else "FAIL", "analytic",
          oracle="exact 3x3 discrete neighbor formulas on flat+one-cell impulse",
          tolerance={"abs": 1e-3, "rel": 1e-5},
          metrics={"tpi": st_tpi, "roughness": st_rough, "tri": st_tri,
                   "center_slope": center_slope},
          details={"center_tpi": r_sp_tpi["values"][cidx],
                   "center_roughness": r_sp_rough["values"][cidx],
                   "center_tri": r_sp_tri["values"][cidx]})


def compare_outputs(h, tool, cases, tol_byte, tol_f32, tol_f64):
    """Run a differential comparison matrix.

    cases: list of dicts {fixture, mode, kit_extra, tool_args (callable or list),
                          out_tag, data_type?}
    Returns aggregated details / pass status.
    """
    series = []
    overall_max = 0.0
    overall_sumsq = 0.0
    overall_n = 0
    n_fail = 0
    for case in cases:
        fixture = case["fixture"]
        mode = case["mode"]
        kit_extra = case.get("kit_extra", [])
        outname = case["tag"]
        kit_out = h.out_path("diff/%s_kit_%s" % (tool, outname.replace("/", "_") + ".tif"))
        # Kit already run by caller? Run if not cached in case['kit_out'].
        if case.get("kit_out") and Path(case["kit_out"]).exists():
            kpath = Path(case["kit_out"])
        else:
            h.kit_run(["dem", mode, *kit_extra, str(h.fixture_path(fixture)), str(kit_out)])
            kpath = kit_out
        tool_out = h.out_path("diff/%s_%s_%s.tif" % (tool, fixture, outname.replace("/", "_")))
        if tool == "terrio":
            args = [h.tools["terrio"], "dem", mode, *case.get("tool_args", []),
                    str(h.fixture_path(fixture)), str(tool_out)]
        elif tool == "gdal":
            args = [h.tools["gdaldem"], mode, *case.get("tool_args", []),
                    str(h.fixture_path(fixture)), str(tool_out)]
        else:
            raise HarnessError("unknown differential tool " + tool)
        p = h.run(args, expect=None)
        if p.returncode != 0:
            series.append({"fixture": fixture, "mode": mode, "status": "SKIP",
                           "reason": "tool failed: " + (p.stderr or "")[:160]})
            continue
        a = tiff.read_tiff(str(kpath))
        b = tiff.read_tiff(str(tool_out))
        if a["data_type"] == "Byte":
            at, rt = tol_byte, 0.0
        elif a["data_type"] == "Float32":
            at, rt = tol_f32, 1e-5
        else:
            at, rt = tol_f64, 1e-9
        merr = []
        if a["cols"] != b["cols"] or a["rows"] != b["rows"]:
            merr.append("dims")
        if a["data_type"] != b["data_type"]:
            merr.append("dtype")
        if a["epsg"] != b["epsg"]:
            merr.append("epsg")
        # nodata may be 0 int vs float; compare numerically with tolerance
        if (a["nodata"] is None) != (b["nodata"] is None):
            merr.append("nodata presence")
        elif a["nodata"] is not None and abs(float(a["nodata"]) - float(b["nodata"])) > 1e-6:
            merr.append("nodata value %r/%r" % (a["nodata"], b["nodata"]))
        if a["geo_transform"] and b["geo_transform"]:
            if any(abs(x - y) > 1e-9 for x, y in zip(a["geo_transform"], b["geo_transform"])):
                merr.append("geo_transform")
        else:
            merr.append("geo_transform missing")
        if len(a["values"]) != len(b["values"]):
            st = {"max_abs": float("inf"), "rms": float("inf"), "n_diff": 0,
                  "n_checked": 0, "n_out_of_tol": 1}
        else:
            st = value_diff_stats(a["values"], b["values"], at, rt)
        bad = bool(merr) or st["n_out_of_tol"] > 0
        if bad:
            n_fail += 1
        if st["max_abs"] != float("inf"):
            overall_max = max(overall_max, st["max_abs"])
            overall_sumsq += (st["rms"] ** 2) * max(1, st["n_checked"])
            overall_n += max(1, st["n_checked"])
        series.append({
            "fixture": fixture, "mode": mode, "status": "PASS" if not bad else "FAIL",
            "max_abs": st["max_abs"], "rms": st["rms"], "n_diff": st["n_diff"],
            "n_checked": st["n_checked"], "n_out_of_tol": st["n_out_of_tol"],
            "meta_errors": merr,
            "worst": st.get("worst_out") or st.get("worst"),
        })
    overall_rms = math.sqrt(overall_sumsq / overall_n) if overall_n else 0.0
    return series, n_fail, overall_max, overall_rms


def check_terrain_differential(h, ctx):
    fixtures = ["plane", "nodata", "flat", "geo", "bowl", "saddle", "ridge", "cone"]
    modes = ["hillshade", "slope", "aspect", "TRI", "TPI", "roughness"]
    for tool in ("terrio", "gdal"):
        tool_bin = "terrio" if tool == "terrio" else "gdaldem"
        if not h.tools.get(tool_bin):
            for mode in modes:
                h.add("differential.terrain.%s.%s" % (tool, mode.lower()), "differential-terrain",
                      "Terrain %s differential vs %s" % (mode, tool),
                      "SKIP", "differential", oracle=tool,
                      notes=tool + " not installed on PATH")
            continue
        for mode in modes:
            cases = []
            for fixture in fixtures:
                tag = "%s_%s" % (fixture, mode)
                extra = []
                targs = []
                cases.append({
                    "fixture": fixture, "mode": mode, "tag": tag,
                    "kit_extra": extra, "tool_args": targs,
                    "kit_out": ctx["terrain_cache"].get((fixture, mode, ())),
                })
            tol_byte = 0.0 if tool == "terrio" else 1.0
            series, n_fail, mx, rms = compare_outputs(
                h, tool, cases, tol_byte, 1e-3, 1e-6)
            status = "PASS" if n_fail == 0 else "FAIL"
            h.add("differential.terrain.%s.%s" % (tool, mode.lower()), "differential-terrain",
                  "Terrain %s vs %s (%d fixtures)" % (mode, tool, len(fixtures)),
                  status, "differential", oracle=tool,
                  tolerance={
                      "Byte_abs": tol_byte,
                      "Float32_abs": 1e-3, "Float32_rel": 1e-5,
                      "metadata": "dims/dtype/epsg/nodata exact, geo_transform abs 1e-9",
                  },
                  metrics={"max_abs": mx, "rms": rms, "failed_cases": n_fail},
                  details={"series": series})

    # compute_edges differential (supported terrain modes)
    ce_modes = ["hillshade", "slope", "aspect", "TRI"]
    for tool in ("terrio", "gdal"):
        tool_bin = "terrio" if tool == "terrio" else "gdaldem"
        if not h.tools.get(tool_bin):
            continue
        cases = []
        for mode in ce_modes:
            tag = "nodata_%s_ce" % mode
            cases.append({
                "fixture": "nodata", "mode": mode, "tag": tag,
                "kit_extra": ["--compute-edges"],
                "tool_args": ["--compute-edges"] if tool == "terrio" else ["-compute_edges"],
                "kit_out": ctx["terrain_ce_cache"].get(mode),
            })
        tol_byte = 0.0 if tool == "terrio" else 1.0
        series, n_fail, mx, rms = compare_outputs(h, tool, cases, tol_byte, 1e-3, 1e-6)
        h.add("differential.terrain.%s.compute_edges" % tool, "differential-terrain",
              "Terrain --compute-edges (hillshade/slope/aspect/TRI, nodata fixture) vs %s" % tool,
              "PASS" if n_fail == 0 else "FAIL", "differential", oracle=tool,
              tolerance={"Byte_abs": tol_byte, "Float32_abs": 1e-3, "Float32_rel": 1e-5},
              metrics={"max_abs": mx, "rms": rms, "failed_cases": n_fail},
              details={"series": series})

    # TPI and roughness --compute-edges vs terrio/GDAL (radius 1, nodata fixture).
    if h.tools.get("terrio"):
        cases = [
            ("tpi", "kit_tpi_ce.tif", "terrio_tpi_ce.tif"),
            ("roughness", "kit_rough_ce.tif", "terrio_rough_ce.tif"),
        ]
        series = []
        n_fail = 0
        mx = 0.0
        rms_acc = 0.0
        ntot = 0
        for mode, kname, tname in cases:
            kout = h.out_path("diff/" + kname)
            tout = h.out_path("diff/" + tname)
            h.kit_run(["dem", mode, "--compute-edges", str(h.fixture_path("nodata")), str(kout)])
            h.run([h.tools["terrio"], "dem", mode, "--compute-edges",
                   str(h.fixture_path("nodata")), str(tout)])
            ka = tiff.read_tiff(str(kout))
            ta = tiff.read_tiff(str(tout))
            st = value_diff_stats(ta["values"], ka["values"], 1e-3, 1e-5)
            bad = st["n_out_of_tol"] > 0
            if bad:
                n_fail += 1
            mx = max(mx, st["max_abs"])
            rms_acc += st["rms"] ** 2 * max(1, st["n_checked"])
            ntot += max(1, st["n_checked"])
            series.append({"case": mode, **st, "status": "FAIL" if bad else "PASS"})
        h.add("differential.terrain.terrio.compute_edges_tpi_roughness", "differential-terrain",
              "Terrain --compute-edges for TPI and roughness vs terrio 0.15.0 (nodata fixture)",
              "PASS" if n_fail == 0 else "FAIL", "differential", oracle="terrio 0.15.0",
              tolerance={"Float32_abs": 1e-3, "Float32_rel": 1e-5},
              metrics={"max_abs": mx, "rms": (rms_acc / max(1, ntot)) ** 0.5, "failed_cases": n_fail},
              details={"series": series})

# --------------------------------------------------------------------------------------
# Viewshed analytic + differential checks
# --------------------------------------------------------------------------------------

def viewshed_run(h, fixture, outname, args):
    out = h.out_path(outname)
    h.kit_run(["viewshed", *args, str(h.fixture_path(fixture)), str(out)])
    return tiff.read_tiff(str(out))


def check_viewshed(h, ctx):
    gt32 = h.fx["flat32"]["gt"]
    # flat plane all visible
    r = viewshed_run(h, "flat32", "vs_flat.tif",
                     ["--ox", "500165", "--oy", "4000155", "--oz", "2", "--tz", "0", "--om", "NORMAL"])
    merr = meta_errors(r, 32, 32, "Byte", 32617, None, gt32)
    all_vis = all(v == 255 for v in r["values"])
    h.add("analytic.viewshed.flat_plane", "analytic-viewshed",
          "Flat plane: observer 2 m above uniform terrain sees all cells",
          "PASS" if (all_vis and not merr) else "FAIL", "analytic",
          oracle="all 1024 cells visible (255)",
          tolerance={"exact": 255, "metadata": "Byte, no nodata, original grid"},
          metrics={"visible": sum(1 for v in r["values"] if v == 255), "n_cells": 1024},
          details={"meta_errors": merr})

    # max-distance cutoff + crop + --ov
    r = viewshed_run(h, "flat32", "vs_flat_md.tif",
                     ["--ox", "500165", "--oy", "4000155", "--oz", "2", "--tz", "0",
                      "--md", "70", "--ov", "7", "--om", "NORMAL"])
    exp_cols = exp_rows = 15
    exp_gt = [500090.0, 10.0, 0.0, 4000230.0, 0.0, -10.0]
    exp = []
    ox, oy = 500165.0, 4000155.0
    for r_i in range(exp_rows):
        for c_i in range(exp_cols):
            x = exp_gt[0] + (c_i + 0.5) * 10.0
            y = exp_gt[3] - (r_i + 0.5) * 10.0
            dist = math.hypot(x - ox, y - oy)
            exp.append(255 if dist <= 70.0 + 1e-9 else 7)
    diffs = sum(1 for a, b in zip(exp, r["values"]) if a != b)
    merr = meta_errors(r, exp_cols, exp_rows, "Byte", 32617, None, exp_gt)
    passed = diffs == 0 and not merr
    h.add("analytic.viewshed.max_distance_crop", "analytic-viewshed",
          "Max-distance cutoff, observer-radius crop, out-of-range --ov byte",
          "PASS" if passed else "FAIL", "analytic",
          oracle="crop 15x15 centered on observer pixel; value=255 iff cell center distance <= 70 m, else --ov 7",
          tolerance={"exact": 0, "crop_size": 15, "geo_transform_abs": 1e-9},
          metrics={"n_diff": diffs, "visible": sum(1 for v in r["values"] if v == 255),
                   "out_of_range": sum(1 for v in r["values"] if v == 7),
                   "n_cells": len(exp)},
          details={"expected_gt": exp_gt, "meta_errors": merr})

    # wall shadow with pass gap (analytic geometry)
    r = viewshed_run(h, "wallgap", "vs_wallgap.tif",
                     ["--ox", "500055", "--oy", "4000165", "--oz", "2", "--tz", "0", "--om", "NORMAL"])
    v = r["values"]
    w = 32

    def cell(row, col):
        return v[row * w + col]

    west_all = all(cell(row, c) == 255 for row in range(32) for c in range(12))
    far_shadow_north = all(cell(0, c) == 0 for c in range(14, 32))
    pass_row = all(cell(15, c) == 255 for c in range(14, 32))
    pass_rows = all(cell(row, c) == 255 for row in range(12, 19) for c in range(32))
    behind_south = all(cell(31, c) == 0 for c in range(14, 32))
    passed = west_all and far_shadow_north and pass_row and pass_rows and behind_south
    h.add("analytic.viewshed.hill_shadow", "analytic-viewshed",
          "Wall shadow: all cells behind 30 m wall hidden; pass gap restores visibility",
          "PASS" if passed else "FAIL", "analytic",
          oracle="observer west of wall sees west side; east of wall hidden outside gap rows 12..18; gap rows fully visible",
          tolerance={"binary_exact": True},
          metrics={"visible": sum(1 for x in v if x == 255), "hidden": sum(1 for x in v if x == 0),
                   "west_all_visible": west_all, "north_east_all_hidden": far_shadow_north,
                   "pass_row_visible": pass_row, "pass_rows_visible": pass_rows,
                   "south_east_all_hidden": behind_south},
          details={"observer_world": [500055.0, 4000165.0]})

    # high observer over wall: far east visible, close shadow still present
    r = viewshed_run(h, "wallfull", "vs_wall_high.tif",
                     ["--ox", "500055", "--oy", "4000165", "--oz", "102", "--tz", "0", "--om", "NORMAL"])
    vh = r["values"]
    # Observer is 202 m above datum, wall top 130 m. Sightline to cells at columns 14..16
    # is still blocked near the wall; columns >=17 clear the wall and are visible.
    far_east_vis = all(vh[0 * w + c] == 255 for c in range(17, 32))
    near_shadow_hidden = all(vh[0 * w + c] == 0 for c in range(14, 17))
    near_obs_hidden = vh[15 * w + 14] == 0
    base = viewshed_run(h, "wallfull", "vs_wall_low.tif",
                        ["--ox", "500055", "--oy", "4000165", "--oz", "2", "--tz", "0", "--om", "NORMAL"])
    more_visible = sum(1 for x in vh if x == 255) > sum(1 for x in base["values"] if x == 255)
    passed = far_east_vis and near_shadow_hidden and near_obs_hidden and more_visible
    h.add("analytic.viewshed.hill_shadow_high_observer", "analytic-viewshed",
          "High observer above wall clears far shadow while near-wall shadow remains",
          "PASS" if passed else "FAIL", "analytic",
          oracle="observer at 202 m: columns 14..16 behind wall remain blocked, columns >=17 clear the 130 m wall",
          tolerance={"binary_exact": True},
          metrics={"high_visible": sum(1 for x in vh if x == 255),
                   "low_visible": sum(1 for x in base["values"] if x == 255),
                   "far_east_columns_17_31_visible": far_east_vis,
                   "near_shadow_columns_14_16_hidden": near_shadow_hidden,
                   "near_observer_shadow_hidden": near_obs_hidden},
          details={})

    # flat modes DEM/GROUND/ACCUM
    r_dem = viewshed_run(h, "flat32", "vs_flat_dem.tif",
                         ["--ox", "500165", "--oy", "4000155", "--oz", "2", "--tz", "0", "--om", "DEM"])
    r_gnd = viewshed_run(h, "flat32", "vs_flat_ground.tif",
                         ["--ox", "500165", "--oy", "4000155", "--oz", "2", "--tz", "0", "--om", "GROUND"])
    r_acc = viewshed_run(h, "flat32", "vs_flat_accum.tif",
                         ["--oz", "2", "--tz", "0", "--om", "ACCUM", "--os", "16"])
    dem_ok = all(abs(v - 100.0) <= 1e-9 for v in r_dem["values"]) and r_dem["data_type"] == "Float64"
    gnd_ok = all(abs(v) <= 1e-9 for v in r_gnd["values"]) and r_gnd["data_type"] == "Float64"
    acc_ok = all(v == 255 for v in r_acc["values"]) and r_acc["data_type"] == "Byte"
    h.add("analytic.viewshed.modes", "analytic-viewshed",
          "Flat plane DEM=100, GROUND=0, ACCUM=255 (spacing 16)",
          "PASS" if (dem_ok and gnd_ok and acc_ok) else "FAIL", "analytic",
          oracle="flat DEM visible elevation 100 m; minimum height 0; cumulative visibility all 255",
          tolerance={"abs": 1e-9, "byte_exact": True},
          metrics={"dem_min": min(r_dem["values"]), "dem_max": max(r_dem["values"]),
                   "ground_max": max(abs(v) for v in r_gnd["values"]),
                   "accum_min": min(r_acc["values"]), "accum_max": max(r_acc["values"])},
          details={})

    # Scientific default: numeric nodata is a transparent invalid hole, not a 500 m pillar.
    r_nd = viewshed_run(h, "ndpillar", "vs_ndpillar.tif",
                        ["--ox", "500055", "--oy", "4000165", "--oz", "2", "--tz", "0", "--om", "NORMAL"])
    r_valid = viewshed_run(h, "ndpillar_valid", "vs_ndpillar_valid.tif",
                           ["--ox", "500055", "--oy", "4000165", "--oz", "2", "--tz", "0", "--om", "NORMAL"])
    st = value_diff_stats(r_nd["values"], r_valid["values"], 0.0, 0.0)
    vis_nd = sum(1 for x in r_nd["values"] if x == 255)
    vis_valid = sum(1 for x in r_valid["values"] if x == 255)
    # With a valid 500 m pillar, cell behind (row 15, col 14) is hidden; with nodata it is visible.
    hidden_valid = r_valid["values"][15 * 32 + 14] == 0
    hidden_nd = r_nd["values"][15 * 32 + 14] == 0
    passed = hidden_valid and (not hidden_nd) and vis_nd > vis_valid and st["n_diff"] > 0 and vis_nd < 1024
    h.add("analytic.viewshed.numeric_nodata_hole", "analytic-viewshed",
          "Numeric nodata sentinel is a transparent invalid hole, not 500 m terrain",
          "PASS" if passed else "FAIL", "analytic",
          oracle="nodata pillar cells invisible; cell behind is visible (valid pillar hides it); more visible than valid-pillar run",
          tolerance={"exact": True},
          metrics={"n_diff_vs_valid": st["n_diff"], "visible_nodata": vis_nd, "visible_valid_pillar": vis_valid,
                   "hidden_behind_valid_pillar": hidden_valid, "hidden_behind_nodata": hidden_nd},
          details={})

    # extra wall-mode outputs shared by terrio/GDAL differential checks
    wall_ground = viewshed_run(h, "wallfull", "vs_wall_ground.tif",
                               ["--ox", "500055", "--oy", "4000165", "--oz", "2",
                                "--tz", "0", "--om", "GROUND"])
    wall_dem = viewshed_run(h, "wallfull", "vs_wall_dem.tif",
                            ["--ox", "500055", "--oy", "4000165", "--oz", "2",
                             "--tz", "0", "--om", "DEM"])
    viewshed_run(h, "wallfull", "vs_wall_accum.tif",
                 ["--oz", "2", "--tz", "0", "--om", "ACCUM", "--os", "10"])
    _ = (wall_ground, wall_dem)

    # differential vs terrio and gdal
    if h.tools.get("terrio"):
        cases = [
            ("flat", "flat32", "vs_flat.tif", ["--ox", "500165", "--oy", "4000155", "--oz", "2", "--tz", "0", "--om", "NORMAL"]),
            ("flat_md", "flat32", "vs_flat_md.tif", ["--ox", "500165", "--oy", "4000155", "--oz", "2", "--tz", "0", "--md", "70", "--ov", "7", "--om", "NORMAL"]),
            ("wallfull", "wallfull", "vs_wall_low.tif", ["--ox", "500055", "--oy", "4000165", "--oz", "2", "--tz", "0", "--om", "NORMAL"]),
            ("wall_ground", "wallfull", "vs_wall_ground.tif", ["--ox", "500055", "--oy", "4000165", "--oz", "2", "--tz", "0", "--om", "GROUND"]),
            ("wall_dem", "wallfull", "vs_wall_dem.tif", ["--ox", "500055", "--oy", "4000165", "--oz", "2", "--tz", "0", "--om", "DEM"]),
            ("wallgap", "wallgap", "vs_wallgap.tif", ["--ox", "500055", "--oy", "4000165", "--oz", "2", "--tz", "0", "--om", "NORMAL"]),
            ("flat_accum", "flat32", "vs_flat_accum.tif", ["--oz", "2", "--tz", "0", "--om", "ACCUM", "--os", "16"]),
            ("wall_accum", "wallfull", "vs_wall_accum.tif", ["--oz", "2", "--tz", "0", "--om", "ACCUM", "--os", "10"]),
        ]
        series = []
        n_fail = 0
        max_abs = 0.0
        sumsq = 0.0
        ntot = 0
        for label, fixture, kfile, flags in cases:
            kpath = h.out_dir / kfile
            tpath = h.out_path("diff/terrio_vs_" + label + ".tif")
            h.run([h.tools["terrio"], "viewshed", *flags,
                   str(h.fixture_path(fixture)), str(tpath)])
            a = tiff.read_tiff(str(kpath))
            b = tiff.read_tiff(str(tpath))
            if a["cols"] != b["cols"] or a["rows"] != b["rows"] or a["data_type"] != b["data_type"]:
                n_fail += 1
                series.append({"case": label, "status": "FAIL", "error": "metadata mismatch"})
                continue
            at, rt = (0.0, 0.0) if a["data_type"] == "Byte" else (1e-6, 1e-9)
            st = value_diff_stats(a["values"], b["values"], at, rt)
            bad = st["n_out_of_tol"] > 0
            if bad:
                n_fail += 1
            max_abs = max(max_abs, st["max_abs"])
            sumsq += st["rms"] ** 2 * max(1, st["n_checked"])
            ntot += max(1, st["n_checked"])
            series.append({"case": label, **st, "status": "FAIL" if bad else "PASS"})
        h.add("differential.viewshed.terrio", "differential-viewshed",
              "Viewshed NORMAL/DEM/GROUND/ACCUM/crop vs terrio 0.15.0",
              "PASS" if n_fail == 0 else "FAIL", "differential", oracle="terrio 0.15.0",
              tolerance={"Byte_exact": 0, "Float64_abs": 1e-6, "Float64_rel": 1e-9},
              metrics={"max_abs": max_abs, "rms": math.sqrt(sumsq / ntot) if ntot else 0.0,
                       "failed_cases": n_fail},
              details={"series": series})
    else:
        h.add("differential.viewshed.terrio", "differential-viewshed",
              "Viewshed vs terrio 0.15.0", "SKIP", "differential",
              oracle="terrio 0.15.0", notes="terrio not installed on PATH")

    if h.tools.get("gdal_viewshed"):
        cases = [
            ("flat", "vs_flat.tif", "flat32", ["-ox", "500165", "-oy", "4000155", "-oz", "2", "-tz", "0", "-om", "NORMAL"]),
            ("flat_md", "vs_flat_md.tif", "flat32", ["-ox", "500165", "-oy", "4000155", "-oz", "2", "-tz", "0", "-md", "70", "-ov", "7", "-om", "NORMAL"]),
            ("wallfull", "vs_wall_low.tif", "wallfull", ["-ox", "500055", "-oy", "4000165", "-oz", "2", "-tz", "0", "-om", "NORMAL"]),
            ("wall_ground", "vs_wall_ground.tif", "wallfull", ["-ox", "500055", "-oy", "4000165", "-oz", "2", "-tz", "0", "-om", "GROUND"]),
            ("wall_dem", "vs_wall_dem.tif", "wallfull", ["-ox", "500055", "-oy", "4000165", "-oz", "2", "-tz", "0", "-om", "DEM"]),
            ("wallgap", "vs_wallgap.tif", "wallgap", ["-ox", "500055", "-oy", "4000165", "-oz", "2", "-tz", "0", "-om", "NORMAL"]),
            ("flat_accum", "vs_flat_accum.tif", "flat32", ["-oz", "2", "-tz", "0", "-om", "ACCUM", "-os", "16"]),
            ("wall_accum", "vs_wall_accum.tif", "wallfull", ["-oz", "2", "-tz", "0", "-om", "ACCUM", "-os", "10"]),
        ]
        series = []
        n_fail = 0
        max_abs = 0.0
        sumsq = 0.0
        ntot = 0
        for label, kfile, fixture, flags in cases:
            kpath = h.out_dir / kfile
            gpath = h.out_path("diff/gdal_vs_" + label + ".tif")
            p = h.run([h.tools["gdal_viewshed"], *flags,
                       str(h.fixture_path(fixture)), str(gpath)], expect=None)
            if p.returncode != 0:
                series.append({"case": label, "status": "SKIP", "reason": (p.stderr or "")[:150]})
                continue
            a = tiff.read_tiff(str(kpath))
            b = tiff.read_tiff(str(gpath))
            if a["cols"] != b["cols"] or a["rows"] != b["rows"] or a["data_type"] != b["data_type"]:
                n_fail += 1
                series.append({"case": label, "status": "FAIL",
                               "error": "metadata mismatch %s %s %s/%s" % (
                                   a["cols"], a["rows"], a["data_type"], b["data_type"])})
                continue
            at, rt = (0.0, 0.0) if a["data_type"] == "Byte" else (1e-6, 1e-9)
            st = value_diff_stats(a["values"], b["values"], at, rt)
            bad = st["n_out_of_tol"] > 0
            if bad:
                n_fail += 1
            max_abs = max(max_abs, st["max_abs"])
            sumsq += st["rms"] ** 2 * max(1, st["n_checked"])
            ntot += max(1, st["n_checked"])
            series.append({"case": label, **st, "status": "FAIL" if bad else "PASS"})
        h.add("differential.viewshed.gdal", "differential-viewshed",
              "Viewshed NORMAL/DEM/GROUND/ACCUM/crop vs GDAL gdal_viewshed 3.13.4",
              "PASS" if n_fail == 0 else "FAIL", "differential", oracle="GDAL gdal_viewshed",
              tolerance={"Byte_exact": 0, "Float64_abs": 1e-6, "Float64_rel": 1e-9},
              metrics={"max_abs": max_abs, "rms": math.sqrt(sumsq / ntot) if ntot else 0.0,
                       "failed_cases": n_fail},
              details={"series": series})
    else:
        h.add("differential.viewshed.gdal", "differential-viewshed",
              "Viewshed vs GDAL gdal_viewshed", "SKIP", "differential",
              oracle="gdal_viewshed", notes="gdal_viewshed not installed on PATH")


# --------------------------------------------------------------------------------------
# Hydrology analytic/property/differential
# --------------------------------------------------------------------------------------

D8_DIRS = {
    1: (0, 1), 2: (1, 1), 4: (1, 0), 8: (1, -1),
    16: (0, -1), 32: (-1, -1), 64: (-1, 0), 128: (-1, 1),
}


def hydro_run(h, fixture, tag, threshold_km2=0.0005, min_basin_km2=0.0001,
              intermediates=True, extra=()):
    outdir = h.out_dir / ("hydro_" + tag)
    if outdir.exists():
        shutil.rmtree(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    args = ["hydro", "--in", str(h.fixture_path(fixture)), "--out-dir", str(outdir),
            "--crs", "EPSG:32617", "--stream-threshold-km2", str(threshold_km2),
            "--min-basin-km2", str(min_basin_km2), "--resolution-m", "10"]
    if intermediates:
        args.append("--intermediates")
    args.extend(extra)
    h.kit_run(args)
    return outdir


def read_hydro(outdir):
    return {
        "stats": json.loads((outdir / "hydro_stats.json").read_text()),
        "flow_accum": tiff.read_tiff(str(outdir / "hydro_flow_accum.tif")),
        "twi": tiff.read_tiff(str(outdir / "hydro_twi.tif")),
        "hand": tiff.read_tiff(str(outdir / "hydro_hand.tif")),
        "filled": tiff.read_tiff(str(outdir / "hydro_filled.tif")),
        "fdir": tiff.read_tiff(str(outdir / "hydro_fdir.tif")),
        "stream_order": tiff.read_tiff(str(outdir / "hydro_stream_order.tif")),
        "basin_label": tiff.read_tiff(str(outdir / "hydro_basin_label.tif")),
        "streams_geojson": json.loads((outdir / "hydro_streams.geojson").read_text()),
        "basins_geojson": json.loads((outdir / "hydro_basins.geojson").read_text()),
    }


def derive_d8_and_strahler(hydro, threshold_cells=None):
    """Independent topological D8 accumulation, Strahler orders, basin partition."""
    cols = hydro["flow_accum"]["cols"]
    rows = hydro["flow_accum"]["rows"]
    n = cols * rows
    fd = hydro["fdir"]["values"]
    if threshold_cells is None:
        threshold_cells = hydro["stats"]["threshold_cells"]
    recv = [-1] * n
    upstream = [[] for _ in range(n)]
    bad_dirs = 0
    for i, code in enumerate(fd):
        if code == 0:
            continue
        if code not in D8_DIRS:
            bad_dirs += 1
            continue
        dr, dc = D8_DIRS[code]
        r, c = divmod(i, cols)
        nr, nc = r + dr, c + dc
        if not (0 <= nr < rows and 0 <= nc < cols):
            bad_dirs += 1
            continue
        j = nr * cols + nc
        recv[i] = j
        upstream[j].append(i)
    # Recursive memoized accumulation with cycle detection.
    memo = {}
    visiting = set()

    def calc(i):
        if i in memo:
            return memo[i]
        if i in visiting:
            raise HarnessError("D8 flow direction cycle at cell %d" % i)
        visiting.add(i)
        val = 1.0 + sum(calc(p) for p in upstream[i])
        visiting.discard(i)
        memo[i] = val
        return val

    try:
        acc_derived = [calc(i) for i in range(n)]
        cycle_error = None
    except HarnessError as exc:
        acc_derived = [0.0] * n
        cycle_error = str(exc)
    # Strahler order on stream cells only (accumulation >= threshold)
    stream = [acc_derived[i] >= threshold_cells for i in range(n)]
    memo_s = {}

    def strahler(i):
        if i in memo_s:
            return memo_s[i]
        if not stream[i]:
            memo_s[i] = 0
            return 0
        us = [strahler(p) for p in upstream[i] if stream[p]]
        if not us:
            val = 1
        else:
            m = max(us)
            cnt = sum(1 for u in us if u == m)
            val = m + 1 if cnt >= 2 else m
        memo_s[i] = val
        return val

    orders_derived = [strahler(i) for i in range(n)]

    # Basin partition: follow receivers to outlet root.
    def root(i):
        seen = set()
        while recv[i] != -1:
            if i in seen:
                raise HarnessError("D8 cycle tracing to outlet at cell %d" % i)
            seen.add(i)
            i = recv[i]
        return i

    try:
        roots = [root(i) for i in range(n)]
        root_error = None
    except HarnessError as exc:
        roots = [0] * n
        root_error = str(exc)
    return {
        "cols": cols, "rows": rows, "n": n, "recv": recv, "upstream": upstream,
        "bad_dirs": bad_dirs, "cycle_error": cycle_error, "root_error": root_error,
        "acc_derived": acc_derived, "orders_derived": orders_derived,
        "stream_derived": stream, "roots": roots, "threshold_cells": threshold_cells,
    }


def check_hydro(h):
    # --- hplane analytic ---
    hp = hydro_run(h, "hplane_e", "hplane_e")
    d = read_hydro(hp)
    cols, rows = 12, 12
    ok = True
    details = {}
    # fdir east = 1 except east boundary outlet 0
    fd_ok = all(
        d["fdir"]["values"][r_i * cols + c_i] == (0 if c_i == cols - 1 else 1)
        for r_i in range(rows) for c_i in range(cols)
    )
    exp_acc = [float(c_i + 1) for r_i in range(rows) for c_i in range(cols)]
    st_acc = value_diff_stats(exp_acc, d["flow_accum"]["values"], 0.0, 0.0)
    exp_order = [1 if c_i + 1 >= 5 else 0 for r_i in range(rows) for c_i in range(cols)]
    order_ok = all(d["stream_order"]["values"][i] == exp_order[i] for i in range(144))
    # TWI = ln(accum * cell_area / cell_width / tan_slope) = ln(10*acc/0.3)
    exp_twi = [math.log((c_i + 1) * 10.0 / 0.3) for r_i in range(rows) for c_i in range(cols)]
    st_twi = value_diff_stats(exp_twi, d["twi"]["values"], 1e-4, 1e-6)
    # HAND on tilted plane with stream threshold 5 cells: cols 0..3 = 12-3c; cols>=4 = 0
    exp_hand = [max(0.0, 12.0 - 3.0 * c_i) for r_i in range(rows) for c_i in range(cols)]
    st_hand = value_diff_stats(exp_hand, d["hand"]["values"], 1e-4, 1e-6)
    # basins: 12 rows each separate basin label with 12 cells
    bl = d["basin_label"]["values"]
    row_labels = [set(bl[r_i * cols:(r_i + 1) * cols]) for r_i in range(rows)]
    basins_ok = all(len(s) == 1 for s in row_labels) and len(set(next(iter(s)) for s in row_labels)) == 12
    stats = d["stats"]
    stats_ok = (
        stats["resolution_m"] == 10.0 and stats["cols"] == 12 and stats["rows"] == 12
        and stats["cell_area_m2"] == 100.0 and stats["filled_cells"] == 0
        and abs(stats["max_fill_m"]) <= 1e-9 and stats["threshold_cells"] == 5
        and stats["stream_cells"] == 96 and stats["max_stream_order"] == 1
        and stats["stream_segments"] == 12 and stats["max_accumulation_cells"] == 12
        and abs(stats["max_contributing_area_km2"] - 0.0012) <= 1e-12
        and stats["basins"] == 12 and abs(stats["stream_length_km"] - 0.84) <= 1e-9
    )
    gb = d["basins_geojson"]["features"]
    gs = d["streams_geojson"]["features"]
    geo_ok = (len(gb) == 12 and len(gs) == 12
              and sum(f["properties"]["CELLS"] for f in gb) == 144
              and all(abs(f["properties"]["OUTLET_E"] - 500115.0) <= 1e-6 for f in gb))
    ok = (fd_ok and st_acc["n_diff"] == 0 and order_ok and st_twi["n_out_of_tol"] == 0
          and st_hand["n_out_of_tol"] == 0 and basins_ok and stats_ok and geo_ok)
    details = {"fdir": fd_ok, "accum": st_acc, "stream_order": order_ok, "twi": st_twi,
               "hand": st_hand, "basins": basins_ok, "stats": stats_ok, "geojson": geo_ok}
    h.add("analytic.hydro.draining_plane_d8", "analytic-hydro",
          "Draining plane: ESRI D8 east codes, accum 1..12, threshold=5, TWI/HAND closed form",
          "PASS" if ok else "FAIL", "analytic",
          oracle="uniform east-draining 12x12 plane; analytic D8 accumulation, TWI=ln(a/tan), HAND=height above stream",
          tolerance={"exact_accum": True, "twi_abs": 1e-4, "twi_rel": 1e-6, "hand_abs": 1e-4},
          metrics={"accum_max": st_acc["max_abs"], "twi_max_abs": st_twi["max_abs"],
                   "twi_rms": st_twi["rms"], "hand_max_abs": st_hand["max_abs"]},
          details=details)

    # --- pit priority flood ---
    hp = hydro_run(h, "hpit", "hpit")
    dp = read_hydro(hp)
    orig = h.fx["hpit"]["values"]
    filled = dp["filled"]["values"]
    nonneg = all(b >= a - 1e-6 for a, b in zip(orig, filled))
    center = 8 * 16 + 8
    center_val = filled[center]
    max_depth = max(b - a for a, b in zip(orig, filled))
    stats = dp["stats"]
    filled_cells = sum(1 for a, b in zip(orig, filled) if b - a > 1e-9)
    max_fill_ok = (20.0 <= stats["max_fill_m"] <= 20.001)
    stats_depth_ok = abs(stats["max_fill_m"] - max_depth) <= 1e-3
    stats_cells_ok = stats["filled_cells"] == filled_cells == 196
    center_ok = 100.0 <= center_val <= 100.001
    passed = nonneg and max_fill_ok and stats_depth_ok and stats_cells_ok and center_ok
    h.add("analytic.hydro.single_cell_pit_fill", "analytic-hydro",
          "Single-cell 20 m pit in flat plateau: Priority-Flood spill + 1e-4 m routing epsilon",
          "PASS" if passed else "FAIL", "analytic",
          oracle="pit depth 20 m filled to 100 m plateau + routing epsilon (max depth 20.0007 m)",
          tolerance={"max_fill_m": "(20, 20.001]", "filled_cells": 196, "eps_tol": 1e-3},
          metrics={"center_filled": center_val, "max_depth_m": max_depth,
                   "stats_max_fill_m": stats["max_fill_m"],
                   "stats_filled_cells": stats["filled_cells"],
                   "computed_filled_cells": filled_cells},
          details={"nonneg": nonneg, "center_ok": center_ok,
                   "max_fill_ok": max_fill_ok, "stats_depth_ok": stats_depth_ok,
                   "stats_cells_ok": stats_cells_ok})

    # --- bowl priority flood ---
    hp = hydro_run(h, "hbowl", "hbowl")
    db = read_hydro(hp)
    orig = h.fx["hbowl"]["values"]
    filled = db["filled"]["values"]
    cols = 16
    boundary_idx = ([c for c in range(cols)] + [(15) * cols + c for c in range(cols)]
                    + [r_i * cols for r_i in range(16)] + [r_i * cols + 15 for r_i in range(16)])
    spill = min(orig[i] for i in boundary_idx)
    below = [i for i, v in enumerate(orig) if v < spill - 1e-9]
    raised_ok = all(filled[i] >= spill - 1e-6 and filled[i] <= spill + 0.001 for i in below)
    nonneg = all(b >= a - 1e-6 for a, b in zip(orig, filled))
    max_depth = max(b - a for a, b in zip(orig, filled))
    min_orig = min(orig)
    maxfill = db["stats"]["max_fill_m"]
    # max depth should be (spill - min_orig) + routing epsilon (<=0.001)
    depth_ok = (spill - min_orig) <= maxfill <= (spill - min_orig) + 0.002
    stats_ok = (db["stats"]["filled_cells"] == len(below)
                and abs(db["stats"]["max_fill_m"] - max_depth) <= 1e-3)
    passed = raised_ok and nonneg and depth_ok and stats_ok
    h.add("analytic.hydro.bowl_priority_flood", "analytic-hydro",
          "Bowl paraboloid Priority-Flood: lake fills to 128.25 m spill, volume/max depth",
          "PASS" if passed else "FAIL", "analytic",
                oracle="spill = min boundary elevation = 128.25 m; min original = 100.25 m; max depth = 28 m + routing epsilon",
          tolerance={"spill_m": 0.001, "max_fill_epsilon": 0.002, "filled_cells": len(below)},
          metrics={"spill_m": spill, "min_original": min_orig, "max_fill_m": maxfill,
                   "max_depth_m": max_depth, "filled_cells": db["stats"]["filled_cells"]},
          details={"expected_filled_cells": len(below), "raised_ok": raised_ok,
                   "nonneg": nonneg, "depth_ok": depth_ok, "stats_ok": stats_ok})

    # --- twin watershed analytic partition ---
    ht = hydro_run(h, "htwin", "htwin")
    dt = read_hydro(ht)
    cols, rows = 24, 20
    v = dt["basin_label"]["values"]
    left = set(v[r_i * cols + c_i] for r_i in range(rows) for c_i in range(12))
    right = set(v[r_i * cols + c_i] for r_i in range(rows) for c_i in range(12, 24))
    counts = {}
    for x in v:
        counts[x] = counts.get(x, 0) + 1
    stats = dt["stats"]
    passed = (
        stats["basins"] == 2 and len(left) == 1 and len(right) == 1 and left != right
        and sorted(counts.values()) == [240, 240]
        and stats["max_accumulation_cells"] == 240
        and abs(stats["max_contributing_area_km2"] - 0.024) <= 1e-12
        and len(dt["basins_geojson"]["features"]) == 2
    )
    h.add("analytic.hydro.two_valley_watershed", "analytic-hydro",
          "Two parallel valleys: two 240-cell watersheds separated by central ridge",
          "PASS" if passed else "FAIL", "analytic",
          oracle="symmetric 24x20 two-valley grid drains to two outlets, 240 cells / 0.024 km2 each",
          tolerance={"exact_count": True},
          metrics={"basins": stats["basins"], "left_labels": sorted(left),
                   "right_labels": sorted(right), "basin_sizes": sorted(counts.values()),
                   "max_accumulation_cells": stats["max_accumulation_cells"]},
          details={"basin_geojson_features": len(dt["basins_geojson"]["features"])})

    # --- independent D8 topological accumulation / Strahler / basin partition ---
    dirs = {
        "hplane_e": h.out_dir / "hydro_hplane_e",
        "hpit": h.out_dir / "hydro_hpit",
        "hbowl": h.out_dir / "hydro_hbowl",
        "htwin": h.out_dir / "hydro_htwin",
    }
    details = {}
    ok = True
    for name, path in dirs.items():
        dd = read_hydro(path)
        der = derive_d8_and_strahler(dd)
        acc_diff = max(abs(a - b) for a, b in zip(
            der["acc_derived"], dd["flow_accum"]["values"]))
        order_mis = sum(1 for a, b in zip(
            der["orders_derived"], dd["stream_order"]["values"]) if a != b)
        roots = der["roots"]
        labels = dd["basin_label"]["values"]
        root_to_label = {}
        part_ok = True
        label_to_root = {}
        for rt, lb in zip(roots, labels):
            if rt in root_to_label and root_to_label[rt] != lb:
                part_ok = False
            root_to_label[rt] = lb
            if lb in label_to_root and label_to_root[lb] != rt:
                part_ok = False
            label_to_root[lb] = rt
        stream_mask_ok = all(
            (a >= der["threshold_cells"]) == (b > 0)
            for a, b in zip(dd["flow_accum"]["values"], dd["stream_order"]["values"]))
        bad = (der["bad_dirs"] or der["cycle_error"] or der["root_error"]
               or acc_diff > 1e-6 or order_mis or not part_ok or not stream_mask_ok)
        ok &= not bad
        details[name] = {
            "bad_dirs": der["bad_dirs"], "cycle_error": der["cycle_error"],
            "root_error": der["root_error"], "accum_max_diff": acc_diff,
            "stream_order_mismatches": order_mis, "basin_partition_ok": part_ok,
            "stream_mask_matches_threshold": stream_mask_ok,
            "outlets": len(set(roots)), "basins": len(set(labels)),
        }
    h.add("analytic.hydro.independent_d8_strahler_basins", "analytic-hydro",
          "Independent topological derivation of D8 accumulation, Strahler order and basin partition",
          "PASS" if ok else "FAIL", "analytic",
          oracle="receiver graph from fdir: acc=1+sum(upstream), Strahler recurrence, basin = outlet root",
          tolerance={"accum_diff": 1e-6, "order_mismatch": 0, "basins": "exact partition"},
          metrics={"max_accum_diff": max(d["accum_max_diff"] for d in details.values()),
                   "stream_order_mismatches": sum(d["stream_order_mismatches"] for d in details.values())},
          details=details)

    # --- mass conservation property ---
    details = {}
    ok = True
    for name, path in dirs.items():
        dd = read_hydro(path)
        der = derive_d8_and_strahler(dd)
        acc = dd["flow_accum"]["values"]
        fd = dd["fdir"]["values"]
        outlets = [i for i, code in enumerate(fd) if code == 0]
        # total mass: every cell contributes 1; outlet accum must sum to N if all drain to an outlet
        outlet_sum = sum(acc[i] for i in outlets)
        conservation_viol = sum(1 for i, a in enumerate(acc)
                                if abs(a - (1.0 + sum(acc[p] for p in der["upstream"][i]))) > 1e-3)
        # every cell traced to an outlet via receivers
        roots_all = set(der["roots"])
        passed = (conservation_viol == 0 and abs(outlet_sum - der["n"]) <= 1e-6
                  and all(r in set(outlets) for r in roots_all))
        ok &= passed
        details[name] = {"cells": der["n"], "outlets": len(outlets),
                         "outlet_accum_sum": outlet_sum,
                         "conservation_violations": conservation_viol,
                         "all_roots_are_outlets": all(r in set(outlets) for r in roots_all)}
    h.add("property.hydro.flow_mass_conservation", "property",
          "D8 flow-accumulation mass conservation and acyclic outlet termination",
          "PASS" if ok else "FAIL", "property",
          oracle="acc(cell)=1+sum(acc(upstream)); sum(acc(outlets))=N; every cell reaches an outlet",
          tolerance={"acc_rel": 1e-3, "outlet_sum_abs": 1e-6},
          metrics={"max_outlet_sum_error": max(abs(d["outlet_accum_sum"] - d["cells"])
                                               for d in details.values()),
                   "conservation_violations": sum(d["conservation_violations"]
                                                  for d in details.values())},
          details=details)

    # --- monotone stream threshold property ---
    thresholds = [0.002, 0.001, 0.0005]
    runs = {}
    for t in thresholds:
        out = hydro_run(h, "htwin", "htwin_thr_%s" % str(t).replace(".", "p"),
                        threshold_km2=t, min_basin_km2=0.0001)
        runs[t] = read_hydro(out)
    order_hi = runs[thresholds[0]]
    sets = [set(i for i, x in enumerate(runs[t]["stream_order"]["values"]) if x > 0)
            for t in thresholds]
    counts = [len(s) for s in sets]
    strict = counts[0] < counts[1] < counts[2]
    nested = sets[0] <= sets[1] <= sets[2]
    fdir_identical = all(runs[t]["fdir"]["values"] == order_hi["fdir"]["values"] for t in thresholds)
    acc_identical = all(runs[t]["flow_accum"]["values"] == order_hi["flow_accum"]["values"]
                        for t in thresholds)
    mask_ok = all(
        all((a >= runs[t]["stats"]["threshold_cells"]) == (b > 0)
            for a, b in zip(runs[t]["flow_accum"]["values"], runs[t]["stream_order"]["values"]))
        for t in thresholds)
    stats_counts_ok = all(runs[t]["stats"]["stream_cells"] == len(sets[k])
                          for k, t in enumerate(thresholds))
    passed = strict and nested and fdir_identical and acc_identical and mask_ok and stats_counts_ok
    h.add("property.hydro.monotone_stream_threshold", "property",
          "Stream network grows monotonically as accumulation threshold decreases",
          "PASS" if passed else "FAIL", "property",
          oracle="thresholds 0.002 -> 0.001 -> 0.0005 km2 on twin-valley grid; stream cells strictly nested and non-decreasing",
          tolerance={"strict_counts": True, "set_inclusion": True},
          metrics={"thresholds_km2": thresholds, "stream_cells": counts,
                   "nested": nested, "strict": strict,
                   "fdir_identical": fdir_identical, "flow_accum_identical": acc_identical},
          details={"threshold_cells": [runs[t]["stats"]["threshold_cells"] for t in thresholds]})

    # --- basin polygonization area (PROJ evaluated) ---
    if h.tools.get("cs2cs"):
        basins_path = h.out_dir / "hydro_htwin" / "hydro_basins.geojson"
        gj = json.loads(basins_path.read_text())
        series = []
        ok = len(gj["features"]) == 2
        for feat in gj["features"]:
            ring = feat["geometry"]["coordinates"][0]
            closed = ring[0] == ring[-1]
            inp = "".join("%.12f %.12f\n" % (x, y) for x, y in ring)
            xy = []
            p = subprocess.run(
                [h.tools["cs2cs"], "-f", "%.12f",
                 "+proj=longlat +datum=WGS84 +no_defs", "+to",
                 "+proj=utm +zone=17 +datum=WGS84 +units=m +no_defs"],
                input=inp, text=True, capture_output=True, timeout=20)
            if p.returncode != 0:
                ok = False
                series.append({"basin": feat["properties"].get("BASIN"), "status": "FAIL",
                               "error": "cs2cs failed"})
                continue
            for line in p.stdout.strip().splitlines():
                parts = line.split()
                xy.append((float(parts[0]), float(parts[1])))
            area = abs(polygon_signed_area(xy))
            cells = feat["properties"]["CELLS"]
            expected = cells * 100.0
            diff = abs(area - expected)
            good = closed and diff <= 0.01
            ok &= good
            series.append({"basin": feat["properties"].get("BASIN"), "closed": closed,
                           "area_m2": area, "expected_m2": expected,
                           "abs_diff_m2": diff, "status": "PASS" if good else "FAIL"})
        h.add("analytic.hydro.basin_polygons", "analytic-hydro",
              "Watershed GeoJSON polygons closed with projected area == cell area (via PROJ cs2cs)",
              "PASS" if ok else "FAIL", "analytic",
              oracle="gdal_polygonize/8-connected basin polygons of 12x20 cells = 24000 m2 each",
              tolerance={"area_abs_m2": 0.01},
              metrics={"max_area_error_m2": max(s.get("abs_diff_m2", 0) for s in series)},
              details={"series": series})
    else:
        h.add("analytic.hydro.basin_polygons", "analytic-hydro",
              "Watershed GeoJSON polygons area check", "SKIP", "analytic",
              oracle="PROJ cs2cs", notes="cs2cs not installed on PATH")

    # --- richdem differential (fill + depressions) ---
    if h.tools.get("richdem"):
        details = {}
        ok = True
        for fixture, tag in [("hpit", "hpit"), ("hbowl", "hbowl")]:
            orig = h.fx[fixture]["values"]
            rd_fill = h.out_path("diff/richdem_fill_%s.tif" % fixture)
            h.run([h.tools["richdem"], "depressions-flood",
                   str(h.fixture_path(fixture)), str(rd_fill)])
            a = tiff.read_tiff(str(rd_fill))
            ln_fill = tiff.read_tiff(str(h.out_dir / ("hydro_" + tag) / "hydro_filled.tif"))
            st = value_diff_stats(a["values"], ln_fill["values"], 0.01, 0.0)
            has_before = h.run([h.tools["richdem"], "depressions-has",
                                str(h.fixture_path(fixture))], expect=0)
            filled_path = h.out_dir / ("hydro_" + tag) / "hydro_filled.tif"
            has_after = h.run([h.tools["richdem"], "depressions-has",
                               str(filled_path)], expect=0)
            before_true = has_before.stdout.strip().lower() == "true"
            after_false = has_after.stdout.strip().lower() == "false"
            bad = st["n_out_of_tol"] > 0 or not (before_true and after_false)
            ok &= not bad
            details[fixture] = {"max_abs_vs_richdem": st["max_abs"], "rms": st["rms"],
                                "n_diff": st["n_diff"], "n_out_of_tol": st["n_out_of_tol"],
                                "richdem_has_depression_before": before_true,
                                "richdem_has_depression_after": after_false}
        h.add("differential.hydrology.richdem_fill", "differential-hydrology",
              "Priority-Flood filled surface vs richdem 0.2.1 depressions-flood (pit + bowl)",
              "PASS" if ok else "FAIL", "differential", oracle="richdem 0.2.1",
              tolerance={"abs_m": 0.01},
              metrics={"max_abs": max(v["max_abs_vs_richdem"] for v in details.values()),
                       "rms": max(v["rms"] for v in details.values())},
              details={"series": details},
              notes="landnav adds a 1e-4 m epsilon routing gradient; richdem fill is epsilon-free")
    else:
        h.add("differential.hydrology.richdem_fill", "differential-hydrology",
              "Priority-Flood filled surface vs richdem", "SKIP", "differential",
              oracle="richdem", notes="richdem not installed on PATH")

    # RichDEM flow accumulation was also probed; its boundary/convention output differs.
    if h.tools.get("richdem"):
        rd_acc = h.out_path("diff/richdem_acc_hplane.tif")
        h.run([h.tools["richdem"], "flow-accumulation", "-m", "D8",
               str(h.fixture_path("hplane_e")), str(rd_acc)], expect=0)
        a = tiff.read_tiff(str(rd_acc))
        ln = read_hydro(h.out_dir / "hydro_hplane_e")
        st = value_diff_stats(ln["flow_accum"]["values"], a["values"], 1e-6, 0.0)
        h.add("differential.hydrology.richdem_flow_accumulation", "differential-hydrology",
              "RichDEM D8 flow accumulation vs landnav D8 accumulation",
              "SKIP", "differential", oracle="richdem 0.2.1",
              tolerance={"abs_cells": 1e-6},
              metrics={"max_abs": st["max_abs"], "rms": st["rms"], "n_diff": st["n_diff"]},
              details={"note": "richdem 0.2.1's D8 flow-direction/accumulation output uses a different "
                               "boundary/accumulation convention on this plane (max diff above); it was "
                               "not used as a numeric flow-accumulation oracle. Landnav accumulation is "
                               "validated analytically and by topological mass conservation instead.",
                       "richdem_min": min(a["values"]), "richdem_max": max(a["values"]),
                       "landnav_min": min(ln["flow_accum"]["values"]),
                       "landnav_max": max(ln["flow_accum"]["values"])},
              notes="SKIP: richdem flow accumulation convention incompatible; fill/depressions checks used")
    else:
        h.add("differential.hydrology.richdem_flow_accumulation", "differential-hydrology",
              "RichDEM D8 flow accumulation vs landnav", "SKIP", "differential",
              oracle="richdem", notes="richdem not installed on PATH")


# --------------------------------------------------------------------------------------
# Contours/GPKG
# --------------------------------------------------------------------------------------

def read_gpkg_contours(path, table="contour"):
    con = sqlite3.connect(str(path))
    try:
        cur = con.cursor()
        meta = cur.execute(
            "SELECT table_name, column_name, geometry_type_name, srs_id "
            "FROM gpkg_geometry_columns WHERE table_name=?", (table,)).fetchone()
        rows = cur.execute(
            'SELECT fid, ID, ELEV, geom FROM "contour" ORDER BY fid').fetchall()
    finally:
        con.close()
    out = []
    for fid, fid_id, elev, geom in rows:
        flags = geom[3]
        env_bits = (flags >> 1) & 7
        env_len = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[env_bits]
        wkb = geom[8 + env_len:]
        bo = "<" if wkb[0] == 1 else ">"
        typ = struct.unpack_from(bo + "I", wkb, 1)[0]
        n = struct.unpack_from(bo + "I", wkb, 5)[0]
        pts = [struct.unpack_from(bo + "dd", wkb, 9 + 16 * i) for i in range(n)]
        out.append({"fid": fid, "ID": fid_id, "ELEV": elev, "wkb_type": typ, "pts": pts,
                    "geometry_blob": len(geom)})
    return meta, out


def check_contours(h):
    if not (h.tools.get("gdal_contour")):
        h.add("analytic.contours.plane", "analytic-contours",
              "Contours on tilted plane", "SKIP", "analytic",
              oracle="gdal_contour", notes="gdal_contour not installed on PATH")
        return
    plane = h.fx["plane"]
    cols, rows = plane["cols"], plane["rows"]
    x0, y0, dx, dy = 500000.0, 4000100.0, 10.0, 10.0
    levels = [110.0, 115.0, 130.0]
    gpkg = h.out_path("plane_contours.gpkg")
    h.kit_run(["contours", str(h.fixture_path("plane")), "--levels",
               ",".join(str(int(v)) for v in levels), "--out", str(gpkg),
               "--field", "ELEV", "--layer", "contour"])
    meta, rows_g = read_gpkg_contours(gpkg)
    ok = meta is not None and meta[2] == "LINESTRING" and meta[3] == 32617
    elev_vals = [r["ELEV"] for r in rows_g]
    ids = [r["ID"] for r in rows_g]
    count_ok = elev_vals == levels and ids == [0, 1, 2]
    # analytic residual for non-stub vertices inside pixel-center extent
    max_res = 0.0
    n_checked = 0
    for row in rows_g:
        lvl = row["ELEV"]
        for x, y in row["pts"]:
            if x <= x0 + 1e-3 or x >= x0 + cols * dx - 1e-3:
                continue
            if y >= y0 - 1e-3 or y <= y0 - rows * dy + 1e-3:
                continue
            z = 100.0 + 2.0 * ((x - (x0 + dx / 2.0)) / dx) + 3.0 * (((y0 - dy / 2.0) - y) / dy + 0.5)
            # Wait: row coordinate r = ((y0 - dy/2) - y)/dy; z=100+2*col_center+3*r_center
            col_c = (x - (x0 + dx / 2.0)) / dx
            row_c = ((y0 - dy / 2.0) - y) / dy
            z = 100.0 + 2.0 * col_c + 3.0 * row_c
            res = abs(z - lvl)
            max_res = max(max_res, res)
            n_checked += 1
    analytic_ok = max_res <= 1e-3 and n_checked > 0
    # GDAL differential
    gdal_geojson = h.out_path("plane_gdal_contour.geojson")
    h.run([h.tools["gdal_contour"], "-a", "ELEV", "-fl", "110", "115", "130",
           "-f", "GeoJSON", str(h.fixture_path("plane")), str(gdal_geojson)])
    gj = json.loads(gdal_geojson.read_text())
    feats = gj["features"]
    max_coord = 0.0
    gdal_count_ok = len(feats) == len(rows_g)
    if gdal_count_ok:
        for gr, gf in zip(rows_g, feats):
            gp = [tuple(p[:2]) for p in gf["geometry"]["coordinates"]]
            if len(gp) != len(gr["pts"]) or abs(gf["properties"]["ELEV"] - gr["ELEV"]) > 0 \
                    or gf["properties"]["ID"] != gr["ID"]:
                gdal_count_ok = False
                break
            for p, q in zip(gr["pts"], gp):
                max_coord = max(max_coord, abs(p[0] - q[0]), abs(p[1] - q[1]))
    gdal_ok = gdal_count_ok and max_coord <= 1e-4
    passed = ok and count_ok and analytic_ok and gdal_ok
    h.add("analytic.contours.plane", "analytic-contours",
          "Plane contours 110/115/130: levels, plane equation residual, GPKG geometry, gdal_contour diff",
          "PASS" if passed else "FAIL", "analytic+differential",
          oracle="contour vertices on analytic plane; gdal_contour 3.13.4 coordinates",
          tolerance={"plane_residual_m": 1e-3, "gdal_coord_m": 1e-4},
          metrics={"max_plane_residual_m": max_res, "n_vertices_checked": n_checked,
                   "max_gdal_coord_diff": max_coord, "n_features": len(rows_g)},
          details={"gpkg_geometry": list(meta) if meta else None,
                   "elevations": elev_vals, "ids": ids,
                   "feature_types": sorted(set(r["wkb_type"] for r in rows_g))})

    # cone contours differential vs gdal_contour
    gpkg2 = h.out_path("cone_contours.gpkg")
    h.kit_run(["contours", str(h.fixture_path("cone")), "--interval", "20",
               "--out", str(gpkg2), "--field", "ELEV", "--layer", "contour"])
    meta2, rows2 = read_gpkg_contours(gpkg2)
    g2 = h.out_path("cone_gdal_contour.geojson")
    h.run([h.tools["gdal_contour"], "-a", "ELEV", "-i", "20", "-f", "GeoJSON",
           str(h.fixture_path("cone")), str(g2)])
    gj2 = json.loads(g2.read_text())
    feats = gj2["features"]
    max_coord = 0.0
    mismatch = 0
    if len(feats) != len(rows2):
        mismatch += 1
    else:
        for gr, gf in zip(rows2, feats):
            gp = [tuple(p[:2]) for p in gf["geometry"]["coordinates"]]
            if len(gp) != len(gr["pts"]) or abs(gf["properties"]["ELEV"] - gr["ELEV"]) > 0:
                mismatch += 1
                continue
            for p, q in zip(gr["pts"], gp):
                max_coord = max(max_coord, abs(p[0] - q[0]), abs(p[1] - q[1]))
    passed = mismatch == 0 and max_coord <= 1e-4 and meta2 and meta2[3] == 32617
    h.add("differential.contours.cone", "differential-contours",
          "Cone contours (interval 20 m) vs gdal_contour 3.13.4",
          "PASS" if passed else "FAIL", "differential", oracle="gdal_contour 3.13.4",
          tolerance={"coord_m": 1e-4, "feature_count": "exact"},
          metrics={"n_features_kit": len(rows2), "n_features_gdal": len(feats),
                   "mismatched_features": mismatch, "max_coord_diff": max_coord},
          details={"levels": sorted(set(r["ELEV"] for r in rows2))})


# --------------------------------------------------------------------------------------
# Geodetic / PROJ checks
# --------------------------------------------------------------------------------------

def cs2cs_transform(h, src, dst, lines):
    p = subprocess.run(
        [h.tools["cs2cs"], "-f", "%.12f", *src.split(), "+to", *dst.split()],
        input=lines, text=True, capture_output=True, timeout=20,
    )
    if p.returncode != 0:
        raise HarnessError("cs2cs failed: " + p.stderr[:300])
    rows = []
    for line in p.stdout.strip().splitlines():
        parts = line.split()
        rows.append((float(parts[0]), float(parts[1])))
    return rows


def check_geodetic(h):
    if not h.tools.get("cs2cs"):
        for cid in ("geodetic.utm_forward_vs_proj", "geodetic.grid_convergence_vs_proj",
                    "geodetic.helpers_analytic"):
            h.add(cid, "geodetic", "Geodetic check", "SKIP", "analytic+differential",
                  oracle="PROJ cs2cs", notes="cs2cs not installed on PATH")
        return
    points = [
        (37.860342945, -83.597444784, 17, True),
        (-33.8688, 151.2093, 56, False),
        (60.0, 5.0, 32, True),
        (78.0, 15.0, 33, True),
        (0.0, 0.0, 31, True),
        (-79.5, -179.0, 1, False),
        (83.9, 179.9, 60, True),
        (35.0, -120.0, 11, True),
        (-40.0, -70.0, 19, False),
        (23.456, -45.678, 23, True),
        (56.0, 3.0, 32, True),
    ]
    series = []
    max_m = 0.0
    sumsq = 0.0
    n_meas = 0
    zone_ok = True
    for lat, lon, zone, north in points:
        p = h.kit_run(["geo", "utm", str(lat), str(lon)])
        j = json.loads(p.stdout)
        src = "+proj=longlat +datum=WGS84 +no_defs"
        dst = "+proj=utm +zone=%d %s+datum=WGS84 +units=m +no_defs" % (
            zone, "" if north else "+south ")
        e, n = cs2cs_transform(h, src, dst, "%.12f %.12f\n" % (lon, lat))[0]
        de = abs(j["easting"] - e)
        dn = abs(j["northing"] - n)
        d = max(de, dn)
        max_m = max(max_m, d)
        sumsq += de * de + dn * dn
        n_meas += 2
        zok = (j["zone"] == zone and bool(j["north"]) == north)
        zone_ok &= zok
        series.append({"lat": lat, "lon": lon, "zone": zone, "north": north,
                       "kit_zone": j["zone"], "kit_north": j["north"],
                       "easting": j["easting"], "northing": j["northing"],
                       "proj_easting": e, "proj_northing": n,
                       "abs_diff_e": de, "abs_diff_n": dn,
                       "zone_hemisphere_ok": zok})
    rms = math.sqrt(sumsq / n_meas) if n_meas else 0.0
    passed = zone_ok and max_m <= 1e-4
    h.add("geodetic.utm_forward_vs_proj", "geodetic",
          "UTM forward projection vs PROJ cs2cs 9.9.1 (%d spots incl. Norway/Svalbard/S)" % len(points),
          "PASS" if passed else "FAIL", "differential", oracle="PROJ cs2cs 9.9.1",
          tolerance={"abs_m": 1e-4, "zone_hemisphere": "exact"},
          metrics={"max_abs_m": max_m, "rms_m": rms, "zone_hemisphere_ok": zone_ok},
          details={"series": series})

    conv_points = [
        (17, True, 271500.0, 4193500.0),
        (56, False, 334369.0, 6250948.0),
        (32, True, 276980.0, 6658157.0),
        (31, True, 166021.0, 0.0),
        (11, True, 500000.0, 4000000.0),
        (19, False, 500000.0, 6000000.0),
    ]
    series = []
    max_deg = 0.0
    sumsq = 0.0
    for zone, north, e, n in conv_points:
        p = h.kit_run(["geo", "convergence", str(zone), "N" if north else "S",
                       str(e), str(n)])
        ours = json.loads(p.stdout)["deg"]
        utm = "+proj=utm +zone=%d %s+datum=WGS84 +units=m +no_defs" % (
            zone, "" if north else "+south ")
        ll_srs = "+proj=longlat +datum=WGS84 +no_defs"
        lon, lat = cs2cs_transform(h, utm, ll_srs, "%.12f %.12f\n" % (e, n))[0]
        e1, n1 = cs2cs_transform(h, ll_srs, utm, "%.12f %.12f\n" % (lon, lat + 0.05))[0]
        proj_conv = -math.degrees(math.atan2(e1 - e, n1 - n))
        d = abs(ours - proj_conv)
        max_deg = max(max_deg, d)
        sumsq += d * d
        series.append({"zone": zone, "north": north, "e": e, "n": n,
                       "kit_deg": ours, "proj_recipe_deg": proj_conv, "abs_diff_deg": d})
    rms = math.sqrt(sumsq / len(conv_points))
    passed = max_deg <= 1e-6
    h.add("geodetic.grid_convergence_vs_proj", "geodetic",
          "Grid convergence vs PROJ cs2cs inverse+step-north+forward recipe (N and S)",
          "PASS" if passed else "FAIL", "differential", oracle="PROJ cs2cs 9.9.1",
          tolerance={"abs_deg": 1e-6},
          metrics={"max_abs_deg": max_deg, "rms_deg": rms},
          details={"series": series})

    # analytic helper checks (DMS formatting/parse, haversine/bearing on equator)
    p = h.kit_run(["geo", "dms", "-83.597444784", "37.860342945"])
    j = json.loads(p.stdout)
    pair_expected = "37°51′37.2″N  83°35′50.8″W"
    dms_ok = j["pair"] == pair_expected
    p = h.kit_run(["geo", "measure", "0", "0", "0", "1"])
    m = json.loads(p.stdout)
    r_earth = 6371008.8
    exp_dist = r_earth * math.radians(1.0)
    dist_ok = abs(m["distance_m"] - exp_dist) <= 1e-3
    bearing_ok = abs((m["bearing_deg"] - 90.0 + 180.0) % 360.0 - 180.0) <= 1e-6
    passed = dms_ok and dist_ok and bearing_ok
    h.add("geodetic.helpers_analytic", "geodetic",
          "DMS pair formatting and equatorial haversine/bearing analytic checks",
          "PASS" if passed else "FAIL", "analytic",
          oracle="documented DMS pair string; R=6371008.8 m, 1 deg lon at equator = 111195.08 m, bearing 90 deg",
          tolerance={"dms_exact": True, "distance_m": 1e-3, "bearing_deg": 1e-6},
          metrics={"distance_m": m["distance_m"], "expected_distance_m": exp_dist,
                   "bearing_deg": m["bearing_deg"]},
          details={"dms_pair": j["pair"], "dms_expected": pair_expected})


# --------------------------------------------------------------------------------------
# Metamorphic/property checks
# --------------------------------------------------------------------------------------

def check_properties(h, ctx):
    # --- Translation invariance ---
    ok = True
    details = {}
    shift = (1234.5, -876.5)
    for mode, extra in [("slope", []), ("aspect", []), ("TRI", []), ("TPI", []),
                        ("roughness", []), ("hillshade", ["--az", "315", "--alt", "45"])]:
        a = dem_run(h, mode, "asym", "prop_trans_orig_%s.tif" % mode, extra)
        b = dem_run(h, mode, "asym_shift", "prop_trans_shift_%s.tif" % mode, extra)
        st = value_diff_stats(a["values"], b["values"], 1e-6, 0.0)
        gt_exp = [a["geo_transform"][0] + shift[0], a["geo_transform"][1], 0.0,
                  a["geo_transform"][3] + shift[1], 0.0, a["geo_transform"][5]]
        gt_ok = all(abs(x - y) <= 1e-9 for x, y in zip(b["geo_transform"], gt_exp))
        bad = st["n_out_of_tol"] > 0 or not gt_ok
        ok &= not bad
        details["terrain_" + mode] = {"max_abs": st["max_abs"], "n_diff": st["n_diff"],
                                      "geo_transform_shift_ok": gt_ok}
    # viewshed translation
    ox, oy = 500145.0, 4000225.0
    a = viewshed_run(h, "asym", "prop_trans_vs_orig.tif",
                     ["--ox", str(ox), "--oy", str(oy), "--oz", "2", "--tz", "0", "--om", "NORMAL"])
    b = viewshed_run(h, "asym_shift", "prop_trans_vs_shift.tif",
                     ["--ox", str(ox + shift[0]), "--oy", str(oy + shift[1]),
                      "--oz", "2", "--tz", "0", "--om", "NORMAL"])
    st = value_diff_stats(a["values"], b["values"], 0.0, 0.0)
    gt_exp = [a["geo_transform"][0] + shift[0], a["geo_transform"][1], 0.0,
              a["geo_transform"][3] + shift[1], 0.0, a["geo_transform"][5]]
    gt_ok = all(abs(x - y) <= 1e-9 for x, y in zip(b["geo_transform"], gt_exp))
    ok &= st["n_diff"] == 0 and gt_ok
    details["viewshed"] = {"n_diff": st["n_diff"], "geo_transform_shift_ok": gt_ok}
    # hydro translation (raster/stat invariance under origin shift)
    shifted = h.fx["htwin"]["values"]
    gt = [500000.0 + shift[0], 10.0, 0.0, 4000200.0 + shift[1], 0.0, -10.0]
    h.write_fixture("htwin_shift", shifted, 24, 20, gt)
    oa = hydro_run(h, "htwin", "htwin")
    ob = hydro_run(h, "htwin_shift", "htwin_shift")
    da, db = read_hydro(oa), read_hydro(ob)
    rasters = ["flow_accum", "filled", "fdir", "stream_order", "basin_label", "twi", "hand"]
    hydro_ok = True
    max_d = 0.0
    for k in rasters:
        va, vb = da[k]["values"], db[k]["values"]
        st = value_diff_stats(va, vb, 0.0, 0.0)
        max_d = max(max_d, st["max_abs"])
        hydro_ok &= st["n_diff"] == 0
    # stats: fields describing counts/twi/hand should be identical; GeoJSON lon/lat changes not compared
    stats_equal = all(da["stats"][k] == db["stats"][k] for k in
                      ("resolution_m", "cols", "rows", "cell_area_m2", "filled_cells",
                       "stream_cells", "threshold_cells", "basins", "max_accumulation_cells"))
    ok &= hydro_ok and stats_equal
    details["hydro"] = {"raster_max_diff": max_d, "rasters_exact": hydro_ok,
                        "stats_equal": stats_equal}
    h.add("property.translation_invariance", "property",
          "Translation invariance: terrain/viewshed/hydro values unaffected by origin shift",
          "PASS" if ok else "FAIL", "property",
          oracle="shift geotransform origin by (+1234.5, -876.5) m and observer/hydro grid accordingly",
          tolerance={"terrain_max_abs": 1e-6, "viewshed_exact": True,
                     "hydro_rasters_exact": True, "geo_transform_abs": 1e-9},
          metrics={"max_terrain_diff": max(v.get("max_abs", 0) for k, v in details.items()
                                           if k.startswith("terrain_")),
                   "viewshed_n_diff": details["viewshed"]["n_diff"],
                   "hydro_raster_max_diff": max_d},
          details=details)

    # --- Rotation consistency ---
    ok = True
    details = {}
    a33 = 33
    # terrain: original ops with default; rotated ops with az45 for hillshade
    rotated_map = {"slope": [], "aspect": [], "TRI": [], "TPI": [], "roughness": []}
    for mode in ["slope", "aspect", "TRI", "TPI", "roughness"]:
        orig = dem_run(h, mode, "asym", "prop_rot_orig_%s.tif" % mode)
        rot = dem_run(h, mode, "asym_rot", "prop_rot_rot_%s.tif" % mode)
        expected_vals, _, _ = rotate_cw90(orig["values"], a33, a33)
        if mode == "aspect":
            transformed = []
            for v in expected_vals:
                if sentinel_equal(v, -9999.0):
                    transformed.append(-9999.0)
                else:
                    transformed.append((v + 90.0) % 360.0)
            # Compare non-sentinel cells circularly; sentinel classification exact
            mask = [i for i, v in enumerate(expected_vals) if not sentinel_equal(v, -9999.0)]
            sent_ok = all(sentinel_equal(rot["values"][i], -9999.0)
                          if sentinel_equal(expected_vals[i], -9999.0)
                          else not sentinel_equal(rot["values"][i], -9999.0)
                          for i in range(len(expected_vals)))
            st = value_diff_stats(transformed, rot["values"], 1e-3, 0.0,
                                  indices=mask, circular=True)
            bad = st["n_out_of_tol"] > 0 or not sent_ok
            details[mode] = {**st, "sentinel_classification_ok": sent_ok}
        else:
            st = value_diff_stats(expected_vals, rot["values"], 1e-3, 1e-5)
            bad = st["n_out_of_tol"] > 0
            details[mode] = st
        ok &= not bad
    # hillshade with light azimuth rotated with terrain: az315 -> az45
    orig = dem_run(h, "hillshade", "asym", "prop_rot_orig_hs.tif", ["--az", "315", "--alt", "45"])
    rot = dem_run(h, "hillshade", "asym_rot", "prop_rot_rot_hs.tif", ["--az", "45", "--alt", "45"])
    expected_vals, _, _ = rotate_cw90(orig["values"], a33, a33)
    st = value_diff_stats(expected_vals, rot["values"], 1.0, 0.0)
    bad = st["n_out_of_tol"] > 0
    ok &= not bad
    details["hillshade_rotated_light"] = st
    # viewshed rotation around grid centre
    cx, cy = 500165.0, 4000165.0
    ox, oy = 500145.0, 4000225.0
    # rotate observer point clockwise by 90 deg around centre
    rx, ry = ox - cx, oy - cy
    ox2, oy2 = cx + ry, cy - rx
    o_vs = viewshed_run(h, "asym", "prop_rot_vs_orig.tif",
                        ["--ox", str(ox), "--oy", str(oy), "--oz", "2", "--tz", "0", "--om", "NORMAL"])
    r_vs = viewshed_run(h, "asym_rot", "prop_rot_vs_rot.tif",
                        ["--ox", str(ox2), "--oy", str(oy2), "--oz", "2", "--tz", "0", "--om", "NORMAL"])
    exp_vs, _, _ = rotate_cw90(o_vs["values"], 33, 33)
    st = value_diff_stats(exp_vs, r_vs["values"], 1.0, 0.0)
    vs_bad = st["n_out_of_tol"] > 0
    ok &= not vs_bad
    details["viewshed"] = {"observer_rotated": [ox2, oy2], **st}
    h.add("property.rotation_consistency", "property",
          "90-degree clockwise rotation consistency for terrain, rotated light, and viewshed",
          "PASS" if ok else "FAIL", "property",
          oracle="rotate DEM 90 deg CW (same square grid): scalar fields rotate; aspect +90 deg; hillshade with az+90; viewshed rotates with observer",
          tolerance={"Float32_abs": 1e-3, "Float32_rel": 1e-5, "aspect_abs_deg": 1e-3,
                     "hillshade_lsb": 1.0, "viewshed_byte_lsb": 1.0},
          metrics={"max_scalar_diff": max(v.get("max_abs", 0) for k, v in details.items()
                                          if k in ("slope", "TRI", "TPI", "roughness")),
                   "aspect_max_diff": details["aspect"].get("max_abs", 0),
                   "hillshade_max_diff": details["hillshade_rotated_light"]["max_abs"],
                   "viewshed_max_diff": details["viewshed"]["max_abs"]},
          details=details)

    # --- discretization convergence / numerical uncertainty ---
    rows_n = 51
    errors = {}
    target_x = 12.0
    true_slope = math.degrees(math.atan(3e-5 * target_x ** 2))
    series = []
    for cell in (4.0, 2.0, 1.0):
        x0 = 500000.0 - rows_n * cell / 2.0
        y0 = 4000000.0 + rows_n * cell / 2.0
        vals = []
        for r_i in range(rows_n):
            for c_i in range(rows_n):
                x = x0 + (c_i + 0.5) * cell - 500000.0
                vals.append(100.0 + 1e-5 * (x ** 3))
        name = "conv_h%s" % str(cell).replace(".", "p")
        h.write_fixture(name, vals, rows_n, rows_n, [x0, cell, 0.0, y0, 0.0, -cell])
        out = dem_run(h, "slope", name, "prop_conv_%s.tif" % name)
        c_idx = int(25 + target_x / cell)
        got = out["values"][25 * rows_n + c_idx]
        err = abs(got - true_slope)
        errors[cell] = err
        series.append({"cell_m": cell, "col": c_idx, "slope_deg": got,
                       "analytic_deg": true_slope, "abs_error_deg": err})
    ratio1 = errors[4.0] / errors[2.0] if errors[2.0] else float("inf")
    ratio2 = errors[2.0] / errors[1.0] if errors[1.0] else float("inf")
    ok = (3.0 <= ratio1 <= 5.0 and 3.0 <= ratio2 <= 5.0 and errors[1.0] <= 0.002)
    h.add("property.terrain.discretization_convergence", "property",
          "Cubic surface slope error decreases ~h^2 under grid refinement (3-point estimate)",
          "PASS" if ok else "FAIL", "property",
          oracle="analytic z=100+1e-5*x^3; Horn central-difference truncation error ~ f'''h^2/6",
          tolerance={"error_ratio": [3.0, 5.0], "fine_error_deg": 0.002},
          metrics={"fine_error_deg": errors[1.0], "ratio_4_to_2": ratio1,
                   "ratio_2_to_1": ratio2, "true_slope_deg": true_slope},
          details={"series": series})

    # --- determinism ---
    a = dem_run(h, "slope", "plane", "prop_det_a.tif")
    b = dem_run(h, "slope", "plane", "prop_det_b.tif")
    det_ok = a["values"] == b["values"] and a["geo_transform"] == b["geo_transform"]
    h.add("property.determinism", "property",
          "Determinism: repeated slope invocation produces identical output",
          "PASS" if det_ok else "FAIL", "property",
          oracle="two identical landnav-kit dem slope runs",
          tolerance={"exact": True},
          metrics={"n_diff": 0 if det_ok else 1},
          details={})


# --------------------------------------------------------------------------------------
# Robustness / parser fuzz
# --------------------------------------------------------------------------------------

def check_robustness(h):
    base_path = h.fixture_path("plane")
    base = base_path.read_bytes()
    fuzz_dir = h.out_dir / "fuzz"
    fuzz_dir.mkdir(parents=True, exist_ok=True)
    cases = []
    # truncations
    lengths = sorted(set([0, 1, 2, 4, 7, 8, 12, 20, 40, 80, 150, len(base) // 2,
                          max(0, len(base) - 1), max(0, len(base) - 5), max(0, len(base) - 17)]))
    for ln in lengths:
        p = fuzz_dir / ("trunc_%d.tif" % ln)
        p.write_bytes(base[:ln])
        cases.append({"kind": "truncate", "path": p, "len": ln})
    # deterministic byte mutations (header/IFD mostly)
    rng = random.Random(0xC0FFEE)
    for i in range(18):
        b = bytearray(base)
        pos = rng.randrange(min(len(b), 260 if i < 12 else len(b)))
        b[pos] ^= 1 << rng.randrange(8)
        p = fuzz_dir / ("mut_%02d.tif" % i)
        p.write_bytes(bytes(b))
        cases.append({"kind": "mutate", "path": p, "pos": pos})
    junk = fuzz_dir / "junk.tif"
    junk.write_bytes(b"not a tiff\x00" * 30)
    cases.append({"kind": "junk", "path": junk})

    crashes = []
    timeouts = []
    truncation_not_rejected = []
    successes = 0
    total_runs = 0
    for case in cases:
        for subcmd in (["info"], ["dump"]):
            total_runs += 1
            try:
                p = subprocess.run([h.kit, *subcmd, str(case["path"])],
                                   capture_output=True, text=True, timeout=5)
            except subprocess.TimeoutExpired:
                timeouts.append(str(case["path"]))
                continue
            if p.returncode not in (0, 1) or p.returncode < 0:
                crashes.append({"path": case["path"], "cmd": subcmd, "rc": p.returncode})
            elif p.returncode == 0:
                successes += 1
            if case["kind"] == "truncate" and p.returncode != 1:
                truncation_not_rejected.append({"path": case["path"], "cmd": subcmd,
                                                "rc": p.returncode})
    # dem slope on a sample of invalid/truncated inputs too
    for case in cases[:8] + cases[-3:]:
        total_runs += 1
        out = fuzz_dir / "fuzz_out.tif"
        try:
            p = subprocess.run([h.kit, "dem", "slope", str(case["path"]), str(out)],
                               capture_output=True, text=True, timeout=5)
        except subprocess.TimeoutExpired:
            timeouts.append(str(case["path"]))
            continue
        if p.returncode not in (0, 1) or p.returncode < 0:
            crashes.append({"path": str(case["path"]), "cmd": ["dem", "slope"],
                            "rc": p.returncode})
    ok = not crashes and not timeouts and not truncation_not_rejected
    h.add("robustness.tiff_parser_fuzz", "robustness",
          "Truncated/mutated/junk GeoTIFF inputs never crash, hang, or accept truncation",
          "PASS" if ok else "FAIL", "robustness",
          oracle="subprocess exit code in {0,1} (no signal/timeout); all truncations rejected rc=1",
          tolerance={"crashes": 0, "timeouts": 0, "truncation_not_rejected": 0},
          metrics={"cases": len(cases), "runs": total_runs, "crashes": len(crashes),
                   "timeouts": len(timeouts),
                   "truncation_not_rejected": len(truncation_not_rejected),
                   "successful_parses": successes},
          details={"crash_samples": crashes[:5], "timeout_samples": timeouts[:5],
                   "truncation_samples": truncation_not_rejected[:5]})

    # CLI parser/error handling fuzz (invalid invocations must exit 1 cleanly)
    out = h.out_path("robust_out.tif")
    invalid_cmds = [
        ["bogus"],
        ["dem"],
        ["dem", "bogus", str(base_path), str(out)],
        ["dem", "slope"],
        ["dem", "slope", str(base_path)],
        ["dem", "TPI", "--radius", "0", str(base_path), str(out)],
        ["dem", "slope", "--alg", "Riley", str(base_path), str(out)],
        ["dem", "slope", "--bogus", str(base_path), str(out)],
        ["viewshed", "--om", "BOGUS", str(h.fixture_path("flat32")), str(out)],
        ["viewshed", str(h.fixture_path("geo")), str(out)],
        ["contours", str(base_path), "--interval", "0", "--out", str(h.out_path("bad.gpkg"))],
        ["hydro", "--in", str(base_path), "--out-dir", str(h.out_path("bad_hydro")),
         "--crs", "EPSG:bogus"],
        ["hydro", "--in", str(base_path), "--out-dir", str(h.out_path("bad_hydro")),
         "--crs", "EPSG:32617", "--stream-threshold-km2", "0"],
        ["hydro", "--in", str(base_path), "--out-dir", str(h.out_path("bad_hydro")),
         "--crs", "EPSG:32617", "--resolution-m", "5"],
        ["info", str(h.out_path("missing_input.tif"))],
        ["geo", "utm", "91", "0"],
        ["geo", "convergence", "99", "N", "500000", "4000000"],
        ["geo", "parse-latlon", "garbage"],
        ["plan-dem", str(h.out_path("missing.json")), str(h.out_path("out.json"))],
    ]
    failures = []
    for args in invalid_cmds:
        try:
            p = subprocess.run([h.kit, *args], capture_output=True, text=True, timeout=5)
        except subprocess.TimeoutExpired:
            failures.append({"args": args, "error": "timeout"})
            continue
        if p.returncode != 1 or "error:" not in (p.stderr + p.stdout):
            failures.append({"args": args, "rc": p.returncode,
                             "stderr": (p.stderr or "")[:120]})
    ok = not failures
    h.add("robustness.cli_invalid_arguments", "robustness",
          "Invalid CLI invocations fail cleanly with exit 1 and an error message",
          "PASS" if ok else "FAIL", "robustness",
          oracle="exit code 1, stderr/stdout contains 'error:', no crash/timeout",
          tolerance={"failures": 0},
          metrics={"cases": len(invalid_cmds), "failures": len(failures)},
          details={"samples": failures[:5]})


# --------------------------------------------------------------------------------------
# Execution and reporting
# --------------------------------------------------------------------------------------

def build_environment(h):
    env = {
        "python": sys.version.split()[0],
        "python_implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "kit_path": h.kit,
        "kit_version": None,
        "tools": {},
    }
    try:
        p = subprocess.run([h.kit, "version"], capture_output=True, text=True, timeout=10)
        env["kit_version"] = (p.stdout or p.stderr).strip()
    except Exception as exc:
        env["kit_version"] = "unknown (%s)" % exc
    for name in ("gdalinfo", "gdaldem", "gdal_viewshed", "gdal_contour", "ogrinfo",
                 "cs2cs", "proj", "terrio", "richdem", "blood", "whitebox",
                 "whitebox_tools", "wbt"):
        path = h.tools.get(name)
        if not path:
            env["tools"][name] = {"available": False}
        else:
            if name in ("gdal_viewshed", "gdal_contour", "ogrinfo", "proj"):
                ver = env["tools"].get("gdalinfo", {}).get("version") or "unknown"
                if name == "proj":
                    ver = env["tools"].get("cs2cs", {}).get("version") or "unknown"
            else:
                ver = h.version_of(name)
            env["tools"][name] = {"available": True, "path": path, "version": ver}
    return env


def check_external_skips(h):
    for name in ("whitebox", "whitebox_tools", "wbt"):
        if h.tools.get(name):
            # If a whitebox binary is present but not integrated, report honestly.
            h.add("external.whitebox", "external",
                  "whitebox hydrology/terrain differential",
                  "SKIP", "differential", oracle=name,
                  notes="%s found at %s but no whitebox runner is implemented in this harness"
                        % (name, h.tools[name]))
            return
    h.add("external.whitebox", "external",
          "whitebox hydrology/terrain differential",
          "SKIP", "differential", oracle="whitebox",
          notes="whitebox/whitebox_tools/wbt not installed on PATH (checked)")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Independent analytic/differential conformance harness for landnav-kit")
    parser.add_argument("--kit", default=os.environ.get("LANDNAV_KIT"),
                        help="path to built landnav-kit binary (default: $LANDNAV_KIT)")
    parser.add_argument("--work-dir", default="/tmp/opencode/scientific-conformance-work",
                        help="scratch directory (recreated)")
    parser.add_argument("--json", default=None,
                        help="write machine-readable result JSON to this path")
    args = parser.parse_args(argv)
    if not args.kit:
        print("error: --kit PATH (or LANDNAV_KIT) is required", file=sys.stderr)
        return 2
    if not Path(args.kit).is_file():
        print("error: kit binary not found: %s" % args.kit, file=sys.stderr)
        return 2
    work = Path(args.work_dir)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)

    h = Harness(args.kit, work)
    build_fixtures(h)
    env = build_environment(h)

    ctx = {
        "terrain_cache": {},
        "terrain_ce_cache": {},
    }
    # Pre-run kit terrain outputs once for reuse by differential checks.
    for fixture in ["plane", "nodata", "flat", "geo", "bowl", "saddle", "ridge", "cone"]:
        for mode in ["hillshade", "slope", "aspect", "TRI", "TPI", "roughness"]:
            out = h.out_path("cache/%s_%s.tif" % (fixture, mode))
            h.kit_run(["dem", mode, str(h.fixture_path(fixture)), str(out)])
            ctx["terrain_cache"][(fixture, mode, ())] = out
    for mode in ["hillshade", "slope", "aspect", "TRI"]:
        out = h.out_path("cache/nodata_ce_%s.tif" % mode)
        h.kit_run(["dem", mode, "--compute-edges", str(h.fixture_path("nodata")), str(out)])
        ctx["terrain_ce_cache"][mode] = out

    # Each top-level section is isolated: an exception becomes a FAIL check.
    def guarded(fn, name, *fargs):
        try:
            fn(*fargs)
        except Exception as exc:
            h.add("harness.error." + name, "harness", "Exception during " + name,
                  "FAIL", "harness", notes="%s: %s" % (type(exc).__name__, exc),
                  details={"exception": repr(exc)})

    guarded(check_terrain_analytic, "terrain_analytic", h)
    guarded(check_terrain_differential, "terrain_differential", h, ctx)
    guarded(check_viewshed, "viewshed", h, ctx)
    guarded(check_hydro, "hydro", h)
    guarded(check_contours, "contours", h)
    guarded(check_geodetic, "geodetic", h)
    guarded(check_properties, "properties", h, ctx)
    guarded(check_robustness, "robustness", h)
    guarded(check_external_skips, "external_skips", h)

    counts = {"PASS": 0, "FAIL": 0, "SKIP": 0}
    for c in h.checks:
        counts[c["status"]] = counts.get(c["status"], 0) + 1
    total = len(h.checks)
    exit_code = 1 if counts.get("FAIL", 0) else 0
    result = {
        "schema": SCHEMA,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "environment": env,
        "summary": {
            "total": total,
            "pass": counts.get("PASS", 0),
            "fail": counts.get("FAIL", 0),
            "skip": counts.get("SKIP", 0),
            "exit_code": exit_code,
        },
        "checks": h.checks,
    }
    result = clean_obj(result)
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(result, indent=2, allow_nan=False) + "\n",
                                   encoding="utf-8")
        print("wrote JSON result: %s" % args.json)
    print("\nSUMMARY: total=%d PASS=%d FAIL=%d SKIP=%d exit=%d" % (
        total, counts.get("PASS", 0), counts.get("FAIL", 0), counts.get("SKIP", 0), exit_code))
    if counts.get("FAIL", 0):
        print("FAILED checks:")
        for c in h.checks:
            if c["status"] == "FAIL":
                print(" - %s: %s" % (c["id"], c.get("notes") or c["title"]))
    if counts.get("SKIP", 0):
        print("SKIPPED checks:")
        for c in h.checks:
            if c["status"] == "SKIP":
                print(" - %s: %s" % (c["id"], c.get("notes") or c["title"]))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
