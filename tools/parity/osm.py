#!/usr/bin/env python3
"""OSM cache/vector parity gate across every landnav-maps area.

Runs `landnav-kit prep <slug> --only osm` with the read-only committed `data/<area>/`
directories as input, then checks:

* all committed `os_*.json` caches are reproduced byte-identically (195 files);
* every vectorized GeoJSON layer matches the committed file byte-for-byte, or
  semantically with coordinates within 1e-12 deg (the six documented `sites.geojson`
  Python-compound-order cases).

Usage:
  python3 tools/parity/osm.py --kit /tmp/opencode/bin/landnav-kit \\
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
    if not (root / "areas").is_dir() or not (root / "data").is_dir():
        return pc.skip("OSM parity", f"landnav-maps checkout/data absent under {root}")
    if not (root / "scripts" / "area_config.py").is_file():
        return pc.skip("OSM parity", f"official scripts absent under {root}")
    scripts = root / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import area_config  # type: ignore

    slugs = sorted(p.stem for p in (root / "areas").glob("*.json"))
    configs = {s: area_config.load(s, repo_root=root) for s in slugs}
    tasks = []
    for slug in slugs:
        cfg = configs[slug]
        da = str(cfg.get("data_area") or slug)
        data_dir = root / "data" / da
        if expected_osm_files(data_dir):
            tasks.append((slug, da, data_dir))
    if not tasks:
        return pc.skip("OSM parity", "no committed OSM caches found")

    checks = pc.Checks("OSM parity")
    with pc.work_dir(args.work, "landnav-osm-parity-", args.keep_work) as work:
        def task_fn(task):
            slug, da, data_dir = task
            out = work / slug
            out.mkdir(parents=True, exist_ok=True)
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
                        "osm",
                    ]
                )
                if rc != 0:
                    return slug, da, [((da, "*"), False, f"rc={rc}: {pc.short(err_b)}", {})]
                expected = expected_osm_files(data_dir)
                produced = {p.name for p in out.iterdir() if p.is_file()}
                entries = []
                if produced != expected:
                    detail = (
                        f"file set differs (missing={sorted(expected - produced)}, "
                        f"extra={sorted(produced - expected)})"
                    )
                    entries.append(((da, "*"), False, detail, {}))
                for name in sorted(produced & expected):
                    gp = out / name
                    wp = data_dir / name
                    key = (da, name)
                    if name.startswith("os_") and name.endswith(".json"):
                        ok = gp.read_bytes() == wp.read_bytes()
                        entries.append(
                            (key, ok, "cache bytes exact" if ok else "cache bytes differ", {"cache": True})
                        )
                    elif name.endswith(".geojson"):
                        if gp.read_bytes() == wp.read_bytes():
                            entries.append(
                                (
                                    key,
                                    True,
                                    "bytes exact",
                                    {"geojson": True, "bytes": True, "coord": 0.0},
                                )
                            )
                        else:
                            ok, detail, m = pc.geojson_pass(
                                gp, wp, coord_tol=1e-12, prop_tol=0.0
                            )
                            entries.append(
                                (
                                    key,
                                    ok,
                                    detail,
                                    {
                                        "geojson": True,
                                        "bytes": False,
                                        "coord": m["coord_max_diff"],
                                    },
                                )
                            )
                    else:
                        ok = gp.read_bytes() == wp.read_bytes()
                        entries.append(
                            (key, ok, "bytes=exact" if ok else "bytes differ", {})
                        )
                return slug, da, entries
            finally:
                shutil.rmtree(out, ignore_errors=True)

        workers = min(8, max(1, len(tasks)))
        with ThreadPoolExecutor(max_workers=workers) as ex:
            results = list(ex.map(task_fn, tasks))

        # Deduplicate shared data_area outputs across extends/prototype configs.
        cache_ok: set = set()
        cache_expected: set = set()
        geo_ok: set = set()
        geo_expected: set = set()
        geo_bytes_exact: set = set()
        geo_semantic: list = []
        bad = []
        for slug, da, entries in results:
            for key, ok, detail, meta in entries:
                if key[1] == "*":
                    bad.append((slug, detail))
                    continue
                name = key[1]
                if meta.get("cache"):
                    cache_expected.add(key)
                    if ok:
                        cache_ok.add(key)
                    else:
                        bad.append((slug, name, detail))
                elif meta.get("geojson"):
                    geo_expected.add(key)
                    if ok:
                        geo_ok.add(key)
                        if meta.get("bytes"):
                            geo_bytes_exact.add(key)
                        else:
                            geo_semantic.append((key, meta.get("coord", 0.0), detail))
                    else:
                        bad.append((slug, name, detail))
                else:
                    if not ok:
                        bad.append((slug, name, detail))

        # Verify every committed OSM cache/layer under data/ is covered.
        all_expected = set()
        for d in sorted((root / "data").iterdir()):
            if not d.is_dir() or d.name.startswith("_"):
                continue
            for name in expected_osm_files(d):
                all_expected.add((d.name, name))
        missing_coverage = sorted(all_expected - cache_expected - geo_expected)
        pc.report_list("OSM diffs", bad)
        pc.report_list("OSM uncovered committed files", missing_coverage)
        checks.check(
            "os_*.json caches byte-exact",
            not bad
            and not missing_coverage
            and bool(cache_expected)
            and cache_ok == cache_expected,
            f"{len(cache_ok)}/{len(cache_expected)} unique caches",
        )
        max_sem = max((c for _, c, _ in geo_semantic), default=0.0)
        checks.check(
            "vectorized GeoJSON layers exact (bytes or <=1e-12 deg)",
            not bad
            and not missing_coverage
            and bool(geo_expected)
            and geo_ok == geo_expected,
            f"{len(geo_ok)}/{len(geo_expected)} unique layers "
            f"({len(geo_bytes_exact)} byte-exact, "
            f"{len({k for k, _, _ in geo_semantic})} semantic sites, "
            f"max_coord_diff={max_sem:.3g})",
        )

    return checks.finish()


if __name__ == "__main__":
    sys.exit(main())
