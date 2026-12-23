#!/usr/bin/env python3
"""Compare map-making speed: legacy Python, canonical Rust, and current Blood Field Kit.

Measured on real `landnav-maps` areas with cached inputs (no network/download time):
  - legacy Python: scripts/prep_area.py + scripts/build_area.py + rustgis-cli layout.export
  - canonical Rust: target/release/landnav prep + build + rustgis-cli layout.export
  - Blood current work: tools/map-run overlap only — landnav-kit geo checks + six terrain
    modes on the prepared DEM. Blood does not yet do OSM/DEM prep, contours, or cartographic
    build/export, so its column is an overlapping-compute comparison, not a full sheet.
  - Optional Rust analyses: landnav geo, science, terrain, viewshed standalone on the same
    prepared data for context.

All writes go to a temporary work directory; `landnav-maps` is never modified.

Usage:
  python3 bench/map_pipeline.py [--slugs rapa_nui,stone_mountain] [--trials 3]
      [--kit /tmp/opencode/bin/landnav-kit] [--out bench/map_pipeline_results.json]
"""
from __future__ import annotations
import argparse
import json
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MODES = ["hillshade", "slope", "aspect", "TRI", "TPI", "roughness"]
DEFAULT_MAPS = Path("/mnt/development/landnav-maps")


def find_kit(explicit):
    for cand in (explicit, "/tmp/opencode/landnav-verify/bin/landnav-kit",
                 "/tmp/opencode/bin/landnav-kit", shutil.which("landnav-kit")):
        if cand and Path(cand).exists():
            return Path(cand)
    raise SystemExit("landnav-kit not found; build it with: blood build landnav_kit.main -o /tmp/opencode/bin/landnav-kit")


def load_config(slug, areas_dir, cache=None):
    cache = cache if cache is not None else {}
    if slug in cache:
        return cache[slug]
    raw = json.loads((areas_dir / f"{slug}.json").read_text(encoding="utf-8"))
    if "extends" in raw:
        base = load_config(raw["extends"], areas_dir, cache)
        merged = deep_merge(base, raw)
    else:
        merged = raw
    cache[slug] = merged
    return merged


def deep_merge(base, override):
    if isinstance(base, dict) and isinstance(override, dict):
        out = dict(base)
        for k, v in override.items():
            if k in out and isinstance(out[k], dict) and isinstance(v, dict):
                out[k] = deep_merge(out[k], v)
            else:
                out[k] = v
        return out
    return override


def run_timed(cmd, cwd=None, timeout=600):
    t0 = time.perf_counter()
    p = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, timeout=timeout)
    dt = time.perf_counter() - t0
    if p.returncode != 0:
        raise RuntimeError(f"command failed ({p.returncode}): {' '.join(map(str, cmd))}\n{p.stdout[-1000:]}\n{p.stderr[-1000:]}")
    return dt, p


