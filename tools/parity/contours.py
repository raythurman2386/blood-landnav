#!/usr/bin/env python3
"""Contour/GeoPackage parity gate across every configured landnav-maps area.

Runs `landnav-kit contours <dem> --interval M --index-levels ... --out ... --index-out ...`
for each area config (resolving `extends`/defaults via the official read-only
`area_config` module) and compares schema, rows, attributes, geometry blobs and the compressed R-tree
spatial index (extension row, shadow tables, triggers, packed tree, bbox queries)
against the committed `data/<area>/contours*.gpkg` files.  Unreferenced legacy contour files in
the maps checkout are reported but not required by current configs.

Usage:
  python3 tools/parity/contours.py --kit /tmp/opencode/bin/landnav-kit \\
      --landnav-maps /mnt/development/landnav-maps
"""
from __future__ import annotations

import argparse
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import parity_common as pc  # noqa: E402


def fmt_num(value) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def main() -> int:
    ap = pc.add_common_args(argparse.ArgumentParser(description=__doc__))
    args = ap.parse_args()
    kit = Path(args.kit).resolve()
    root = Path(args.landnav_maps).resolve()
    if not kit.is_file():
        print(f"FAIL: landnav-kit binary not found: {kit} (pass --kit)", file=sys.stderr)
        return 2
    if not (root / "areas").is_dir() or not (root / "data").is_dir():
        return pc.skip("contours parity", f"landnav-maps checkout/data absent under {root}")
    if not (root / "scripts" / "area_config.py").is_file():
        return pc.skip("contours parity", f"official scripts absent under {root}")
    scripts = root / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import area_config  # type: ignore

    tasks = []
    for p in sorted((root / "areas").glob("*.json")):
        slug = p.stem
        try:
            cfg = area_config.load(slug, repo_root=root)
        except Exception as exc:
            print(f"FAIL: load area config {slug}: {exc}", file=sys.stderr)
            return 2
        prep = cfg["prep"]
        interval = prep.get("interval")
        levels = prep.get("index_levels")
        if not interval or not levels:
            continue
        layer_names = {pair[0]: pair[1] for pair in cfg.get("layers", [])}
        if "Intermediate Contours" not in layer_names or "Index Contours" not in layer_names:
            continue
        da = cfg.get("data_area") or slug
        src = root / "data" / da / (
            "dem_ft.tif" if prep.get("units") == "feet" else "dem_wgs84.tif"
        )
        if not src.is_file():
            print(f"FAIL: contour source missing for {slug}: {src}", file=sys.stderr)
            return 2
        tasks.append(
            (
                slug,
                da,
                src,
                fmt_num(interval),
                ",".join(fmt_num(v) for v in levels),
                layer_names["Intermediate Contours"],
                layer_names["Index Contours"],
            )
        )

    if not tasks:
        return pc.skip("contours parity", "no configured contour layers found")

    checks = pc.Checks("Contour parity")
    with pc.work_dir(args.work, "landnav-contours-parity-", args.keep_work) as work:
        def task_fn(task):
            slug, da, src, interval, levels, out_i_name, out_x_name = task
            out = work / slug
            out.mkdir(parents=True, exist_ok=True)
            try:
                rc, out_b, err_b = pc.proc(
                    [
                        str(kit),
                        "contours",
                        str(src),
                        "--interval",
                        interval,
                        "--index-levels",
                        levels,
                        "--out",
                        str(out / out_i_name),
                        "--index-out",
                        str(out / out_x_name),
                    ]
                )
                if rc != 0:
                    return slug, da, [(out_i_name, False, f"rc={rc}: {pc.short(err_b)}")]
                results = []
                for name in (out_i_name, out_x_name):
                    gp = out / name
                    wp = root / "data" / da / name
                    if not wp.is_file():
                        results.append((name, False, f"no committed oracle: {wp}"))
                        continue
                    if not gp.is_file():
                        results.append((name, False, "output missing"))
                        continue
                    ok, detail = pc.gpkg_pass(gp, wp)
                    results.append((name, ok, detail))
                return slug, da, results
            finally:
                shutil.rmtree(out, ignore_errors=True)

        workers = min(8, max(1, len(tasks)))
        with ThreadPoolExecutor(max_workers=workers) as ex:
            results = list(ex.map(task_fn, tasks))

        bad = []
        unique_ok = set()
        unique_expected = set()
        for slug, da, rows in results:
            for name, ok, detail in rows:
                unique_expected.add((da, name))
                if ok:
                    unique_ok.add((da, name))
                else:
                    bad.append((slug, name, detail))
        pc.report_list("contour diffs", bad)
        all_oracle = {
            (p.parent.name, p.name)
            for p in (root / "data").glob("*/contours*.gpkg")
        }
        unreferenced = sorted(all_oracle - unique_expected)
        checks.check(
            "contour GeoPackages schema/features/attributes/geometry blobs/R-tree exact",
            not bad and unique_ok == unique_expected,
            f"{len(unique_ok)}/{len(unique_expected)} unique committed GPKGs "
            f"({len(tasks) * 2} config outputs; "
            f"{len(unreferenced)} unreferenced legacy committed maps files)",
        )

    return checks.finish()


if __name__ == "__main__":
    sys.exit(main())
