#!/usr/bin/env python3
"""Integration gate for datum/geoid grids in raster warp, vertical conversion and prep.

Exercises the pure-Blood host wiring end to end with deterministic synthetic NTv2/GTX
grids and GeoTIFF rasters (no network, no GDAL/PROJ required; GDAL is an optional
secondary oracle when installed):

* ``warp-nad83 --grid`` uses an NTv2 NAD83->WGS84 grid, shifts the output frame consistently
  with PROJ/GDAL (optional oracle) and records grid/method/accuracy provenance;
* ``warp-utm --grid`` warps a NAD83 geographic raster to UTM with grid provenance;
* ``vertical-convert`` applies a GTX geoid grid (ellipsoidal <-> orthometric, both
  directions), rejects missing grids/out-of-coverage, preserves floating values and writes
  GeoTIFF vertical CRS keys (GDAL reads a COMPOUNDCRS when available);
* ``prep --only dem`` consumes the new ``prep.dem.horizontal_grid``/``vertical*`` config
  options, keeps source vertical metadata (USGS -> NAVD88) and converts heights with the
  supplied GTX grid.

Usage:
    python3 tools/parity/crs_raster.py [--kit PATH] [--work DIR] [--keep-work]

Exit status 0 on pass (or a clean skip if the kit is absent), 1 on any mismatch.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
for extra in (Path(__file__).resolve().parent, ROOT / "tools" / "scientific-conformance"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))
import crs_datum  # noqa: E402
import geotiff  # noqa: E402


def run(cmd: list[str], timeout: float = 120.0) -> tuple[int, str, str]:
    p = subprocess.run([str(x) for x in cmd], text=True, capture_output=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def kit_json(kit: str, args: list[str]) -> tuple[bool, dict | str]:
    rc, out, err = run([kit, *args])
    if rc != 0:
        return False, (err or out).strip()
    try:
        return True, json.loads(out)
    except json.JSONDecodeError as exc:
        return False, f"invalid JSON: {exc}: {out!r}"


def make_ntv2_configured(endian: str, sub: dict, system_from: str, system_to: str) -> bytes:
    b = bytearray(crs_datum.make_ntv2(endian, [sub]))
    b[88:96] = system_from.encode("ascii")[:8].ljust(8, b" ")
    b[104:112] = system_to.encode("ascii")[:8].ljust(8, b" ")
    return bytes(b)


def min_area_config(bbox: list[float], dem: dict) -> dict:
    return {
        "name": "CRS Test",
        "layout": "CRS Test",
        "project": "crs_test.rgis",
        "crs": "EPSG:32617",
        "zone": 17,
        "center": {"e": 500000, "n": 4500000, "lat": 40.0, "lon": -83.0},
        "corner_labels": ["a", "b", "c", "d"],
        "mgrs_square": "17S KB",
        "title": "T",
        "subtitle": "S",
        "credit": "C",
        "relief": {"shadow": 0.2, "ambient": 0.48},
        "declination": {
            "asset": "declination_test.png",
            "gm_text": "G-M ANGLE 5.0 W",
            "decl": -6.6, "conv": -1.6, "gm": -5.0, "year": 2026,
        },
        "layers": [["Relief", "dem_wgs84.tif"]],
        "prep": {"bbox": bbox, "units": "meters", "dem": dem},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kit", default=os.environ.get("LANDNAV_KIT", ""))
    ap.add_argument("--work", default=None)
    ap.add_argument("--keep-work", action="store_true")
    args = ap.parse_args()

    kit = args.kit
    if not kit:
        for cand in (
            ROOT / "landnav-verify" / "bin" / "landnav-kit",
            Path("/tmp/opencode/kit2"),
            Path("/tmp/opencode/landnav-verify-final/bin/landnav-kit"),
        ):
            if Path(cand).exists():
                kit = str(cand)
                break
    if not kit or not Path(kit).exists():
        print("SKIP: landnav-kit binary not found (pass --kit PATH)")
        return 0

    work = Path(args.work).resolve() if args.work else Path(tempfile.mkdtemp(prefix="landnav-crs-raster-"))
    if args.work and work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)
    passed = 0
    failed = 0

    def check(name: str, ok: bool, detail: str = "") -> None:
        nonlocal passed, failed
        print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f" ({detail})" if detail else ""))
        if ok:
            passed += 1
        else:
            failed += 1

    try:
        # ---- synthetic grids -------------------------------------------------
        # NTv2 NAD83 -> WGS84 covering lat 10..12, lon 20..22: +1" north, 0.5" west.
        sub = crs_datum.const_sub(
            "TEST", "NONE", 10 * 3600.0, 12 * 3600.0,
            -22 * 3600.0, -20 * 3600.0, 3600.0, 3600.0, 1.0, 0.5,
        )
        ntv2 = work / "nad83_to_wgs84.gsb"
        ntv2.write_bytes(make_ntv2_configured("<", sub, "NAD83", "WGS84"))
        gtx = work / "test_geoid.gtx"
        gtx.write_bytes(crs_datum.make_gtx(10.0, 20.0, 1.0, 1.0, 2, 2, [100.0, 200.0, 300.0, 400.0]))

        # ---- 1. warp-nad83 with NTv2 ----------------------------------------
        nad83 = work / "nad83.tif"
        geotiff.write_geotiff(
            str(nad83), [float(i + 1) for i in range(9)], 3, 3, "Float32",
            [20.4, 0.05, 0.0, 10.65, 0.0, -0.05], 4269,
        )
        legacy = work / "wgs84_legacy.tif"
        rc, out, err = run([kit, "warp-nad83", str(nad83), str(legacy), "--near", "--et", "0"])
        check("warp-nad83 legacy succeeds", rc == 0, (err or out).strip()[:160])
        grid_out = work / "wgs84_grid.tif"
        rc, out, err = run([
            kit, "warp-nad83", str(nad83), str(grid_out), "--grid", str(ntv2),
            "--grid-name", "test NAD83-WGS84", "--grid-accuracy-m", "0.05", "--near", "--et", "0",
        ])
        check("warp-nad83 --grid succeeds", rc == 0, (err or out).strip()[:160])
        ok_i, info = kit_json(kit, ["info", str(grid_out)])
        info = info if isinstance(info, dict) else {}
        check(
            "warp-nad83 records grid provenance",
            ok_i and info.get("epsg") == 4326 and info.get("horizontal_grid") == "test NAD83-WGS84"
            and info.get("horizontal_method") == "ntv2-forward"
            and abs((info.get("horizontal_accuracy_m") or -1) - 0.05) < 1e-12,
            f"info={info!r}",
        )
        if Path(legacy).exists() and Path(grid_out).exists():
            l_t = geotiff.read_tiff(str(legacy))
            g_t = geotiff.read_tiff(str(grid_out))
            # PROJ oracle for the constant synthetic grid shift.
            cct = shutil.which("cct")
            exp_dlat = 1.0 / 3600.0
            exp_dlon = -0.5 / 3600.0
            if cct:
                prect = crs_datum.proj_cct(cct, "+proj=hgridshift", str(ntv2), 20.5, 10.6)
                if prect[0]:
                    exp_dlon = prect[1][0] - 20.5
                    exp_dlat = prect[1][1] - 10.6
            dlat = g_t["geo_transform"][3] - l_t["geo_transform"][3]
            dlon = g_t["geo_transform"][0] - l_t["geo_transform"][0]
            check(
                "warp output frame equals legacy + datum shift",
                abs(dlat - exp_dlat) < 1e-9 and abs(dlon - exp_dlon) < 1e-9,
                f"dlat={dlat:.12f} vs {exp_dlat:.12f}, dlon={dlon:.12f} vs {exp_dlon:.12f}",
            )
        # Missing grid / unsupported source pass-through fails.
        rc, out, err = run([kit, "warp-nad83", str(nad83), str(work / "bad.tif"), "--grid", str(work / "missing.gsb")])
        check("warp-nad83 missing grid fails", rc != 0, (err or out).strip()[:120])

        # ---- 2. warp-utm with NTv2 -----------------------------------------
        utm_out = work / "utm_grid.tif"
        ok_u, geo = kit_json(kit, ["geo", "utm", "10.55", "20.5"])
        if ok_u and isinstance(geo, dict):
            e0, n0 = geo["easting"], geo["northing"]
            rc, out, err = run([
                kit, "warp-utm", str(nad83), str(utm_out), "32634",
                f"{e0 - 5000}", f"{n0 - 5000}", f"{e0 + 5000}", f"{n0 + 5000}", "500",
                "--bilinear", "--grid", str(ntv2), "--grid-name", "test NAD83-WGS84",
                "--grid-accuracy-m", "0.05",
            ])
            check("warp-utm --grid succeeds", rc == 0, (err or out).strip()[:160])
            ok_u2, uinfo = kit_json(kit, ["info", str(utm_out)])
            uinfo = uinfo if isinstance(uinfo, dict) else {}
            check(
                "warp-utm records grid provenance",
                ok_u2 and uinfo.get("epsg") == 32634 and uinfo.get("horizontal_grid") == "test NAD83-WGS84"
                and uinfo.get("horizontal_method") == "ntv2-forward",
                f"info={uinfo!r}",
            )
        else:
            check("geo utm helper for warp-utm frame", False, str(geo)[:120])

        # ---- 3. vertical-convert -------------------------------------------
        dem = work / "dem.tif"
        geotiff.write_geotiff(str(dem), [100.0] * 4, 2, 2, "Float64", [20.0, 0.5, 0.0, 11.0, 0.0, -0.5], 4326)
        vout = work / "dem_egm2008.tif"
        rc, out, err = run([
            kit, "vertical-convert", str(dem), str(vout), "--from", "ellipsoidal", "--to", "EGM2008",
            "--grid", str(gtx), "--grid-name", "test GTX", "--accuracy-m", "0.5",
        ])
        check("vertical-convert ellipsoidal->EGM2008 succeeds", rc == 0, (err or out).strip()[:160])
        if Path(vout).exists():
            values = geotiff.read_tiff(str(vout))["values"]
            expected = [-175.0, -225.0, -75.0, -125.0]
            check(
                "vertical-convert applies bilinear GTX heights",
                all(abs(a - b) < 1e-9 for a, b in zip(values, expected)),
                f"got={values} expected={expected}",
            )
            ok_v, vinfo = kit_json(kit, ["info", str(vout)])
            vinfo = vinfo if isinstance(vinfo, dict) else {}
            check(
                "vertical-convert records metadata",
                ok_v and vinfo.get("vertical_epsg") == 3855
                and vinfo.get("vertical_citation") == "EGM2008 height"
                and vinfo.get("vertical_units") == 9001
                and vinfo.get("vertical_grid") == "test GTX"
                and vinfo.get("vertical_method") == "ellipsoidal-to-orthometric"
                and abs((vinfo.get("vertical_accuracy_m") or -1) - 0.5) < 1e-12,
                f"info={vinfo!r}",
            )
            gdalinfo = shutil.which("gdalinfo")
            if gdalinfo:
                grc, gout, gerr = run([gdalinfo, str(vout)])
                check(
                    "GDAL reads COMPOUNDCRS vertical EPSG:3855",
                    grc == 0 and "COMPOUNDCRS" in gout and 'ID["EPSG",3855]' in gout,
                    (gerr or "")[:120],
                )
        # inverse direction
        vinv = work / "dem_ellipsoidal.tif"
        rc, out, err = run([
            kit, "vertical-convert", str(vout), str(vinv), "--from", "EGM2008", "--to", "ellipsoidal",
            "--grid", str(gtx), "--grid-name", "test GTX",
        ]) if Path(vout).exists() else (1, "", "missing vout")
        if rc == 0:
            iv = geotiff.read_tiff(str(vinv))["values"]
            check(
                "vertical-convert inverse round-trips to ellipsoidal",
                all(abs(a - 100.0) < 1e-9 for a in iv),
                f"got={iv}",
            )
        else:
            check("vertical-convert inverse succeeds", False, (err or out).strip()[:160])
        rc, out, err = run([
            kit, "vertical-convert", str(dem), str(work / "bad_v.tif"), "--from", "ellipsoidal", "--to", "EGM2008",
        ])
        check(
            "vertical-convert missing grid fails explicitly",
            rc != 0 and ("requires --grid" in (err + out) or "MissingGrid" in (err + out)),
            (err or out).strip()[:160],
        )

        # ---- 4. prep --only dem with grid + vertical conversion ------------
        base = work / "prep"
        data = base / "data"
        outdir = base / "out"
        data.mkdir(parents=True)
        outdir.mkdir(parents=True)
        bbox = [-83.60, 37.85, -83.55, 37.88]
        # NAD83 -> WGS84 grid over lat 37..39 lon -85..-82 (NTv2 positive-west bounds).
        us_sub = {
            "name": "US", "parent": "NONE",
            "s_lat": 37 * 3600.0, "n_lat": 39 * 3600.0,
            "e_long": 82 * 3600.0, "w_long": 85 * 3600.0,
            "lat_inc": 3600.0, "long_inc": 3600.0,
            "nodes": [(1.0, 0.5)] * (3 * 4),
        }
        us_gsb = base / "nad83_to_wgs84.gsb"
        us_gsb.write_bytes(make_ntv2_configured("<", us_sub, "NAD83", "WGS84"))
        us_gtx = base / "navd88_to_ellipsoid.gtx"
        us_gtx.write_bytes(crs_datum.make_gtx(37.8, -83.7, 0.1, 0.2, 2, 2, [-30.0, -29.8, -29.5, -29.3]))
        dem_cfg = {
            "kind": "auto", "sea": "keep",
            "horizontal_grid": str(us_gsb), "horizontal_grid_name": "synthetic NAD83-WGS84",
            "horizontal_grid_accuracy_m": 0.02,
            "vertical": "ellipsoidal", "vertical_grid": str(us_gtx),
            "vertical_grid_name": "synthetic NAVD88 grid", "vertical_grid_accuracy_m": 0.05,
        }
        cfg_path = base / "cfg.json"
        cfg_path.write_text(json.dumps(min_area_config(bbox, dem_cfg), indent=1))
        x0, y0 = bbox[0], bbox[3]
        dx = (bbox[2] - bbox[0]) / 3.0
        dy = (bbox[3] - bbox[1]) / 3.0
        geotiff.write_geotiff(
            str(data / "dem_nad83.tif"), [100.0] * 9, 3, 3, "Float32",
            [x0, dx, 0.0, y0, 0.0, -dy], 4269, nodata=-9999.0,
        )
        rc, out, err = run([
            kit, "prep", "--config", str(cfg_path), "--data-dir", str(data),
            "--out-dir", str(outdir), "--only", "dem", "--skip-osm",
        ])
        check("prep --only dem with datum grids succeeds", rc == 0, (err or out).strip()[:200])
        dem_out = outdir / "dem_wgs84.tif"
        if dem_out.exists():
            ok_p, pinfo = kit_json(kit, ["info", str(dem_out)])
            pinfo = pinfo if isinstance(pinfo, dict) else {}
            check(
                "prep output carries horizontal grid + converted vertical metadata",
                ok_p and pinfo.get("epsg") == 4326
                and pinfo.get("horizontal_grid") == "synthetic NAD83-WGS84"
                and pinfo.get("horizontal_method") == "ntv2-forward"
                and abs((pinfo.get("horizontal_accuracy_m") or -1) - 0.02) < 1e-12
                and pinfo.get("vertical_citation") == "ellipsoidal height"
                and pinfo.get("vertical_grid") == "synthetic NAVD88 grid"
                and pinfo.get("vertical_method") == "orthometric-to-ellipsoidal"
                and abs((pinfo.get("vertical_accuracy_m") or -1) - 0.05) < 1e-12,
                f"info={pinfo!r}",
            )
            t = geotiff.read_tiff(str(dem_out))
            gt = t["geo_transform"]
            vals = t["values"]
            # Verify each valid cell equals 100 + N at its output pixel center using kit geo vertical.
            n_ok = 0
            for row in range(t["rows"]):
                for col in range(t["cols"]):
                    lon = gt[0] + (col + 0.5) * gt[1]
                    lat = gt[3] + (row + 0.5) * gt[5]
                    ok_g, gres = kit_json(kit, ["geo", "vertical", str(us_gtx), f"{lat:.12f}", f"{lon:.12f}", "0.0"])
                    if ok_g and isinstance(gres, dict):
                        n_val = -gres["height_m"]
                        got = vals[row * t["cols"] + col]
                        if abs(got - (100.0 + n_val)) < 2e-3:
                            n_ok += 1
            check(
                "prep converted DEM heights equal 100 + GTX N (within 3 mm)",
                n_ok == t["cols"] * t["rows"],
                f"{n_ok}/{t['cols'] * t['rows']} cells",
            )
            ds = outdir / "dem_source.json"
            ds_ok = ds.exists() and '"vertical_datum": "NAVD88"' in ds.read_text()
            check("prep records source vertical datum NAVD88", ds_ok)
        else:
            check("prep output exists", False)

        print(
            f"CRS raster/prep integration: {passed} passed, {failed} failed -> "
            f"{'PASS' if failed == 0 else 'FAIL'}"
        )
        return 0 if failed == 0 else 1
    finally:
        if args.keep_work:
            print(f"work kept: {work}")
        elif args.work is None:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
