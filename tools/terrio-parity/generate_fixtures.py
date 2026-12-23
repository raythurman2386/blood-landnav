#!/usr/bin/env python3
"""Generate deterministic terrio-parity fixtures for the Blood LandNav packages.

Outputs (all under ./fixtures):
  inputs/    small classic GeoTIFF DEMs (Int16, Float32, projected UTM EPSG:32617)
  expected/  terrio 0.15.0 output GeoTIFFs + JSON dumps + input terrio info metadata
  manifest.json, terrio_commands.log

Python 3 standard library only (plus the installed `terrio` CLI).
Run:  python3 generate_fixtures.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import struct
import subprocess
import sys
from pathlib import Path

TOOL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOL_DIR))
import oracle_tiff as ot  # noqa: E402

DEFAULT_LANDNAV_DATA = Path("/mnt/development/landnav-maps/data")
FIXTURES_DIR = TOOL_DIR / "fixtures"
INPUTS_DIR = FIXTURES_DIR / "inputs"
EXPECTED_DIR = FIXTURES_DIR / "expected"
LOG_PATH = EXPECTED_DIR / "terrio_commands.log"
MANIFEST_PATH = FIXTURES_DIR / "manifest.json"

TERRIO_MIN_VERSION = "0.15.0"
FLOAT32_TOL = {"kind": "float32", "abs": 1e-3, "rel": 1e-5}
EXACT_TOL = {"kind": "exact", "abs": 0.0, "rel": 0.0}


def f32(v):
    """Round a Python float to IEEE-754 binary32 exactly."""
    return struct.unpack("<f", struct.pack("<f", float(v)))[0]


def run_cmd(cmd, log_lines, *, log_stdout=True):
    cmd = [str(c) for c in cmd]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(TOOL_DIR))
    shown = " ".join(shlex_quote(c) for c in cmd)
    log_lines.append(f"$ {shown}")
    if log_stdout and proc.stdout.strip():
        log_lines.append(proc.stdout.rstrip())
    elif proc.stdout.strip():
        try:
            j = json.loads(proc.stdout)
            size = j.get("size")
            band = (j.get("bands") or [{}])[0]
            log_lines.append(f"[ok: size={size} data_type={band.get('data_type')} "
                             f"nodata={band.get('nodata')} epsg={(j.get('crs') or {}).get('epsg')}]")
        except Exception:
            pass
    if proc.stderr.strip():
        log_lines.append("[stderr] " + proc.stderr.rstrip())
    log_lines.append(f"[exit {proc.returncode}]")
    if proc.returncode != 0:
        raise RuntimeError(f"command failed ({proc.returncode}): {shown}\n{proc.stderr}")
    return proc


def shlex_quote(s):
    import shlex
    return shlex.quote(s)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Input fixture generation
# ---------------------------------------------------------------------------

def make_real_crop(source, dest, *, crop_x, crop_y, size, data_type, nodata,
                   rows_per_strip=16):
    """Crop a real landnav DEM to size x size pixels and rewrite as DEFLATE strips."""
    if source.exists():
        src = ot.read_tiff(source)
        c = src["cols"]
        if crop_x + size > src["cols"] or crop_y + size > src["rows"]:
            raise ValueError(f"crop out of bounds for {source}")
        values = []
        for yy in range(crop_y, crop_y + size):
            row = src["values"][yy * c + crop_x: yy * c + crop_x + size]
            values.extend(row)
        gt = src["geo_transform"]
        new_gt = [
            gt[0] + crop_x * gt[1],
            gt[1],
            0.0,
            gt[3] + crop_y * gt[5],
            0.0,
            gt[5],
        ]
        # For Float32 crops preserve exact float32 values.
        if data_type == "Float32":
            values = [f32(v) for v in values]
        else:
            values = [int(v) for v in values]
        ot.write_geotiff(dest, values, size, size, data_type, new_gt, 4326,
                         nodata, compression=8, rows_per_strip=rows_per_strip)
        source_desc = {
            "kind": "real-landnav-crop",
            "source": str(source),
            "crop": {"x": crop_x, "y": crop_y, "width": size, "height": size},
        }
    elif dest.exists():
        print(f"  note: {source} missing; keeping existing {dest.name}")
        source_desc = {
            "kind": "real-landnav-crop",
            "source": str(source),
            "crop": {"x": crop_x, "y": crop_y, "width": size, "height": size},
            "note": "source missing at regeneration; existing fixture preserved",
        }
    else:
        raise FileNotFoundError(
            f"real DEM source missing: {source} (needed to create {dest.name}); "
            "pass --landnav-dir or generate once on a machine with landnav-maps"
        )
    return source_desc


def write_synthetic_int16_nodata(dest):
    cols = rows = 32
    nodata = -32768
    values = []
    for y in range(rows):
        for x in range(cols):
            z = 500 + 80.0 * math.sin(x / 4.0) * math.cos(y / 5.0) + 2.0 * x - 1.5 * y
            v = int(round(z))
            # Flat plateau to exercise aspect/slope flat handling.
            if 22 <= y <= 26 and 5 <= x <= 9:
                v = 400
            # Nodata hole to test window exclusion and propagation.
            if 10 <= y <= 13 and 12 <= x <= 17:
                v = nodata
            if y == 24 and x == 24:
                v = nodata
            values.append(v)
    gt = [-110.0, 0.0005, 0.0, 38.0, 0.0, -0.0005]
    ot.write_geotiff(dest, values, cols, rows, "Int16", gt, 4326, nodata,
                     compression=8, rows_per_strip=8)
    return {
        "kind": "synthetic",
        "description": (
            "32x32 Int16 geographic DEM, 0.0005 deg pixels, EPSG:4326, nodata -32768; "
            "sinusoidal hills, a flat 5x5 plateau, a 6x4 nodata hole and one nodata pixel."
        ),
    }


def write_synthetic_ridge_valley_f32(dest):
    cols = rows = 48
    nodata = -999999.0
    values = []
    for y in range(rows):
        for x in range(cols):
            if x < 2 and y < 2:
                values.append(nodata)
                continue
            z = (
                1000.0
                + 250.0 * math.sin(2.0 * math.pi * x / 40.0)
                + 90.0 * math.cos(2.0 * math.pi * y / 36.0)
                + 3.25 * x
                - 1.75 * y
            )
            if 30 <= y <= 33 and 30 <= x <= 33:
                z = 1100.0
            values.append(f32(round(z, 4)))
    gt = [-105.5, 0.0005, 0.0, 40.0, 0.0, -0.0005]
    ot.write_geotiff(dest, values, cols, rows, "Float32", gt, 4326, nodata,
                     compression=8, rows_per_strip=16)
    return {
        "kind": "synthetic",
        "description": (
            "48x48 Float32 geographic ridge/valley DEM, 0.0005 deg pixels, EPSG:4326, "
            "nodata -999999; fractional elevations, a 4x4 flat plateau, and a 2x2 "
            "nodata corner block."
        ),
    }


def write_synthetic_utm_obstacle(dest):
    cols = rows = 32
    values = []
    for y in range(rows):
        for x in range(cols):
            z = 100.0
            # North-south wall at columns 12-13, rows 8..24, with a low pass at row 16.
            if x in (12, 13) and 8 <= y <= 24:
                z = 101.0 if y == 16 else 130.0
            # Isolated 25 m hill in the east half.
            d2 = (x - 22) ** 2 + (y - 10) ** 2
            z += 25.0 * math.exp(-d2 / 18.0)
            values.append(int(round(z)))
    gt = [500000.0, 10.0, 0.0, 4000320.0, 0.0, -10.0]
    ot.write_geotiff(dest, values, cols, rows, "Int16", gt, 32617, None,
                     compression=8, rows_per_strip=8)
    return {
        "kind": "synthetic",
        "description": (
            "32x32 Int16 projected DEM, EPSG:32617 (WGS 84 / UTM zone 17N), 10 m "
            "north-up pixels, origin (500000, 4000320); base 100 m, 30 m N-S wall at "
            "cols 12-13 with a 1 m pass at row 16, 25 m hill near (22,10). For viewshed."
        ),
        "observer": {"ox": 500045.0, "oy": 4000155.0, "pixel": [4, 16]},
    }


def write_synthetic_utm_flat(dest):
    cols = rows = 16
    values = [100] * (cols * rows)
    gt = [500000.0, 10.0, 0.0, 4000160.0, 0.0, -10.0]
    ot.write_geotiff(dest, values, cols, rows, "Int16", gt, 32617, None,
                     compression=8, rows_per_strip=8)
    return {
        "kind": "synthetic",
        "description": (
            "16x16 Int16 projected flat DEM at 100 m, EPSG:32617, 10 m pixels, origin "
            "(500000, 4000160). For flat aspect/slope/hillshade and viewshed."
        ),
        "observer": {"ox": 500075.0, "oy": 4000085.0, "pixel": [7, 7]},
    }


def write_synthetic_utm_valley(dest):
    cols = rows = 32
    values = []
    for y in range(rows):
        for x in range(cols):
            z = 100.0 + 0.35 * (y - 16) ** 2 + 0.08 * (x - 16) ** 2
            z += 12.0 * math.exp(-(((x - 22) ** 2 + (y - 10) ** 2) / 18.0))
            values.append(int(round(z)))
    gt = [500000.0, 10.0, 0.0, 4000320.0, 0.0, -10.0]
    ot.write_geotiff(dest, values, cols, rows, "Int16", gt, 32617, None,
                     compression=8, rows_per_strip=8)
    return {
        "kind": "synthetic",
        "description": (
            "32x32 Int16 projected smooth valley DEM, EPSG:32617, 10 m pixels, origin "
            "(500000, 4000320); U-shaped valley along row 16, 100-210 m. For viewshed."
        ),
        "observer": {"ox": 500085.0, "oy": 4000155.0, "pixel": [8, 16]},
    }


# ---------------------------------------------------------------------------
# Case definitions
# ---------------------------------------------------------------------------

def base_cases(stem):
    return [
        (f"{stem}__hillshade", ["dem", "hillshade"], [], "Byte",
         "gdaldem hillshade defaults: az 315, alt 45, z 1, Horn, GDAL 3.12 arithmetic"),
        (f"{stem}__slope", ["dem", "slope"], [], "Float32",
         "gdaldem slope in degrees, Horn, GDAL 3.12 arithmetic"),
        (f"{stem}__aspect", ["dem", "aspect"], [], "Float32",
         "gdaldem aspect azimuth (0=N clockwise), Horn, flat -> nodata -9999"),
        (f"{stem}__tri", ["dem", "TRI"], [], "Float32",
         "gdaldem TRI Riley (sqrt of sum of squared differences)"),
        (f"{stem}__tpi", ["dem", "TPI"], [], "Float32",
         "gdaldem TPI (center minus mean of 8 neighbours)"),
        (f"{stem}__roughness", ["dem", "roughness"], [], "Float32",
         "gdaldem roughness (max minus min of 3x3 window)"),
    ]


def build_case_list(inputs_meta):
    cases = []
    # Real and synthetic geographic DEMs: the six core products.
    for stem in (
        "rapa_nui_64x64_int16",
        "stone_mountain_64x64_float32",
        "synthetic_nodata_32x32_int16",
        "synthetic_ridge_valley_48x48_float32",
    ):
        for cid, sub, args, dtype, desc in base_cases(stem):
            cases.append({
                "id": cid,
                "input": f"inputs/{stem}.tif",
                "subcommand": sub,
                "args": args,
                "expected_data_type": dtype,
                "description": desc,
            })

    def add(cid, input_name, sub, args, dtype, desc):
        cases.append({
            "id": cid,
            "input": f"inputs/{input_name}.tif",
            "subcommand": sub,
            "args": args,
            "expected_data_type": dtype,
            "description": desc,
        })

    # --compute-edges coverage (edges and next to nodata).
    add("synthetic_nodata_32x32_int16__hillshade_compute_edges",
        "synthetic_nodata_32x32_int16", ["dem", "hillshade"], ["--compute-edges"],
        "Byte", "hillshade defaults with --compute-edges (edges and nodata neighbourhoods computed)")
    add("synthetic_nodata_32x32_int16__slope_compute_edges",
        "synthetic_nodata_32x32_int16", ["dem", "slope"], ["--compute-edges"],
        "Float32", "slope degrees with --compute-edges")

    # Option coverage on the ridge/valley Float32 DEM.
    add("synthetic_ridge_valley_48x48_float32__hillshade_az270_alt30",
        "synthetic_ridge_valley_48x48_float32", ["dem", "hillshade"],
        ["--az", "270", "--alt", "30"], "Byte",
        "hillshade with explicit --az 270 --alt 30")
    add("synthetic_ridge_valley_48x48_float32__slope_percent",
        "synthetic_ridge_valley_48x48_float32", ["dem", "slope"], ["-p"],
        "Float32", "slope as percent rather than degrees (-p)")
    add("synthetic_ridge_valley_48x48_float32__aspect_zero_for_flat",
        "synthetic_ridge_valley_48x48_float32", ["dem", "aspect"], ["--zero-for-flat"],
        "Float32", "aspect with --zero-for-flat: flat cells 0, no nodata value")
    add("synthetic_ridge_valley_48x48_float32__aspect_trigonometric",
        "synthetic_ridge_valley_48x48_float32", ["dem", "aspect"], ["--trigonometric"],
        "Float32", "aspect as trigonometric angle (counterclockwise from east)")
    add("synthetic_ridge_valley_48x48_float32__tri_wilson",
        "synthetic_ridge_valley_48x48_float32", ["dem", "TRI"], ["--alg", "Wilson"],
        "Float32", "TRI Wilson algorithm (mean absolute difference)")

    # Projected flat DEM: flat handling and flat viewshed.
    add("utm_flat_16x16_int16__aspect",
        "utm_flat_16x16_int16", ["dem", "aspect"], [], "Float32",
        "aspect of a flat raster without --zero-for-flat: all nodata -9999")
    add("utm_flat_16x16_int16__aspect_zero_for_flat",
        "utm_flat_16x16_int16", ["dem", "aspect"], ["--zero-for-flat"], "Float32",
        "aspect of a flat raster with --zero-for-flat: all 0, nodata null")
    add("utm_flat_16x16_int16__slope",
        "utm_flat_16x16_int16", ["dem", "slope"], [], "Float32",
        "slope of a flat raster: all 0")
    add("utm_flat_16x16_int16__hillshade",
        "utm_flat_16x16_int16", ["dem", "hillshade"], [], "Byte",
        "hillshade of a flat raster")
    add("utm_flat_16x16_int16__viewshed_normal",
        "utm_flat_16x16_int16", ["viewshed"],
        ["--ox", "500075", "--oy", "4000085", "--oz", "2", "--tz", "0", "--md", "0",
         "--om", "NORMAL"], "Byte",
        "NORMAL viewshed of a flat DEM: all 255 visible")

    # Projected obstacle DEM: metre scaling plus viewshed shadow/crop.
    add("utm_obstacle_32x32_int16__hillshade",
        "utm_obstacle_32x32_int16", ["dem", "hillshade"], [], "Byte",
        "hillshade of projected DEM using metre CRS scale (xscale=yscale=1)")
    add("utm_obstacle_32x32_int16__slope",
        "utm_obstacle_32x32_int16", ["dem", "slope"], [], "Float32",
        "slope of projected DEM using metre CRS scale")
    add("utm_obstacle_32x32_int16__aspect",
        "utm_obstacle_32x32_int16", ["dem", "aspect"], [], "Float32",
        "aspect of projected DEM")
    add("utm_obstacle_32x32_int16__viewshed_normal",
        "utm_obstacle_32x32_int16", ["viewshed"],
        ["--ox", "500045", "--oy", "4000155", "--oz", "2", "--tz", "0", "--md", "0",
         "--om", "NORMAL"], "Byte",
        "NORMAL viewshed, observer 2 m above DEM at pixel (4,16), wall shadow + pass")
    add("utm_obstacle_32x32_int16__viewshed_normal_md120",
        "utm_obstacle_32x32_int16", ["viewshed"],
        ["--ox", "500045", "--oy", "4000155", "--oz", "2", "--tz", "0", "--md", "120",
         "--om", "NORMAL", "--ov", "0"], "Byte",
        "NORMAL viewshed cropped to --md 120 (17x25 window) with --ov 0 outside")

    # Projected valley DEM.
    add("utm_valley_32x32_int16__hillshade",
        "utm_valley_32x32_int16", ["dem", "hillshade"], [], "Byte",
        "hillshade of projected valley DEM")
    add("utm_valley_32x32_int16__slope",
        "utm_valley_32x32_int16", ["dem", "slope"], [], "Float32",
        "slope of projected valley DEM")
    add("utm_valley_32x32_int16__aspect",
        "utm_valley_32x32_int16", ["dem", "aspect"], [], "Float32",
        "aspect of projected valley DEM")
    add("utm_valley_32x32_int16__viewshed_normal",
        "utm_valley_32x32_int16", ["viewshed"],
        ["--ox", "500085", "--oy", "4000155", "--oz", "2", "--tz", "0", "--md", "0",
         "--om", "NORMAL"], "Byte",
        "NORMAL viewshed from valley floor at pixel (8,16)")

    # Tolerance per output kind.
    for c in cases:
        if c["expected_data_type"] == "Byte":
            c["tolerance"] = dict(EXACT_TOL)
        else:
            c["tolerance"] = dict(FLOAT32_TOL)
        # Validate case input exists in the input set.
        if c["input"] not in inputs_meta:
            raise RuntimeError(f"case {c['id']} refers to unknown input {c['input']}")
    return cases


# ---------------------------------------------------------------------------
# Main generation
# ---------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--landnav-dir", default=str(DEFAULT_LANDNAV_DATA),
                        help="read-only landnav-maps/data directory (default: %(default)s)")
    parser.add_argument("--keep-outputs", action="store_true", default=True,
                        help="keep expected output GeoTIFFs (default)")
    args = parser.parse_args(argv)

    landnav_data = Path(args.landnav_dir)
    terrio = shutil.which("terrio")
    if not terrio:
        print("error: `terrio` not found on PATH", file=sys.stderr)
        return 2
    ver_proc = subprocess.run([terrio, "--version"], capture_output=True, text=True)
    terrio_version = (ver_proc.stdout or ver_proc.stderr).strip()
    if TERRIO_MIN_VERSION not in terrio_version:
        print(f"warning: fixtures were authored with terrio {TERRIO_MIN_VERSION}; "
              f"found {terrio_version}", file=sys.stderr)

    INPUTS_DIR.mkdir(parents=True, exist_ok=True)
    EXPECTED_DIR.mkdir(parents=True, exist_ok=True)
    log_lines = []
    log_lines.append(f"terrio version: {terrio_version}")
    log_lines.append(f"terrio path: {terrio}")
    log_lines.append(f"fixtures dir: {TOOL_DIR}")
    log_lines.append("")

    # ---- Inputs ----
    inputs = {}  # relative "inputs/name.tif" -> meta dict
    print("Generating input fixtures...")

    def register(name, source_desc, expected_cols, expected_rows, expected_type,
                 expected_epsg, expected_nodata, extra=None):
        rel = f"inputs/{name}.tif"
        path = FIXTURES_DIR / rel
        if not path.exists():
            raise RuntimeError(f"input was not created: {path}")
        # Validate by decoding with our reader.
        dec = ot.read_tiff(path)
        assert (dec["cols"], dec["rows"]) == (expected_cols, expected_rows), path
        assert dec["data_type"] == expected_type, (path, dec["data_type"])
        assert dec["epsg"] == expected_epsg, (path, dec["epsg"])
        if expected_nodata is None:
            assert dec["nodata"] is None, (path, dec["nodata"])
        else:
            assert dec["nodata"] == expected_nodata, (path, dec["nodata"])
        info_path = EXPECTED_DIR / f"{name}.info.json"
        proc = run_cmd([terrio, "info", "--json", path], log_lines, log_stdout=False)
        info = json.loads(proc.stdout)
        info_path.write_text(proc.stdout if proc.stdout.endswith("\n") else proc.stdout + "\n",
                             encoding="utf-8")
        # Validate terrio info reflects the same fixture metadata.
        got_size = info.get("size")
        got_band = info.get("bands", [{}])[0]
        got_epsg = (info.get("crs") or {}).get("epsg")
        got_nd = got_band.get("nodata")
        if got_size != [expected_cols, expected_rows]:
            raise RuntimeError(f"terrio info size mismatch for {name}: {got_size}")
        if got_band.get("data_type") != expected_type:
            raise RuntimeError(f"terrio info data_type mismatch for {name}: {got_band}")
        if got_epsg != expected_epsg:
            raise RuntimeError(f"terrio info epsg mismatch for {name}: {got_epsg}")
        if (got_nd is None) != (expected_nodata is None):
            raise RuntimeError(f"terrio info nodata presence mismatch for {name}: {got_nd}")
        if expected_nodata is not None and abs(float(got_nd) - float(expected_nodata)) > 1e-6:
            raise RuntimeError(f"terrio info nodata mismatch for {name}: {got_nd}")
        entry = {
            "name": name,
            "path": rel,
            "info": f"expected/{name}.info.json",
            "cols": expected_cols,
            "rows": expected_rows,
            "data_type": expected_type,
            "epsg": expected_epsg,
            "nodata": expected_nodata,
            "sha256": sha256_file(path),
            "bytes": path.stat().st_size,
            "source": source_desc,
        }
        if extra:
            entry.update(extra)
        inputs[rel] = entry
        print(f"  {rel}: {expected_cols}x{expected_rows} {expected_type} "
              f"EPSG:{expected_epsg} nodata={expected_nodata} ({path.stat().st_size} B)")

    # Real DEM crops (read-only source landnav-maps data).
    rapa_src = landnav_data / "rapa_nui" / "dem_wgs84.tif"
    stone_src = landnav_data / "stone_mountain" / "dem_wgs84.tif"
    src_desc = make_real_crop(
        rapa_src, INPUTS_DIR / "rapa_nui_64x64_int16.tif",
        crop_x=256, crop_y=192, size=64, data_type="Int16", nodata=None,
    )
    register("rapa_nui_64x64_int16", src_desc, 64, 64, "Int16", 4326, None,
             {"landnav_source": "rapa_nui"})

    src_desc = make_real_crop(
        stone_src, INPUTS_DIR / "stone_mountain_64x64_float32.tif",
        crop_x=704, crop_y=704, size=64, data_type="Float32", nodata=-999999,
    )
    register("stone_mountain_64x64_float32", src_desc, 64, 64, "Float32", 4326,
             -999999, {"landnav_source": "stone_mountain"})

    # Synthetic DEMs.
    d = write_synthetic_int16_nodata(INPUTS_DIR / "synthetic_nodata_32x32_int16.tif")
    register("synthetic_nodata_32x32_int16", d, 32, 32, "Int16", 4326, -32768)

    d = write_synthetic_ridge_valley_f32(INPUTS_DIR / "synthetic_ridge_valley_48x48_float32.tif")
    register("synthetic_ridge_valley_48x48_float32", d, 48, 48, "Float32", 4326, -999999)

    d = write_synthetic_utm_obstacle(INPUTS_DIR / "utm_obstacle_32x32_int16.tif")
    register("utm_obstacle_32x32_int16", d, 32, 32, "Int16", 32617, None,
             {"observer": d["observer"]})

    d = write_synthetic_utm_flat(INPUTS_DIR / "utm_flat_16x16_int16.tif")
    register("utm_flat_16x16_int16", d, 16, 16, "Int16", 32617, None,
             {"observer": d["observer"]})

    d = write_synthetic_utm_valley(INPUTS_DIR / "utm_valley_32x32_int16.tif")
    register("utm_valley_32x32_int16", d, 32, 32, "Int16", 32617, None,
             {"observer": d["observer"]})

    # ---- Cases and expected outputs ----
    cases = build_case_list(inputs)
    print(f"Running {len(cases)} terrio cases...")
    wants = {c["id"] for c in cases}
    # Remove stale expected artifacts from earlier runs (only our naming pattern).
    for p in EXPECTED_DIR.iterdir():
        if p.is_file() and p.suffix in (".tif", ".json"):
            if p.name.endswith(".info.json"):
                continue
            stem = p.stem
            if stem in wants:
                p.unlink()

    case_outputs = []
    for c in cases:
        cid = c["id"]
        out_tif = EXPECTED_DIR / f"{cid}.tif"
        out_json = EXPECTED_DIR / f"{cid}.json"
        in_path = (FIXTURES_DIR / c["input"]).resolve()
        cmd = [terrio] + c["subcommand"] + c["args"] + [in_path, out_tif.resolve()]
        log_lines.append(f"### case: {cid}")
        proc = run_cmd(cmd, log_lines)
        if not out_tif.exists():
            raise RuntimeError(f"terrio did not create expected output {out_tif}")
        dec = ot.read_tiff(out_tif)
        if dec["data_type"] != c["expected_data_type"]:
            raise RuntimeError(
                f"{cid}: expected terrio output {c['expected_data_type']}, "
                f"got {dec['data_type']}"
            )
        in_meta = inputs[c["input"]]
        if dec["epsg"] != in_meta["epsg"]:
            raise RuntimeError(f"{cid}: output epsg {dec['epsg']} != input {in_meta['epsg']}")
        if dec["geo_transform"] is None:
            raise RuntimeError(f"{cid}: output has no geotransform")
        # Terrio info validation of expected output.
        info_proc = run_cmd([terrio, "info", "--json", out_tif], log_lines, log_stdout=False)
        info = json.loads(info_proc.stdout)
        band = info.get("bands", [{}])[0]
        if band.get("data_type") != c["expected_data_type"]:
            raise RuntimeError(f"{cid}: terrio info data_type mismatch {band}")
        if band.get("nodata") != dec["nodata"]:
            raise RuntimeError(
                f"{cid}: nodata disagreement info={band.get('nodata')} reader={dec['nodata']}"
            )
        ot.write_dump_json(out_json, dec)
        c_out = dict(c)
        c_out["output"] = f"expected/{cid}.tif"
        c_out["expected_json"] = f"expected/{cid}.json"
        c_out["expected_tiff"] = f"expected/{cid}.tif"
        c_out["cols"] = dec["cols"]
        c_out["rows"] = dec["rows"]
        c_out["expected_nodata"] = dec["nodata"]
        c_out["expected_geo_transform"] = dec["geo_transform"]
        c_out["expected_epsg"] = dec["epsg"]
        c_out["terrio_command"] = (
            ["terrio"] + c["subcommand"] + c["args"] + ["INPUT", "OUTPUT"]
        )
        c_out["expected_tiff_sha256"] = sha256_file(out_tif)
        c_out["expected_json_sha256"] = sha256_file(out_json)
        c_out["expected_tiff_bytes"] = out_tif.stat().st_size
        case_outputs.append(c_out)
        print(f"  {cid}: {dec['cols']}x{dec['rows']} {dec['data_type']} "
              f"nodata={dec['nodata']} ({out_tif.stat().st_size} B tif, "
              f"{out_json.stat().st_size} B json)")

    # ---- Manifest ----
    manifest = {
        "schema": "blood-landnav-terrio-parity/v1",
        "terrio_version": terrio_version,
        "terrio_command": "terrio",
        "generator": "generate_fixtures.py",
        "dump_format": "{cols, rows, data_type, nodata, geo_transform, epsg, values}",
        "notes": [
            "values are flat row-major band-1 samples",
            "Float32 JSON values use 9 significant digits (exact binary32 round-trip)",
            "Float64 JSON values use 17 significant digits",
            "exact = Byte outputs must match exactly; float32 = |e-a| <= abs + rel*max(|e|,|a|)",
        ],
        "tolerances": {
            "exact": dict(EXACT_TOL),
            "float32": dict(FLOAT32_TOL),
            "metadata_geo_transform_abs": 1e-9,
        },
        "inputs": list(inputs.values()),
        "cases": case_outputs,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    log_lines.append("")
    log_lines.append(f"inputs: {len(inputs)}  cases: {len(case_outputs)}")
    LOG_PATH.write_text("\n".join(log_lines) + "\n", encoding="utf-8")

    # ---- Final verification and size summary ----
    missing = []
    for inp in manifest["inputs"]:
        for rel in (inp["path"], inp["info"]):
            if not (FIXTURES_DIR / rel).exists():
                missing.append(rel)
    for c in manifest["cases"]:
        for key in ("expected_json", "expected_tiff"):
            if not (FIXTURES_DIR / c[key]).exists():
                missing.append(c[key])
    if missing:
        print("ERROR missing expected files: " + ", ".join(missing), file=sys.stderr)
        return 1
    total = sum(p.stat().st_size for p in FIXTURES_DIR.rglob("*") if p.is_file())
    print(f"\nWrote {MANIFEST_PATH}")
    print(f"Wrote {LOG_PATH}")
    print(f"Inputs: {len(manifest['inputs'])}, cases: {len(manifest['cases'])}, "
          f"fixtures total: {total / 1024:.1f} KiB")
    print(f"Note: {len(case_outputs)} expected output GeoTIFFs kept in expected/ "
          f"(decode with dump_tiff.py; stored JSON is the canonical comparison data).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
