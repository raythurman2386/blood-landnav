#!/usr/bin/env python3
"""Analysis-stage parity gate against the fresh official Rust `landnav` binary.

Compares `landnav-kit prep --only hydro,terrain,viewshed` on `stone_mountain` and
`--only science` on `rapa_nui` / `stone_mountain` with fresh outputs computed at runtime
by the read-only official `landnav-maps/target/release/landnav` binary in temp dirs.
All temp inputs/outputs live under `--work` (auto-removed).

Tolerances: TIFF metadata exact; Float32 rasters abs 1e-3 + rel 1e-5 (Float64 abs 1e-6
+ rel 1e-9), Byte/Int exact; stats/GeoJSON JSON keys exact, numeric values within
1e-12; GeoJSON coordinates within 1e-12 deg. Science on `rapa_nui` is raster-exact.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import parity_common as pc  # noqa: E402

STONE_ANALYSES = {
    "hydro": [
        "hydro_basins.geojson",
        "hydro_flow_accum.tif",
        "hydro_hand.tif",
        "hydro_stats.json",
        "hydro_streams.geojson",
        "hydro_twi.tif",
    ],
    "terrain": [
        "terrain_aspect.tif",
        "terrain_cliffs.geojson",
        "terrain_slope.tif",
        "terrain_stats.json",
        "terrain_tri.tif",
    ],
    "viewshed": [
        "viewshed.tif",
        "viewshed_stats.json",
        "viewshed_visible.geojson",
    ],
}

SCIENCE_FILES = [
    "science_cti.tif",
    "science_curvature.tif",
    "science_depressions.geojson",
    "science_fill_depth.tif",
    "science_hillshade.tif",
    "science_spi.tif",
    "science_stats.json",
    "science_tpi.tif",
]


def compare_tif(got: Path, want: Path, *, exact: bool = False):
    if pc.oracle_tiff is None:
        return False, "oracle_tiff unavailable"
    meta = pc.oracle_tiff.read_tiff_bytes(got.read_bytes())
    dtype = meta.get("data_type")
    if exact or dtype not in ("Float32", "Float64"):
        abs_tol, rel_tol = 0.0, 0.0
    elif dtype == "Float32":
        abs_tol, rel_tol = 1e-3, 1e-5
    else:
        abs_tol, rel_tol = 1e-6, 1e-9
    m = pc.tiff_metrics(got, want, abs_tol=abs_tol, rel_tol=rel_tol)
    ok = m["metadata_equal"] and m["tol_diffs"] == 0
    detail = (
        f"meta={'ok' if m['metadata_equal'] else 'DIFF'}, "
        f"diffs={m['value_diffs']}/{m['cells']}, "
        f"max_abs={m['max_abs']:.3g}, max_rel={m['max_rel']:.3g}"
    )
    if m["tol_diffs"]:
        detail += f", over_tol={m['tol_diffs']}"
    return ok, detail


def main() -> int:
    ap = pc.add_common_args(argparse.ArgumentParser(description=__doc__))
    args = ap.parse_args()
    kit = Path(args.kit).resolve()
    root = Path(args.landnav_maps).resolve()
    if not kit.is_file():
        print(f"FAIL: landnav-kit binary not found: {kit} (pass --kit)", file=sys.stderr)
        return 2
    if not (root / "areas").is_dir() or not (root / "data").is_dir():
        return pc.skip("analyses parity", f"landnav-maps checkout/data absent under {root}")
    official = root / "target" / "release" / "landnav"
    if not official.is_file():
        return pc.skip("analyses parity", f"official Rust landnav binary absent: {official}")

    checks = pc.Checks("Analyses parity")
    with pc.work_dir(args.work, "landnav-analyses-parity-", args.keep_work) as work:
        def run_kit_prep(slug: str, out: Path, only: str):
            rc, out_b, err_b = pc.proc(
                [
                    str(kit),
                    "prep",
                    slug,
                    "--root",
                    str(root),
                    "--data-dir",
                    str(root / "data" / slug),
                    "--out-dir",
                    str(out),
                    "--only",
                    only,
                ]
            )
            return rc, err_b

        def run_official(subcmd: str, slug: str, data_dir: Path):
            return pc.proc(
                [str(official), subcmd, slug, "--data-dir", str(data_dir)],
                cwd=root,
            )

        def compare_files(
            label: str,
            kit_dir: Path,
            ref_dir: Path,
            expected: list[str],
            *,
            exact_tifs: bool = False,
            check_set: bool = True,
        ):
            produced = {p.name for p in kit_dir.iterdir() if p.is_file()}
            exp_set = set(expected)
            bad = []
            if check_set and produced != exp_set:
                if exp_set - produced:
                    bad.append(f"missing outputs: {sorted(exp_set - produced)}")
                if produced - exp_set:
                    bad.append(f"extra outputs: {sorted(produced - exp_set)}")
            details = []
            for name in expected:
                gp = kit_dir / name
                wp = ref_dir / name
                if not gp.is_file():
                    bad.append(f"{name}: missing kit output")
                    continue
                if not wp.is_file():
                    bad.append(f"{name}: missing fresh official output")
                    continue
                if name.endswith(".tif"):
                    ok, detail = compare_tif(gp, wp, exact=exact_tifs)
                elif name.endswith(".json"):
                    # 0.0.26 std.f64 trig/log are correctly rounded within 0.5 ulp,
                    # while Rust libm can differ by 1 ulp on observer coordinates.
                    ok, detail = pc.json_pass(
                        gp, wp, num_tol=1e-12, rel_tol=1e-15, key_order=True
                    )
                elif name.endswith(".geojson"):
                    ok, detail, _ = pc.geojson_pass(
                        gp, wp, coord_tol=1e-12, prop_tol=1e-12
                    )
                else:
                    ok = gp.read_bytes() == wp.read_bytes()
                    detail = "bytes=exact" if ok else "bytes differ"
                if not ok:
                    bad.append(f"{name}: {detail}")
                elif name.endswith(".tif"):
                    details.append(f"{name} {detail}")
            pc.report_list(label, bad)
            checks.check(
                f"analysis {label}",
                not bad,
                f"{len(expected) - len([b for b in bad if ': ' in b and not b.startswith('missing outputs') and not b.startswith('extra outputs')])}/{len(expected)} files "
                + ("; " + "; ".join(details[:2]) if details else ""),
            )

        # ---------------------------------------------------- stone_mountain analyses
        stone_data = root / "data" / "stone_mountain"
        stone_kit = work / "stone_kit"
        stone_ref = work / "stone_ref"
        stone_ref.mkdir(parents=True)
        shutil.copy2(stone_data / "dem_wgs84.tif", stone_ref / "dem_wgs84.tif")
        if (stone_data / "peaks.geojson").is_file():
            shutil.copy2(stone_data / "peaks.geojson", stone_ref / "peaks.geojson")
        rc_k, err_k = run_kit_prep("stone_mountain", stone_kit, "hydro,terrain,viewshed")
        if rc_k != 0:
            checks.check(
                "analysis stone_mountain prep hydro/terrain/viewshed",
                False,
                f"kit prep rc={rc_k}: {pc.short(err_k)}",
            )
        else:
            for subcmd in ("hydro", "terrain", "viewshed"):
                rc_o, out_o, err_o = run_official(subcmd, "stone_mountain", stone_ref)
                if rc_o != 0:
                    checks.check(
                        f"analysis stone_mountain {subcmd}",
                        False,
                        f"official {subcmd} rc={rc_o}: {pc.short(err_o)}",
                    )
            all_stone_expected = {
                name for files in STONE_ANALYSES.values() for name in files
            }
            stone_produced = {
                p.name for p in stone_kit.iterdir() if p.is_file()
            }
            checks.check(
                "analysis stone_mountain output file set exact",
                stone_produced == all_stone_expected,
                f"{len(stone_produced)}/{len(all_stone_expected)} files",
            )
            for group, files in STONE_ANALYSES.items():
                compare_files(
                    f"stone_mountain {group} vs fresh official Rust",
                    stone_kit,
                    stone_ref,
                    files,
                    check_set=False,
                )

        # ---------------------------------------------------- rapa_nui science
        rapa_data = root / "data" / "rapa_nui"
        rapa_kit = work / "rapa_science_kit"
        rapa_ref = work / "rapa_science_ref"
        rapa_ref.mkdir(parents=True)
        shutil.copy2(rapa_data / "dem_wgs84.tif", rapa_ref / "dem_wgs84.tif")
        rc_k, err_k = run_kit_prep("rapa_nui", rapa_kit, "science")
        rc_o, out_o, err_o = (
            run_official("science", "rapa_nui", rapa_ref)
            if rc_k == 0
            else (None, b"", b"")
        )
        if rc_k != 0:
            checks.check(
                "analysis rapa_nui science vs fresh official Rust",
                False,
                f"kit prep rc={rc_k}: {pc.short(err_k)}",
            )
        elif rc_o != 0:
            checks.check(
                "analysis rapa_nui science vs fresh official Rust",
                False,
                f"official science rc={rc_o}: {pc.short(err_o)}",
            )
        else:
            compare_files(
                "rapa_nui science vs fresh official Rust (exact rasters)",
                rapa_kit,
                rapa_ref,
                SCIENCE_FILES,
                exact_tifs=True,
            )

        # ---------------------------------------------------- stone_mountain science
        stone_sci_kit = work / "stone_science_kit"
        stone_sci_ref = work / "stone_science_ref"
        stone_sci_ref.mkdir(parents=True)
        shutil.copy2(stone_data / "dem_wgs84.tif", stone_sci_ref / "dem_wgs84.tif")
        rc_k, err_k = run_kit_prep("stone_mountain", stone_sci_kit, "science")
        rc_o, out_o, err_o = (
            run_official("science", "stone_mountain", stone_sci_ref)
            if rc_k == 0
            else (None, b"", b"")
        )
        if rc_k != 0:
            checks.check(
                "analysis stone_mountain science vs fresh official Rust",
                False,
                f"kit prep rc={rc_k}: {pc.short(err_k)}",
            )
        elif rc_o != 0:
            checks.check(
                "analysis stone_mountain science vs fresh official Rust",
                False,
                f"official science rc={rc_o}: {pc.short(err_o)}",
            )
        else:
            compare_files(
                "stone_mountain science vs fresh official Rust (Float32 tolerance)",
                stone_sci_kit,
                stone_sci_ref,
                SCIENCE_FILES,
                exact_tifs=False,
            )

    return checks.finish()


if __name__ == "__main__":
    sys.exit(main())
