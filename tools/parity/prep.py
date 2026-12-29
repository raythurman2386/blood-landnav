#!/usr/bin/env python3
"""Offline `landnav-kit prep` orchestration parity gate.

Covers, against a read-only `landnav-maps` checkout (no network, no writes there):

* `dem_source.json` planning for all 33 area configs (`prep --only dem`);
* full staged DEM/contours/OSM preparation for representative areas
  (`rapa_nui`, `monte_capanne`, `slade`, `fort_sill`, and `stone_mountain`
  non-analysis stages) compared to committed `data/<area>` outputs (GeoPackages include
  R-tree schema/tree/spatial-query validation);
* XML-only OSM cache replay for `rapa_nui`, `yosemite`, `table_mountain`,
  `niagara_escarpment` (cached `osm_api_*.xml` symlinked into temp input dirs);
* missing-cache failure paths, `--skip-existing` sentinel preservation and
  `--skip-existing`/`--force` conflict handling.

All outputs live under `--work` (auto-removed). Analysis-stage outputs are
covered by `tools/parity/analyses.py`; full-repo OSM caches/layers by `tools/parity/osm.py`.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import parity_common as pc  # noqa: E402

OSM_LINE_LAYERS = (
    "roads_major.geojson",
    "roads_local.geojson",
    "trails.geojson",
    "streams.geojson",
    "railway.geojson",
)
OSM_AREA_LAYERS = {
    "water": "water.geojson",
    "veg": "forest.geojson",
    "buildings": "buildings.geojson",
    "places": "places.geojson",
    "peaks": "peaks.geojson",
    "sites": "sites.geojson",
}


def expected_osm_files(data_dir: Path) -> set[str]:
    caches = {p.name for p in data_dir.glob("os_*.json")}
    keys = {name[3:-5] for name in caches}
    out = set(caches)
    if "lines" in keys:
        out.update(OSM_LINE_LAYERS)
    for key, filename in OSM_AREA_LAYERS.items():
        if key in keys:
            out.add(filename)
    return out


def main() -> int:
    ap = pc.add_common_args(argparse.ArgumentParser(description=__doc__))
    args = ap.parse_args()
    kit = Path(args.kit).resolve()
    root = Path(args.landnav_maps).resolve()
    if not kit.is_file():
        print(f"FAIL: landnav-kit binary not found: {kit} (pass --kit)", file=sys.stderr)
        return 2
    needed = [
        root / "areas",
        root / "data",
        root / "scripts" / "area_config.py",
        root / "scripts" / "dem_sources.py",
    ]
    if not all(p.exists() for p in needed):
        return pc.skip("prep parity", f"landnav-maps checkout/scripts absent under {root}")
    scripts = root / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import area_config  # type: ignore
    import dem_sources  # type: ignore

    checks = pc.Checks("Prep parity")
    with pc.work_dir(args.work, "landnav-prep-parity-", args.keep_work) as work:
        slugs = sorted(p.stem for p in (root / "areas").glob("*.json"))
        configs = {slug: area_config.load(slug, repo_root=root) for slug in slugs}

        def data_area_for(slug: str) -> str:
            cfg = configs[slug]
            return str(cfg.get("data_area") or slug)

        # ---------------------------------------------------- dem_source planning (all configs)
        def dem_task(slug: str):
            cfg = configs[slug]
            da = data_area_for(slug)
            data_dir = root / "data" / da
            out = work / "dem" / slug
            try:
                rc, out_b, err_b = pc.proc(
                    [
                        str(kit),
                        "prep",
                        slug,
                        "--root",
                        str(root),
                        "--data-dir",
                        str(data_dir),
                        "--out-dir",
                        str(out),
                        "--only",
                        "dem",
                    ]
                )
                official = data_dir / "dem_source.json"
                got = out / "dem_source.json"
                if rc != 0:
                    return slug, False, f"rc={rc}: {pc.short(err_b)}"
                if official.exists():
                    if not got.exists():
                        return slug, False, "dem_source.json missing"
                    if got.read_bytes() != official.read_bytes():
                        return slug, False, "dem_source.json differs"
                    return slug, True, "present"
                if got.exists():
                    return slug, False, "unexpected dem_source.json"
                return slug, True, "absent"
            finally:
                shutil.rmtree(out, ignore_errors=True)

        with ThreadPoolExecutor(max_workers=8) as ex:
            dem_results = list(ex.map(dem_task, slugs))
        dem_bad = [(s, d) for s, ok, d in dem_results if not ok]
        present = sum(1 for _, ok, d in dem_results if ok and d == "present")
        absent = sum(1 for _, ok, d in dem_results if ok and d == "absent")
        pc.report_list("dem_source failures", dem_bad)
        checks.check(
            "dem_source.json planning all configs byte-exact",
            not dem_bad,
            f"{len(slugs) - len(dem_bad)}/{len(slugs)} "
            f"({present} generated, {absent} legacy/absent)",
        )

        # ---------------------------------------------------- staged DEM/contours/OSM parity
        stage_areas = ["rapa_nui", "monte_capanne", "slade", "fort_sill", "stone_mountain"]

        def compare_staged_file(got: Path, want: Path) -> tuple[bool, str]:
            suffix = got.suffix
            if suffix == ".tif":
                return pc.tiff_pass(got, want, abs_tol=0.0, rel_tol=0.0)
            if suffix == ".gpkg":
                # gpkg_pass includes R-tree extension/shadow-table/trigger/query checks.
                return pc.gpkg_pass(got, want)
            if got.read_bytes() == want.read_bytes():
                return True, "bytes=exact"
            return False, f"bytes differ ({got.stat().st_size} vs {want.stat().st_size})"

        def staged_task(slug: str):
            cfg = configs[slug]
            da = data_area_for(slug)
            data_dir = root / "data" / da
            out = work / "staged" / slug
            try:
                cmd = [
                    str(kit),
                    "prep",
                    slug,
                    "--root",
                    str(root),
                    "--data-dir",
                    str(data_dir),
                    "--out-dir",
                    str(out),
                ]
                if slug == "stone_mountain":
                    cmd += ["--only", "dem,contours,osm"]
                rc, out_b, err_b = pc.proc(cmd)
                if rc != 0:
                    return slug, 0, 0, [f"rc={rc}: {pc.short(err_b)}"]
                expected = set()
                expected.add("dem_wgs84.tif")
                if cfg["prep"].get("units") == "feet":
                    expected.add("dem_ft.tif")
                dem_cfg = cfg["prep"].get("dem") or {}
                if not dem_sources.is_legacy(dem_cfg):
                    expected.add("dem_source.json")
                dem_kind = dem_cfg.get("kind")
                usgs_source = dem_kind in ("usgs_single", "usgs_tiles") or (
                    dem_kind in (None, "auto")
                    and dem_sources.in_us(cfg["prep"]["bbox"])
                )
                if usgs_source:
                    expected.add("dem_nad83.tif")
                layer_names = {pair[0]: pair[1] for pair in cfg.get("layers", [])}
                for key in ("Intermediate Contours", "Index Contours"):
                    if key in layer_names:
                        expected.add(layer_names[key])
                expected |= expected_osm_files(data_dir)
                if cfg["prep"].get("census_grid"):
                    expected.add("census_housing.geojson")
                produced = {p.name for p in out.iterdir() if p.is_file()}
                bad = []
                if produced != expected:
                    missing = sorted(expected - produced)
                    extra = sorted(produced - expected)
                    if missing:
                        bad.append(f"missing={missing}")
                    if extra:
                        bad.append(f"extra={extra}")
                passed_files = 0
                for name in sorted(produced & expected):
                    gp = out / name
                    wp = data_dir / name
                    if not wp.exists():
                        bad.append(f"{name}: no committed oracle")
                        continue
                    ok, detail = compare_staged_file(gp, wp)
                    if ok:
                        passed_files += 1
                    else:
                        bad.append(f"{name}: {detail}")
                return slug, passed_files, len(expected), bad
            finally:
                shutil.rmtree(out, ignore_errors=True)

        with ThreadPoolExecutor(max_workers=5) as ex:
            staged_results = list(ex.map(staged_task, stage_areas))
        for slug, passed_files, total, bad in staged_results:
            pc.report_list(f"prep {slug}", bad)
            checks.check(
                f"prep {slug} staged DEM/contours/OSM outputs exact",
                not bad and passed_files == total,
                f"{passed_files}/{total} files "
                "(TIFF metadata/pixels exact, GPKG schema/rows/blobs exact, JSON/GeoJSON bytes exact)",
            )

        # ---------------------------------------------------- cached XML-only OSM replay
        xml_areas = ["rapa_nui", "yosemite", "table_mountain", "niagara_escarpment"]
        yosemite_known_extras = {"os_sites.json", "sites.geojson"}

        def xml_task(slug: str):
            da = data_area_for(slug)
            data_dir = root / "data" / da
            in_dir = work / "xml" / f"{slug}-in"
            out = work / "xml" / slug
            try:
                in_dir.mkdir(parents=True, exist_ok=True)
                xml_files = sorted(data_dir.glob("osm_api_*.xml"))
                for src in xml_files:
                    os.symlink(src, in_dir / src.name)
                rc, out_b, err_b = pc.proc(
                    [
                        str(kit),
                        "prep",
                        slug,
                        "--root",
                        str(root),
                        "--data-dir",
                        str(in_dir),
                        "--out-dir",
                        str(out),
                        "--only",
                        "osm",
                    ]
                )
                if rc != 0:
                    return slug, 0, 0, [f"rc={rc}: {pc.short(err_b)}"], 0
                expected = expected_osm_files(data_dir)
                if slug == "yosemite":
                    expected |= yosemite_known_extras
                produced = {p.name for p in out.iterdir() if p.is_file()}
                bad = []
                if produced != expected:
                    if expected - produced:
                        bad.append(f"missing={sorted(expected - produced)}")
                    if produced - expected:
                        bad.append(f"extra={sorted(produced - expected)}")
                passed_files = 0
                known_extras = 0
                for name in sorted(produced & expected):
                    gp = out / name
                    wp = data_dir / name
                    if not wp.exists():
                        if slug == "yosemite" and name in yosemite_known_extras:
                            known_extras += 1
                            passed_files += 1
                            continue
                        bad.append(f"{name}: no committed oracle")
                        continue
                    if gp.suffix == ".geojson":
                        ok, detail, _ = pc.geojson_pass(
                            gp, wp, coord_tol=1e-12, prop_tol=0.0
                        )
                    else:
                        ok = gp.read_bytes() == wp.read_bytes()
                        detail = "bytes=exact" if ok else "bytes differ"
                    if ok:
                        passed_files += 1
                    else:
                        bad.append(f"{name}: {detail}")
                return slug, passed_files, len(expected), bad, known_extras
            finally:
                shutil.rmtree(out, ignore_errors=True)
                shutil.rmtree(in_dir, ignore_errors=True)

        with ThreadPoolExecutor(max_workers=4) as ex:
            xml_results = list(ex.map(xml_task, xml_areas))
        for slug, passed_files, total, bad, known_extras in xml_results:
            pc.report_list(f"prep XML replay {slug}", bad)
            detail = f"{passed_files}/{total} files"
            if known_extras:
                detail += f" ({known_extras} known sites files absent from committed data)"
            checks.check(
                f"prep XML-only OSM replay {slug}",
                not bad and passed_files == total,
                detail,
            )

        # ---------------------------------------------------- CLI boundaries
        # Live network fetch is now the default when caches/sources are absent.
        # Exercise deterministic failure/guard paths: --skip-osm explicit missing
        # cache error and unreachable live OSM endpoint.
        empty_in = work / "cli-empty-in"
        empty_in.mkdir()
        rc, out_b, err_b = pc.proc(
            [
                str(kit),
                "prep",
                "rapa_nui",
                "--root",
                str(root),
                "--data-dir",
                str(empty_in),
                "--out-dir",
                str(work / "cli-skip-osm-missing"),
                "--only",
                "osm",
                "--skip-osm",
            ]
        )
        osm_err = err_b.decode("utf-8", "replace")
        checks.check(
            "prep --skip-osm missing caches fails explicitly",
            rc != 0 and "missing cached input" in osm_err and "os_lines.json" in osm_err,
            f"exit={rc}",
        )
        env_offline = pc.env_no_pyc()
        env_offline.update({
            "LANDNAV_OSM_API_BASE": "http://127.0.0.1:1/",
            "LANDNAV_FETCH_SLEEP_MS": "0",
        })
        rc, out_b, err_b = pc.proc(
            [
                str(kit),
                "prep",
                "rapa_nui",
                "--root",
                str(root),
                "--data-dir",
                str(empty_in),
                "--out-dir",
                str(work / "cli-missing-osm"),
                "--only",
                "osm",
            ],
            env=env_offline,
        )
        osm_err = err_b.decode("utf-8", "replace")
        checks.check(
            "prep live OSM failure exits clearly when unreachable",
            rc != 0 and ("OSM API failed" in osm_err or "missing cached input" in osm_err),
            f"exit={rc}",
        )

        skip_out = work / "cli-skip-existing"
        skip_out.mkdir(parents=True)
        (skip_out / "dem_source.json").write_text("sentinel")
        (skip_out / "contours20.gpkg").write_text("sentinel")
        rc, out_b, err_b = pc.proc(
            [
                str(kit),
                "prep",
                "monte_capanne",
                "--root",
                str(root),
                "--data-dir",
                str(root / "data" / "monte_capanne"),
                "--out-dir",
                str(skip_out),
                "--only",
                "dem,contours",
                "--skip-existing",
            ]
        )
        sentinels_ok = (
            rc == 0
            and (skip_out / "dem_source.json").read_text() == "sentinel"
            and (skip_out / "contours20.gpkg").read_text() == "sentinel"
            and (skip_out / "dem_wgs84.tif").exists()
        )
        checks.check(
            "prep --skip-existing preserves existing outputs",
            sentinels_ok,
            f"exit={rc}",
        )

        rc, out_b, err_b = pc.proc(
            [
                str(kit),
                "prep",
                "rapa_nui",
                "--root",
                str(root),
                "--data-dir",
                str(root / "data" / "rapa_nui"),
                "--out-dir",
                str(work / "cli-conflict"),
                "--skip-existing",
                "--force",
            ]
        )
        conflict_err = err_b.decode("utf-8", "replace")
        checks.check(
            "prep rejects --skip-existing with --force",
            rc != 0 and "--skip-existing and --force cannot be combined" in conflict_err,
            f"exit={rc}",
        )

    return checks.finish()


if __name__ == "__main__":
    sys.exit(main())
