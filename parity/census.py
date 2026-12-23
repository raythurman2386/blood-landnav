#!/usr/bin/env python3
"""Cached U.S. Census grid parity gate (`landnav-kit census-grid`).

Runs the official Rust `landnav census-grid` and Blood `landnav-kit census-grid` for
`stone_mountain_thematic_prototype` against the read-only cached CONUS grid GeoPackage and
ACLF file under `--landnav-maps/data/_cache/census_grid`, writing outputs only into scratch
`--data-dir` directories (the 2.6 GB cache is read in place, never copied).

Compares: exit/stdout exact; top-level and feature key order, feature count/order by
`GRID_ID`, property key order and JSON-serialized property values exact; geometry type/key
order/nesting structure and coordinate count exact; coordinate absolute difference
**<= 1e-12 degrees** (documented parity tolerance; official/Blood differ only by ~1e-14
degree from JSON float formatting). Also re-runs Blood with a symlink-only scratch cache
(no zip, no network) to verify cache reuse and byte-identical output, and runs a fixture-free
synthetic HIMOI GeoPackage/ACLF probe using the exact Hawaii regional Albers WKT1 string
(validates non-CONUS regional reprojection offline without external Census data).

Skips cleanly when the area config, cached grid/ACLF inputs or official binary are absent.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import sqlite3
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import parity_common as pc  # noqa: E402

AREA = "stone_mountain_thematic_prototype"
COORD_TOL_DEG = 1e-12


# Exact SRS 100000 WKT1 from the 2026 Hawaii grid GeoPackage; the synthetic regional probe
# below uses no external Census data and verifies non-CONUS Albers parsing/reprojection.
HAWAII_ALBERS_WKT = (
    'PROJCS["Albers_Equal_Area_Conic_Projection_Hawaii",'
    'GEOGCS["GCS_unnamed",DATUM["D_unnamed",SPHEROID["GRS_80",6378137.0,298.257222101]],'
    'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]],'
    'PROJECTION["Albers"],PARAMETER["False_Easting",0.0],'
    'PARAMETER["False_Northing",0.0],PARAMETER["Central_Meridian",-166.599444444444],'
    'PARAMETER["Standard_Parallel_1",20.4738888888889],'
    'PARAMETER["Standard_Parallel_2",26.9086111111111],'
    'PARAMETER["Latitude_Of_Origin",18.8652777777778],UNIT["METER",1.0]]'
)


def _gpkg_polygon_blob(minx: float, miny: float, maxx: float, maxy: float) -> bytes:
    wkb = bytearray()
    wkb += struct.pack("<BII", 1, 3, 1)
    wkb += struct.pack("<I", 5)
    for x, y in ((minx, miny), (maxx, miny), (maxx, maxy), (minx, maxy), (minx, miny)):
        wkb += struct.pack("<dd", x, y)
    header = b"GP" + bytes([0, 3]) + struct.pack("<I", 100000)
    header += struct.pack("<dddd", minx, maxx, miny, maxy)
    return header + bytes(wkb)


def write_synthetic_himoi_gpkg(path: Path, minx: float, miny: float, maxx: float, maxy: float) -> None:
    if path.exists():
        path.unlink()
    blob = _gpkg_polygon_blob(minx, miny, maxx, maxy)
    node = struct.pack(">HHqffff", 0, 1, 1, minx, maxx, miny, maxy)
    con = sqlite3.connect(path)
    try:
        con.executescript(
            """
            CREATE TABLE gpkg_spatial_ref_sys (
              srs_name TEXT NOT NULL, srs_id INTEGER NOT NULL PRIMARY KEY,
              organization TEXT NOT NULL, organization_coordsys_id INTEGER NOT NULL,
              definition TEXT NOT NULL, description TEXT);
            CREATE TABLE gpkg_contents (
              table_name TEXT NOT NULL PRIMARY KEY, data_type TEXT NOT NULL,
              identifier TEXT UNIQUE, description TEXT DEFAULT '',
              last_change DATETIME NOT NULL, min_x DOUBLE, min_y DOUBLE,
              max_x DOUBLE, max_y DOUBLE, srs_id INTEGER);
            CREATE TABLE gpkg_geometry_columns (
              table_name TEXT NOT NULL, column_name TEXT NOT NULL,
              geometry_type_name TEXT NOT NULL, srs_id INTEGER NOT NULL,
              z TINYINT NOT NULL, m TINYINT NOT NULL,
              CONSTRAINT pk_geom_cols PRIMARY KEY (table_name, column_name));
            CREATE TABLE cells (
              fid INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, geom GEOMETRY,
              GRID_ID TEXT, CENTLAT TEXT, CENTLON TEXT);
            CREATE TABLE rtree_cells_geom_node (nodeno INTEGER PRIMARY KEY, data);
            """
        )
        con.execute(
            "INSERT INTO gpkg_spatial_ref_sys VALUES (?,?,?,?,?,?)",
            ("Albers Equal Area Conic Projection (Hawaii)", 100000, "NONE", 100000, HAWAII_ALBERS_WKT, None),
        )
        con.execute(
            "INSERT INTO gpkg_contents VALUES (?,?,?,?,?,?,?,?,?,?)",
            ("cells", "features", "cells", "", "2026-01-01T00:00:00.000Z", None, None, None, None, 100000),
        )
        con.execute(
            "INSERT INTO gpkg_geometry_columns VALUES (?,?,?,?,?,?)",
            ("cells", "geom", "GEOMETRY", 100000, 0, 0),
        )
        con.execute(
            "INSERT INTO cells (fid, geom, GRID_ID, CENTLAT, CENTLON) VALUES (?,?,?,?,?)",
            (1, blob, "HM_TEST_1", "+19.720000", "-155.090000"),
        )
        con.execute("INSERT INTO rtree_cells_geom_node VALUES (?,?)", (1, node))
        con.commit()
    finally:
        con.close()


def compare_geometry(a, b, errors: list[str], path: str) -> tuple[int, int, float]:
    """Return (coordinate_count, exact_count, max_abs_diff) while checking exact structure."""
    if isinstance(a, dict) and isinstance(b, dict):
        if list(a.keys()) != list(b.keys()):
            errors.append(f"{path}: geometry keys differ {list(a.keys())} vs {list(b.keys())}")
            return 0, 0, 0.0
        count = exact = 0
        maxd = 0.0
        for key in a:
            c, e, d = compare_geometry(a[key], b[key], errors, f"{path}.{key}")
            count += c
            exact += e
            maxd = max(maxd, d)
        return count, exact, maxd
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            errors.append(f"{path}: list lengths {len(a)} vs {len(b)}")
            return 0, 0, 0.0
        count = exact = 0
        maxd = 0.0
        for i, (x, y) in enumerate(zip(a, b)):
            c, e, d = compare_geometry(x, y, errors, f"{path}[{i}]")
            count += c
            exact += e
            maxd = max(maxd, d)
        return count, exact, maxd
    if (
        isinstance(a, (int, float))
        and isinstance(b, (int, float))
        and not isinstance(a, bool)
        and not isinstance(b, bool)
    ):
        if isinstance(a, int) and isinstance(b, int):
            if a != b:
                errors.append(f"{path}: integer differs {a} vs {b}")
                return 1, 0, 0.0
            return 1, 1, 0.0
        d = abs(float(a) - float(b))
        return 1, 1 if d == 0.0 else 0, d
    if a != b:
        errors.append(f"{path}: {a!r} vs {b!r}")
        return 0, 0, 0.0
    return 0, 0, 0.0


def main() -> int:
    ap = pc.add_common_args(argparse.ArgumentParser(description=__doc__))
    args = ap.parse_args()
    kit = Path(args.kit).resolve()
    root = Path(args.landnav_maps).resolve()
    if not kit.is_file():
        print(f"FAIL: landnav-kit binary not found: {kit} (pass --kit)", file=sys.stderr)
        return 2
    area_cfg = root / "areas" / f"{AREA}.json"
    if not area_cfg.is_file():
        return pc.skip("Census grid parity", f"area config absent: {area_cfg}")
    cache = root / "data" / "_cache" / "census_grid"
    gpkg = cache / "conus_2026_grid.gpkg"
    aclf = cache / "CONUS_Grid_ACLF_112026.txt"
    if not gpkg.is_file() or not aclf.is_file():
        return pc.skip(
            "Census grid parity",
            f"cached CONUS census grid/ACLF inputs absent under {cache}",
        )
    if gpkg.stat().st_size == 0 or aclf.stat().st_size == 0:
        return pc.skip("Census grid parity", f"cached census inputs are empty under {cache}")
    official = root / "target" / "release" / "landnav"
    if not official.is_file():
        return pc.skip("Census grid parity", f"official Rust landnav binary absent: {official}")

    checks = pc.Checks("Census grid parity")
    with pc.work_dir(args.work, "landnav-census-parity-", args.keep_work) as work:
        off_out = work / "official"
        kit_out = work / "blood"
        off_out.mkdir()
        kit_out.mkdir()
        rc_o, out_o, err_o = pc.proc(
            [
                str(official),
                "census-grid",
                AREA,
                "--data-dir",
                str(off_out),
                "--cache-dir",
                str(cache),
            ],
            cwd=root,
            timeout=600,
        )
        rc_k, out_k, err_k = pc.proc(
            [
                str(kit),
                "census-grid",
                AREA,
                "--root",
                str(root),
                "--data-dir",
                str(kit_out),
                "--cache-dir",
                str(cache),
            ],
            timeout=600,
        )
        off_file = off_out / "census_housing.geojson"
        kit_file = kit_out / "census_housing.geojson"
        checks.check(
            "census-grid fresh run exit/stdout exact",
            rc_o == rc_k == 0
            and out_o == out_k
            and off_file.is_file()
            and kit_file.is_file(),
            f"exit {rc_o}/{rc_k}, stdout={'exact' if out_o == out_k else 'DIFF'}, "
            f"bytes off={off_file.stat().st_size if off_file.exists() else 0} "
            f"blood={kit_file.stat().st_size if kit_file.exists() else 0}"
            + (f", err={pc.short(err_k)}" if err_k else ""),
        )
        if not (rc_o == 0 and rc_k == 0 and off_file.is_file() and kit_file.is_file()):
            return checks.finish()

        committed = root / "data" / "stone_mountain" / "census_housing.geojson"
        if committed.is_file():
            checks.check(
                "census-grid official fresh matches committed stone_mountain output",
                committed.read_bytes() == off_file.read_bytes(),
                f"bytes={'exact' if committed.read_bytes() == off_file.read_bytes() else 'DIFF'}",
            )

        A = json.loads(off_file.read_bytes())
        B = json.loads(kit_file.read_bytes())
        fa = A.get("features") or []
        fb = B.get("features") or []

        prop_bad = []
        if list(A.keys()) != list(B.keys()):
            prop_bad.append(f"top-level key order {list(A.keys())} vs {list(B.keys())}")
        if A.get("type") != B.get("type") or A.get("name") != B.get("name"):
            prop_bad.append("FeatureCollection type/name differ")
        if len(fa) != len(fb):
            prop_bad.append(f"feature count {len(fa)} vs {len(fb)}")
        grid_a = [f.get("properties", {}).get("GRID_ID") for f in fa]
        grid_b = [f.get("properties", {}).get("GRID_ID") for f in fb]
        if grid_a != grid_b:
            prop_bad.append("feature/GRID_ID order differs")
        for i, (x, y) in enumerate(zip(fa, fb)):
            if list(x.keys()) != list(y.keys()):
                prop_bad.append(f"feature {i}: key order {list(x.keys())} vs {list(y.keys())}")
                break
            xp = x.get("properties", {})
            yp = y.get("properties", {})
            if list(xp.keys()) != list(yp.keys()):
                prop_bad.append(f"feature {i}: property key order differs")
                break
            if json.dumps(xp, ensure_ascii=False) != json.dumps(yp, ensure_ascii=False):
                prop_bad.append(f"feature {i}: properties differ")
                break
        pc.report_list("census-grid structure", prop_bad)
        checks.check(
            "census-grid feature order/properties/key order exact",
            not prop_bad and len(fa) > 0,
            f"features={len(fa)}, GRID_ID order exact, top-level/feature/property key order exact, "
            "properties JSON-identical"
            if not prop_bad
            else "; ".join(prop_bad),
        )

        geom_bad: list[str] = []
        total_coords = exact_coords = 0
        max_diff = 0.0
        for i, (x, y) in enumerate(zip(fa, fb)):
            gx = x.get("geometry")
            gy = y.get("geometry")
            if (gx is None) != (gy is None):
                geom_bad.append(f"feature {i}: geometry null mismatch")
                continue
            if gx is None:
                continue
            count, exact, diff = compare_geometry(gx, gy, geom_bad, f"feature {i} geometry")
            total_coords += count
            exact_coords += exact
            max_diff = max(max_diff, diff)
            if len(geom_bad) > 12:
                break
        pc.report_list("census-grid geometry", geom_bad)
        checks.check(
            "census-grid geometry type/key order/nesting structure exact",
            not geom_bad and total_coords > 0,
            f"coordinates={total_coords}, structure exact"
            if not geom_bad
            else "; ".join(geom_bad),
        )
        checks.check(
            f"census-grid coordinates within {COORD_TOL_DEG:g} deg",
            not geom_bad
            and total_coords > 0
            and math.isfinite(max_diff)
            and max_diff <= COORD_TOL_DEG,
            f"max_abs_diff={max_diff:.3g} deg ({exact_coords}/{total_coords} exact)",
        )

        # ------------------------------------------------------------ scratch cache reuse
        reuse_cache = work / "reuse-cache"
        reuse_out = work / "reuse-out"
        reuse_cache.mkdir()
        reuse_out.mkdir()
        os.symlink(gpkg, reuse_cache / gpkg.name)
        os.symlink(aclf, reuse_cache / aclf.name)
        rc_r, out_r, err_r = pc.proc(
            [
                str(kit),
                "census-grid",
                AREA,
                "--root",
                str(root),
                "--data-dir",
                str(reuse_out),
                "--cache-dir",
                str(reuse_cache),
            ],
            timeout=600,
        )
        text_r = out_r.decode("utf-8", "replace")
        reuse_file = reuse_out / "census_housing.geojson"
        cache_clean = sorted(p.name for p in reuse_cache.iterdir()) == sorted(
            [gpkg.name, aclf.name]
        )
        checks.check(
            "census-grid cache reuse (symlinks only, no download/extract)",
            rc_r == 0
            and reuse_file.is_file()
            and reuse_file.read_bytes() == kit_file.read_bytes()
            and "downloading" not in text_r
            and "extracted" not in text_r
            and cache_clean,
            f"exit={rc_r}, no_download={('downloading' not in text_r and 'extracted' not in text_r)}, "
            f"output_bytes=exact, cache_files_untouched={cache_clean}"
            + (f", err={pc.short(err_r)}" if err_r else ""),
        )

        # -------------------------------------------- fixture-free regional WKT probe
        probe_root = work / "regional-root"
        probe_areas = probe_root / "areas"
        probe_areas.mkdir(parents=True)
        for base_name in ("stone_mountain.json", "stone_mountain_thematic_prototype.json"):
            src_cfg = root / "areas" / base_name
            if src_cfg.is_file():
                shutil.copyfile(src_cfg, probe_areas / base_name)
        (probe_areas / "census_himoi_probe.json").write_text(
            json.dumps(
                {
                    "name": "Hawaii Census WKT Probe",
                    "extends": "stone_mountain_thematic_prototype",
                    "layout": "Hawaii Census WKT Probe",
                    "project": "census_himoi_probe.rgis",
                    "crs": "EPSG:32605",
                    "zone": 5,
                    "center": {
                        "e": 280953.337683,
                        "n": 2181845.463471,
                        "lon": -155.09,
                        "lat": 19.72,
                    },
                    "prep": {"bbox": [-155.14, 19.67, -155.04, 19.77], "census_grid": True},
                },
                indent=1,
            )
            + "\n"
        )
        probe_cache = work / "regional-cache"
        probe_out = work / "regional-out"
        probe_cache.mkdir()
        probe_out.mkdir()
        write_synthetic_himoi_gpkg(
            probe_cache / "himoi_2026_grid.gpkg", 1205201.0, 142117.0, 1207201.0, 144117.0
        )
        (probe_cache / "HIMOI_Grid_ACLF_112026.txt").write_text(
            "GRID_ID|TOTAL_HOUSING|TOTAL_GROUP_QUARTERS|STATEUSPS_LIST|STATEFP_LIST|AREALAND|AREAWATER\n"
            "HM_TEST_1|23|0|HI|15|2000|0\n"
            "TOTAL|23|0||||\n"
        )
        rc_p, out_p, err_p = pc.proc(
            [
                str(kit),
                "census-grid",
                "census_himoi_probe",
                "--root",
                str(probe_root),
                "--data-dir",
                str(probe_out),
                "--cache-dir",
                str(probe_cache),
            ],
            timeout=120,
        )
        probe_text = out_p.decode("utf-8", "replace")
        probe_file = probe_out / "census_housing.geojson"
        probe_ok = False
        probe_detail = f"exit={rc_p}"
        if rc_p == 0 and probe_file.is_file():
            try:
                doc = json.loads(probe_file.read_bytes())
                feats = doc.get("features") or []
                props = feats[0].get("properties", {}) if len(feats) == 1 else {}
                ring = feats[0]["geometry"]["coordinates"][0] if len(feats) == 1 else []
                lon, lat = ring[0] if ring else (0.0, 0.0)
                probe_ok = (
                    rc_p == 0
                    and "census grid himoi: 1 cells (1 with housing, 23 units, 0 group-quarters, max 23)"
                    in probe_text
                    and "downloading" not in probe_text
                    and "extracted" not in probe_text
                    and len(feats) == 1
                    and props.get("GRID_ID") == "HM_TEST_1"
                    and props.get("HU_CLASS") == "11-50"
                    and props.get("STATEFP_LIST") == "15"
                    and -155.2 < lon < -155.0
                    and 19.6 < lat < 19.8
                    and sorted(p.name for p in probe_cache.iterdir())
                    == ["HIMOI_Grid_ACLF_112026.txt", "himoi_2026_grid.gpkg"]
                )
                probe_detail = (
                    f"features={len(feats)}, GRID_ID={props.get('GRID_ID')}, "
                    f"HU_CLASS={props.get('HU_CLASS')}, first=({lon:.6f},{lat:.6f}), no_download=True"
                )
            except Exception as exc:  # pragma: no cover - diagnostic path
                probe_detail = f"output parse error: {exc}"
        elif err_p:
            probe_detail += f", err={pc.short(err_p)}"
        checks.check(
            "census-grid non-CONUS Albers WKT synthetic (HIMOI, fixture-free)",
            probe_ok,
            probe_detail,
        )

    return checks.finish()


if __name__ == "__main__":
    sys.exit(main())