def med(values):
    return statistics.median(values)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--slugs", default="rapa_nui,stone_mountain")
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--landnav-maps", default=str(DEFAULT_MAPS))
    ap.add_argument("--kit", default=None)
    ap.add_argument("--out", default=str(HERE / "map_pipeline_results.json"))
    ap.add_argument("--work-dir", default=None)
    ap.add_argument("--keep-work", action="store_true")
    args = ap.parse_args()

    maps = Path(args.landnav_maps).resolve()
    areas = maps / "areas"
    kit = find_kit(args.kit)
    landnav = maps / "target" / "release" / "landnav"
    if not landnav.exists():
        raise SystemExit(f"canonical Rust binary not found: {landnav}")
    if not shutil.which("rustgis-cli"):
        raise SystemExit("rustgis-cli not found on PATH")
    work_root = Path(args.work_dir) if args.work_dir else Path(tempfile.mkdtemp(prefix="map-pipeline-", dir="/tmp/opencode"))
    work_root.mkdir(parents=True, exist_ok=True)

    out = {
        "schema": "blood-landnav-map-pipeline-speed/v1",
        "trials": args.trials,
        "inputs": "cached OSM/DEM inputs copied from landnav-maps/data/<data_area>; no downloads",
        "notes": [
            "Python/Rust totals = prep + build + rustgis-cli layout.export (100 dpi).",
            "Blood overlap = landnav-kit geo audit helpers + six terrain modes on the geographic DEM; no prep/contours/cartography/export.",
            "Rust science/terrain/viewshed are standalone official analyses for context; they warp to the frame CRS and emit different products from Blood's geographic-DEM terrain modes.",
            "Python build calls rustgis-cli map.convertPosition for cartographic projections; Rust computes them in-process.",
        ],
        "slugs": {},
    }

    for slug in [s.strip() for s in args.slugs.split(",") if s.strip()]:
        cfg = load_config(slug, areas)
        data_area = cfg.get("data_area") or slug
        src_data = maps / "data" / data_area
        if not src_data.exists():
            raise SystemExit(f"missing prepared data dir: {src_data}")
        sdir = work_root / slug
        if sdir.exists():
            shutil.rmtree(sdir)
        sdir.mkdir(parents=True)
        py_data = sdir / "py_data"
        rs_data = sdir / "rs_data"
        shutil.copytree(src_data, py_data)
        shutil.copytree(src_data, rs_data)
        dem = py_data / "dem_wgs84.tif"
        layout = cfg["layout"]
        center = cfg["center"]
        zone = int(cfg["zone"])
        hemi = "N" if center["lat"] >= 0 else "S"
        decl = cfg["declination"]
        conv_cfg = float(decl["conv"])
        bodies = {
            "python": {"prep": [], "build": [], "export": [], "total": []},
            "rust": {"prep": [], "build": [], "export": [], "total": []},
            "blood": {"geodetic": [], "terrain": [], "overlap_total": []},
            "rust_analyses": {"geo": [], "science": [], "terrain": [], "viewshed": []},
        }

        # Blood geodetic commands (same calls as tools/map-run/run_map.py)
        geo_cmds = [
            ["geo", "utm", repr(center["lat"]), repr(center["lon"])],
            ["geo", "mgrs", repr(center["lat"]), repr(center["lon"]), "0"],
            ["geo", "mgrs", repr(center["lat"]), repr(center["lon"]), "5"],
            ["geo", "convergence", str(zone), hemi, repr(center["e"]), repr(center["n"])],
            ["geo", "gm", repr(float(decl["decl"])), repr(conv_cfg)],
            ["geo", "dms", repr(center["lon"]), repr(center["lat"])],
        ]
        for label in cfg.get("corner_labels", []):
            geo_cmds.append(["geo", "parse-latlon", label])

        # Determine whether Rust optional terrain/viewshed are configured.
        layer_names = {n for n, _ in cfg.get("layers", [])}
        can_terrain = "Cliffs" in layer_names
        can_viewshed = "Viewshed" in layer_names

        for trial in range(args.trials):
            # ---- legacy Python full pipeline ----
            t_prep, _ = run_timed([sys.executable, str(maps / "scripts" / "prep_area.py"), slug,
                                   "--data-dir", str(py_data)], cwd=maps)
            py_proj = sdir / f"py_{trial}.rgis"
            t_build, _ = run_timed([sys.executable, str(maps / "scripts" / "build_area.py"), slug,
                                    "--data-dir", str(py_data), "--project", str(py_proj)], cwd=maps)
            py_png = sdir / f"py_{trial}.png"
            t_export, _ = run_timed(["rustgis-cli", "run", "--project", str(py_proj), "--cmd",
                                     f'layout.export={{"layout":"{layout}","path":"{py_png}","dpi":100}}'],
                                    cwd=maps)
            bodies["python"]["prep"].append(t_prep)
            bodies["python"]["build"].append(t_build)
            bodies["python"]["export"].append(t_export)
            bodies["python"]["total"].append(t_prep + t_build + t_export)

            # ---- canonical Rust full pipeline ----
            t_prep, _ = run_timed([str(landnav), "prep", slug, "--data-dir", str(rs_data)], cwd=maps)
            rs_proj = sdir / f"rs_{trial}.rgis"
            t_build, _ = run_timed([str(landnav), "build", slug, "--data-dir", str(rs_data),
                                    "--project", str(rs_proj)], cwd=maps)
            rs_png = sdir / f"rs_{trial}.png"
            t_export, _ = run_timed(["rustgis-cli", "run", "--project", str(rs_proj), "--cmd",
                                     f'layout.export={{"layout":"{layout}","path":"{rs_png}","dpi":100}}'],
                                    cwd=maps)
            bodies["rust"]["prep"].append(t_prep)
            bodies["rust"]["build"].append(t_build)
            bodies["rust"]["export"].append(t_export)
            bodies["rust"]["total"].append(t_prep + t_build + t_export)

            # ---- current Blood overlapping work: geodetic helpers + six terrain modes ----
            out_blood = sdir / "blood_out"
            out_blood.mkdir(exist_ok=True)
            t_geo = 0.0
            for c in geo_cmds:
                dt, _ = run_timed([str(kit)] + c)
                t_geo += dt
            t_terr = 0.0
            for mode in MODES:
                dt, _ = run_timed([str(kit), "dem", mode, str(dem), str(out_blood / f"{mode}.tif")])
                t_terr += dt
            bodies["blood"]["geodetic"].append(t_geo)
            bodies["blood"]["terrain"].append(t_terr)
            bodies["blood"]["overlap_total"].append(t_geo + t_terr)

            # ---- standalone Rust analyses on the Rust-prepared data (context) ----
            dt, _ = run_timed([str(landnav), "geo", slug], cwd=maps)
            bodies["rust_analyses"]["geo"].append(dt)
            dt, _ = run_timed([str(landnav), "science", slug, "--data-dir", str(rs_data)], cwd=maps)
            bodies["rust_analyses"]["science"].append(dt)
            if can_terrain:
                dt, _ = run_timed([str(landnav), "terrain", slug, "--data-dir", str(rs_data)], cwd=maps)
                bodies["rust_analyses"]["terrain"].append(dt)
            if can_viewshed:
                dt, _ = run_timed([str(landnav), "viewshed", slug, "--data-dir", str(rs_data)], cwd=maps)
                bodies["rust_analyses"]["viewshed"].append(dt)

        summary = {}
        for group, stages in bodies.items():
            summary[group] = {}
            for stage, times in stages.items():
                if not times:
                    summary[group][stage] = None
                    continue
                summary[group][stage] = {
                    "median_s": med(times),
                    "min_s": min(times),
                    "raw_s": times,
                }
        out["slugs"][slug] = {
            "config": str(areas / f"{slug}.json"),
            "data_area": data_area,
            "dem_cells": None,
            "timings": summary,
        }
        print(f"\n== {slug} ==")
        def show(group, stage, label):
            e = summary[group].get(stage)
            if e:
                print(f"  {label:<38} {e['median_s']:.4f} s   raw={[round(x,3) for x in e['raw_s']]}")
        show("python", "prep", "Python prep")
        show("python", "build", "Python build")
        show("python", "export", "Python export (rustgis 100dpi)")
        show("python", "total", "Python total")
        show("rust", "prep", "Rust prep")
        show("rust", "build", "Rust build")
        show("rust", "export", "Rust export (rustgis 100dpi)")
        show("rust", "total", "Rust total")
        show("blood", "geodetic", "Blood geodetic helpers")
        show("blood", "terrain", "Blood six terrain modes")
        show("blood", "overlap_total", "Blood overlap total (no cartography)")
        show("rust_analyses", "geo", "Rust landnav geo")
        show("rust_analyses", "science", "Rust landnav science")
        show("rust_analyses", "terrain", "Rust landnav terrain")
        show("rust_analyses", "viewshed", "Rust landnav viewshed")

    out_path = Path(args.out)
    out_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"\nWrote {out_path}")
    if not args.keep_work:
        shutil.rmtree(work_root, ignore_errors=True)
    else:
        print(f"Kept work dir {work_root}")


if __name__ == "__main__":
    main()
