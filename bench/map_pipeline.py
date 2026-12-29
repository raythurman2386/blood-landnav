#!/usr/bin/env python3
"""Clean full-pipeline benchmark: legacy Python vs Rust vs Blood.

Each pipeline generates the same map in a fresh isolated scratch checkout from
identical raw source caches, with the same process and external renderer:

    declination -> prep -> build -> 300 DPI rustgis-cli layout.export

What is controlled:
  * Only raw source inputs are copied into each checkout (for SRTM sheets:
    the .hgt/.hgt.gz DEM and OSM core-API XML tiles). No prepared DEM,
    contours, GeoJSON, os_*.json caches or existing project is seeded.
  * `landnav-maps` is read-only; each pipeline gets an identical scratch
    `areas/`, `scripts/`, and `data/<area>/` tree.
  * No network is used: all source caches are local.
  * Each trial uses fresh copies. Pipeline order is rotated through the six
    permutations of Python/Rust/Blood across trials to remove ordering bias.
  * Every stage is timed by wall clock and `/usr/bin/time` (peak RSS and CPU
    user/sys). Outputs are verified for equivalence after each run.
  * `SOURCE_DATE_EPOCH` is fixed for all three pipelines to strip volatile
    ImageMagick PNG date chunks from the declination diagram; pixel content is
    identical and renders are checked byte-for-byte against the repo master.

Usage:
  python3 bench/map_pipeline.py --slug rapa_nui --trials 6 --warmup 1 \
      --kit /tmp/opencode/bin/landnav-kit --out bench/map_pipeline_results.json
"""
from __future__ import annotations

import argparse
import base64
import datetime as _dt
import hashlib
import json
import os
import platform
import shutil
import statistics
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DEFAULT_MAPS = Path("/mnt/development/landnav-maps")
DEFAULT_KIT = Path("/tmp/opencode/bin/landnav-kit")
DEFAULT_OUT = HERE / "map_pipeline_results.json"
PIPELINES = ("python", "rust", "blood")
STAGES = ("declination", "prep", "build", "render")
TIME_BIN = "/usr/bin/time"


# ------------------------------------------------------------------ utilities
def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def png_chunks(data: bytes):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    i = 8
    while i + 8 <= len(data):
        (n,) = struct.unpack(">I", data[i : i + 4])
        typ = data[i + 4 : i + 8]
        payload = data[i + 8 : i + 8 + n]
        yield typ, payload
        i += 12 + n


def png_content_sha256_bytes(data: bytes) -> str:
    """Hash a PNG ignoring volatile ancillary text/time metadata chunks."""
    volatile = {b"tEXt", b"iTXt", b"zTXt", b"tIME"}
    h = hashlib.sha256()
    for typ, payload in png_chunks(data):
        if typ in volatile:
            continue
        h.update(typ)
        h.update(struct.pack(">I", len(payload)))
        h.update(payload)
    return h.hexdigest()


def png_content_sha256_file(path: Path) -> str:
    return png_content_sha256_bytes(path.read_bytes())


def png_info(path: Path):
    data = path.read_bytes()
    for typ, payload in png_chunks(data):
        if typ == b"IHDR":
            w, h = struct.unpack(">II", payload[:8])
            return {"width": w, "height": h, "bytes": len(data),
                    "sha256": sha256_bytes(data),
                    "content_sha256": png_content_sha256_bytes(data)}
    raise ValueError(f"no IHDR in {path}")


def normalize_commands(lines, *, data_dir: Path, scripts_dir: Path, project: Path):
    out = []
    ds, ss = str(data_dir), str(scripts_dir)
    for line in lines:
        line = line.replace(ds, "<DATA>").replace(ss, "<SCRIPTS>")
        if line.startswith("project.save="):
            try:
                name = Path(json.loads(line.split("=", 1)[1]).get("path", "")).name
                line = f'project.save={{"path":"<PROJECT>/{name}"}}'
            except Exception:
                pass
        out.append(line)
    return out


def project_semantic_sha(path: Path) -> str:
    """Project digest with embedded PNG images reduced to pixel-content hash."""
    data = json.loads(path.read_text(encoding="utf-8"))

    def walk(node):
        if isinstance(node, dict):
            img = node.get("image")
            if isinstance(img, str) and len(img) > 80:
                try:
                    raw = base64.b64decode(img, validate=True)
                    if raw[:8] == b"\x89PNG\r\n\x1a\n":
                        node["image"] = "png-content:" + png_content_sha256_bytes(raw)
                except Exception:
                    pass
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)
    blob = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    return sha256_bytes(blob)


def vector_manifest(data_dir: Path, cfg: dict):
    names = set()
    for _layer, filename in cfg.get("layers", []):
        if filename.endswith(".geojson"):
            names.add(filename)
    for cache in ("os_lines.json", "os_water.json", "os_veg.json", "os_buildings.json",
                  "os_places.json", "os_peaks.json"):
        names.add(cache)
    if (cfg.get("prep") or {}).get("sites"):
        names.add("os_sites.json")
    out = {}
    for name in sorted(names):
        path = data_dir / name
        if path.is_file():
            out[name] = {"bytes": path.stat().st_size, "sha256": sha256_file(path)}
    return out


def load_config(slug: str, areas_dir: Path) -> dict:
    cache = {}

    def load_one(s):
        if s in cache:
            return cache[s]
        raw = json.loads((areas_dir / f"{s}.json").read_text(encoding="utf-8"))
        if "extends" in raw:
            base = load_one(raw["extends"])
            merged = json.loads(json.dumps(base))
            for k, v in raw.items():
                if k == "extends":
                    continue
                if isinstance(v, dict) and isinstance(merged.get(k), dict):
                    merged[k].update(v)
                else:
                    merged[k] = v
            cache[s] = merged
            return merged
        cache[s] = raw
        return raw

    cfg = load_one(slug)
    cfg["slug"] = slug
    return cfg


def raw_files_for(maps: Path, data_area: str):
    src = maps / "data" / data_area
    if not src.is_dir():
        raise SystemExit(f"missing prepared data directory: {src}")
    raw = []
    for pattern in ("*.hgt", "*.hgt.gz", "osm_api_*.xml"):
        raw.extend(sorted(p for p in src.glob(pattern) if p.is_file()))
    if not raw:
        raise SystemExit(
            f"{src} has no raw source caches (*.hgt, *.hgt.gz, osm_api_*.xml); "
            "this clean benchmark needs source inputs rather than prepared outputs")
    return raw


def copy_scripts(maps: Path, dest: Path):
    dest.mkdir(parents=True)
    for src in sorted((maps / "scripts").glob("*.py")):
        shutil.copy2(src, dest / src.name)
    profiles = maps / "scripts" / "label_profiles.json"
    if profiles.exists():
        shutil.copy2(profiles, dest / profiles.name)


def make_checkout(template: Path, dest: Path):
    # template holds areas, scripts and raw data; copy to a clean checkout.
    shutil.copytree(template, dest)


def run_timed(cmd, *, cwd: Path, env: dict, timeout: float):
    fd, rss_name = tempfile.mkstemp(prefix="bench-time-", dir="/tmp/opencode")
    os.close(fd)
    rss_path = Path(rss_name)
    try:
        wrapped = [TIME_BIN, "-q", "-f", "%M %U %S", "-o", str(rss_path), *map(str, cmd)]
        t0 = time.perf_counter()
        proc = subprocess.run(wrapped, cwd=str(cwd), env=env, text=True,
                              capture_output=True, timeout=timeout)
        wall = time.perf_counter() - t0
        text = rss_path.read_text().strip() if rss_path.exists() else ""
        parts = text.split()
        rss_kb = int(parts[0]) if len(parts) >= 1 else None
        user_s = float(parts[1]) if len(parts) >= 2 else None
        sys_s = float(parts[2]) if len(parts) >= 3 else None
    finally:
        rss_path.unlink(missing_ok=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"command failed ({proc.returncode}): {' '.join(map(str, cmd))}\n"
            f"stdout tail:\n{proc.stdout[-1500:]}\nstderr tail:\n{proc.stderr[-1500:]}")
    return {
        "wall_s": round(wall, 6),
        "maxrss_kb": rss_kb,
        "user_s": user_s,
        "sys_s": sys_s,
        "cpu_s": round((user_s or 0.0) + (sys_s or 0.0), 6),
        "stdout_tail": proc.stdout[-500:],
        "stderr_tail": proc.stderr[-500:],
    }


def run_pipeline(name: str, *, slug: str, cfg: dict, maps: Path, checkout: Path,
                 kit: Path, landnav: Path, python: str, dpi: int, timeout: float,
                 fixture: Path, canonical_png_sha: str, canonical_decl: dict,
                 canonical_vectors: dict, canonical_project_semantic: str,
                 canonical_vectors_dir: Path):
    data_area = cfg.get("data_area") or slug
    root = checkout
    data_dir = root / "data" / data_area
    scripts = root / "scripts"
    project = root / "projects" / cfg["project"]
    cmds_file = root / "build_commands.txt"
    map_png = root / "maps" / f"{slug}_full.png"
    env = os.environ.copy()
    env.update({
        "LANDNAV_REPO_ROOT": str(root),
        "PYTHONDONTWRITEBYTECODE": "1",
        "SOURCE_DATE_EPOCH": "1700000000",
        "LC_ALL": "C.UTF-8",
        "TZ": "UTC",
    })
    audit_env = os.environ.copy()
    audit_env.update({"PYTHONDONTWRITEBYTECODE": "1", "LC_ALL": "C.UTF-8", "TZ": "UTC"})

    asset = cfg["declination"]["asset"]
    stem = Path(asset).stem
    commands = {
        "declination": {
            "python": [python, root / "scripts/make_declination.py", "--area", slug, "--out", scripts],
            "rust": [landnav, "declination", "--area", slug, "--out", scripts],
            "blood": [kit, "declination", "--root", root, "--area", slug, "--out", scripts],
        }[name],
        "prep": {
            "python": [python, root / "scripts/prep_area.py", slug, "--data-dir", data_dir],
            "rust": [landnav, "prep", slug, "--data-dir", data_dir],
            "blood": [kit, "prep", slug, "--root", root, "--data-dir", data_dir,
                      "--out-dir", data_dir],
        }[name],
        "build": {
            "python": [python, root / "scripts/build_area.py", slug, "--data-dir", data_dir,
                       "--project", project, "--cmds-out", cmds_file],
            "rust": [landnav, "build", slug, "--data-dir", data_dir,
                     "--project", project, "--cmds-out", cmds_file],
            "blood": [kit, "build", slug, "--root", root, "--data-dir", data_dir,
                      "--project", project, "--cmds-out", cmds_file],
        }[name],
        "render": ["rustgis-cli", "run", "--project", project, "--cmd",
                   'layout.export={"layout":%s,"path":%s,"dpi":%d}' % (
                       json.dumps(cfg["layout"]), json.dumps(str(map_png)), dpi)],
    }

    rec = {"pipeline": name, "stages": {}}
    for stage in STAGES:
        rec["stages"][stage] = run_timed(commands[stage], cwd=root, env=env, timeout=timeout)

    # declination outputs
    decl_svg = scripts / f"{stem}.svg"
    decl_png = scripts / f"{stem}.png"
    rec["declination"] = {
        "svg": {"bytes": decl_svg.stat().st_size, "sha256": sha256_file(decl_svg)} if decl_svg.exists() else None,
        "png": png_info(decl_png) if decl_png.exists() else None,
    }

    # prep outputs
    missing_layers = []
    for _layer, filename in cfg.get("layers", []):
        p = data_dir / filename
        if not p.is_file() or p.stat().st_size == 0:
            missing_layers.append(filename)
    vectors = vector_manifest(data_dir, cfg)
    vectors_match_repo = all(
        canonical_vectors.get(n, {}).get("sha256") == meta["sha256"]
        for n, meta in vectors.items()
    ) and set(vectors) == set(canonical_vectors)
    rec["prep"] = {
        "missing_layers": missing_layers,
        "vector_files": len(vectors),
        "vector_digest": sha256_bytes(json.dumps(vectors, sort_keys=True).encode()),
        "vectors_match_repo": vectors_match_repo,
        "dem": {"bytes": (data_dir / "dem_wgs84.tif").stat().st_size} if (data_dir / "dem_wgs84.tif").exists() else None,
        "contours_gpkg": sorted(p.name for p in data_dir.glob("contours*.gpkg")),
    }

    # build outputs
    raw_cmds = cmds_file.read_text(encoding="utf-8").splitlines() if cmds_file.exists() else []
    norm_cmds = normalize_commands(raw_cmds, data_dir=data_dir, scripts_dir=scripts, project=project)
    fixture_lines = fixture.read_text(encoding="utf-8").splitlines() if fixture.exists() else None
    rec["build"] = {
        "project_bytes": project.stat().st_size if project.exists() else None,
        "project_sha256": sha256_file(project) if project.exists() else None,
        "project_semantic_sha256": project_semantic_sha(project) if project.exists() else None,
        "project_matches_repo_semantic": (
            project_semantic_sha(project) == canonical_project_semantic if project.exists() else False),
        "commands": len(norm_cmds),
        "commands_sha256": sha256_bytes("\n".join(norm_cmds).encode()),
        "commands_match_fixture": (norm_cmds == fixture_lines) if fixture_lines is not None else None,
    }

    # audit (outside timed stage; checks project against repo config/checks)
    audit_cmd = [landnav, "verify-pipeline", "--area", slug, "--project", project]
    audit = run_timed(audit_cmd, cwd=maps, env=audit_env, timeout=timeout)
    rec["audit"] = {
        "ok": True,
        "wall_s": audit["wall_s"],
        "last_line": audit["stdout_tail"].strip().splitlines()[-1] if audit["stdout_tail"].strip() else "",
    }

    # render output
    png = png_info(map_png) if map_png.exists() else None
    rec["render"] = {
        "png": png,
        "matches_repo_png": (png["sha256"] == canonical_png_sha) if png else False,
    }

    stage_wall = {s: rec["stages"][s]["wall_s"] for s in STAGES}
    rec["totals"] = {
        "total_s": round(sum(stage_wall.values()), 6),
        "stage_s": stage_wall,
        "peak_rss_kb": max((rec["stages"][s]["maxrss_kb"] or 0) for s in STAGES),
        "cpu_s": round(sum(rec["stages"][s]["cpu_s"] for s in STAGES), 6),
    }
    return rec


def stats(values):
    vals = [float(v) for v in values]
    return {
        "median": round(statistics.median(vals), 6),
        "mean": round(statistics.mean(vals), 6),
        "min": round(min(vals), 6),
        "max": round(max(vals), 6),
        "stdev": round(statistics.stdev(vals), 6) if len(vals) > 1 else 0.0,
        "sum": round(sum(vals), 6),
        "raw": [round(v, 6) for v in vals],
    }


def cmd_version(cmd):
    try:
        p = subprocess.run(cmd, text=True, capture_output=True, timeout=20)
        text = (p.stdout or p.stderr).strip().splitlines()
        return text[0] if text else None
    except Exception:
        return None


def git_info(path: Path):
    def git(*args):
        try:
            p = subprocess.run(["git", "-C", str(path), *args], text=True,
                               capture_output=True, timeout=20)
            return p.stdout.strip() if p.returncode == 0 else None
        except Exception:
            return None
    return {
        "path": str(path),
        "head": git("rev-parse", "--short=12", "HEAD"),
        "dirty": bool(git("status", "--porcelain")),
        "status": git("status", "--short"),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--slug", default="rapa_nui")
    ap.add_argument("--trials", type=int, default=6)
    ap.add_argument("--warmup", type=int, default=1)
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--timeout", type=float, default=600.0)
    ap.add_argument("--landnav-maps", default=str(DEFAULT_MAPS))
    ap.add_argument("--kit", default=str(DEFAULT_KIT))
    ap.add_argument("--landnav", default=None)
    ap.add_argument("--python", default=None)
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--work-dir", default=None)
    ap.add_argument("--keep-work", action="store_true")
    args = ap.parse_args(argv)

    maps = Path(args.landnav_maps).resolve()
    kit = Path(args.kit).resolve()
    landnav = Path(args.landnav).resolve() if args.landnav else (maps / "target/release/landnav").resolve()
    python = args.python or sys.executable
    slug = args.slug
    cfg = load_config(slug, maps / "areas")
    data_area = cfg.get("data_area") or slug
    raw_sources = raw_files_for(maps, data_area)
    fixture = maps / "tests" / "fixtures" / f"{slug}_commands.txt"
    if not kit.is_file():
        raise SystemExit(f"landnav-kit not found: {kit}")
    if not landnav.is_file():
        raise SystemExit(f"landnav not found: {landnav}")
    if not shutil.which("rustgis-cli"):
        raise SystemExit("rustgis-cli not found on PATH")

    work_root = Path(args.work_dir) if args.work_dir else Path(tempfile.mkdtemp(
        prefix=f"clean-bench-{slug}-", dir="/tmp/opencode"))
    work_root.mkdir(parents=True, exist_ok=True)

    # Build a read-only template once, then copy it for every checkout.
    template = work_root / "template"
    (template / "areas").mkdir(parents=True)
    shutil.copy2(maps / "areas" / f"{slug}.json", template / "areas" / f"{slug}.json")
    copy_scripts(maps, template / "scripts")
    tdata = template / "data" / data_area
    tdata.mkdir(parents=True)
    for src in raw_sources:
        shutil.copy2(src, tdata / src.name)
    (template / "projects").mkdir()
    (template / "maps").mkdir()

    raw_manifest = [
        {"name": p.name, "bytes": p.stat().st_size, "sha256": sha256_file(p)}
        for p in raw_sources
    ]

    # canonical reference artifacts (read-only)
    canonical_png = maps / "maps" / f"{slug}_full.png"
    canonical_png_sha = sha256_file(canonical_png) if canonical_png.exists() else None
    canonical_project = maps / "projects" / cfg["project"]
    canonical_project_semantic = project_semantic_sha(canonical_project) if canonical_project.exists() else None
    decl_stem = Path(cfg["declination"]["asset"]).stem
    canonical_decl = {}
    for ext in ("svg", "png"):
        p = maps / "scripts" / f"{decl_stem}.{ext}"
        if p.exists():
            canonical_decl[ext] = {
                "bytes": p.stat().st_size,
                "sha256": sha256_file(p),
                "content_sha256": png_content_sha256_file(p) if ext == "png" else sha256_file(p),
            }
    canonical_vectors = vector_manifest(maps / "data" / data_area, cfg)

    environment = {
        "hostname": platform.node(),
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "python_executable": python,
        "cpu_model": next((line.split(":", 1)[1].strip()
                           for line in Path("/proc/cpuinfo").read_text().splitlines()
                           if line.startswith("model name")), None),
        "cpu_count": os.cpu_count(),
        "memory_total_kb": next((int(line.split()[1])
                                 for line in Path("/proc/meminfo").read_text().splitlines()
                                 if line.startswith("MemTotal:")), None),
        "kernel": platform.release(),
        "landnav_bin": {"path": str(landnav), "sha256": sha256_file(landnav)},
        "landnav_kit": {"path": str(kit), "sha256": sha256_file(kit)},
        "rustgis_cli": shutil.which("rustgis-cli"),
        "magick": cmd_version(["magick", "-version"]),
        "gnu_time": cmd_version([TIME_BIN, "--version"]),
        "landnav_maps_git": git_info(maps),
        "blood_git": git_info(ROOT),
        "notes": [
            "SOURCE_DATE_EPOCH=1700000000 set for all pipelines to make ImageMagick PNG date chunks deterministic; declination pixels are unaffected.",
            "PYTHONDONTWRITEBYTECODE=1 and fresh checkout per pipeline per trial; raw source caches only, no network.",
            "Peak RSS and CPU user/sys are reported by GNU /usr/bin/time for each top-level stage command.",
        ],
    }

    orders = [
        ("python", "rust", "blood"),
        ("python", "blood", "rust"),
        ("rust", "python", "blood"),
        ("rust", "blood", "python"),
        ("blood", "python", "rust"),
        ("blood", "rust", "python"),
    ]

    def run_one(name, order_index, trial_label):
        checkout = work_root / f"{trial_label}-{name}"
        if checkout.exists():
            shutil.rmtree(checkout)
        make_checkout(template, checkout)
        try:
            return run_pipeline(
                name, slug=slug, cfg=cfg, maps=maps, checkout=checkout, kit=kit,
                landnav=landnav, python=python, dpi=args.dpi, timeout=args.timeout,
                fixture=fixture, canonical_png_sha=canonical_png_sha,
                canonical_decl=canonical_decl, canonical_vectors=canonical_vectors,
                canonical_project_semantic=canonical_project_semantic,
                canonical_vectors_dir=maps / "data" / data_area,
            )
        finally:
            if not args.keep_work:
                shutil.rmtree(checkout, ignore_errors=True)

    # Warm-up (discarded): exercises tool/file/page caches once for each pipeline.
    for i in range(args.warmup):
        for name in orders[i % len(orders)]:
            run_one(name, i, f"warmup{i+1}")

    trials_rec = []
    all_checks_ok = True
    for ti in range(args.trials):
        order = orders[ti % len(orders)]
        print(f"trial {ti + 1}/{args.trials}: order={order}", flush=True)
        recs = {}
        for name in order:
            rec = run_one(name, ti, f"trial{ti + 1}")
            recs[name] = rec
            print(f"  {name:6} total={rec['totals']['total_s']:.3f}s "
                  f"decl={rec['stages']['declination']['wall_s']:.3f} "
                  f"prep={rec['stages']['prep']['wall_s']:.3f} "
                  f"build={rec['stages']['build']['wall_s']:.3f} "
                  f"render={rec['stages']['render']['wall_s']:.3f} "
                  f"peakRSS={rec['totals']['peak_rss_kb']}KB", flush=True)

        def same(path_fn):
            vals = []
            for n in PIPELINES:
                try:
                    vals.append(path_fn(recs[n]))
                except Exception:
                    vals.append(None)
            return len(set(vals)) == 1 and vals[0] is not None

        checks = {
            "declination_svg_equal": same(lambda r: r["declination"]["svg"]["sha256"] if r["declination"]["svg"] else None),
            "declination_png_content_equal": same(lambda r: r["declination"]["png"]["content_sha256"] if r["declination"]["png"] else None),
            "declination_svg_matches_repo": all(
                recs[n]["declination"]["svg"]["sha256"] == canonical_decl.get("svg", {}).get("sha256")
                for n in PIPELINES),
            "declination_png_content_matches_repo": all(
                recs[n]["declination"]["png"]["content_sha256"] == canonical_decl.get("png", {}).get("content_sha256")
                for n in PIPELINES),
            "prep_vectors_equal": same(lambda r: r["prep"]["vector_digest"]),
            "prep_vectors_match_repo": all(recs[n]["prep"]["vectors_match_repo"] for n in PIPELINES),
            "prep_layers_present": all(not recs[n]["prep"]["missing_layers"] for n in PIPELINES),
            "commands_equal": same(lambda r: r["build"]["commands_sha256"]),
            "commands_match_fixture": all(recs[n]["build"]["commands_match_fixture"] is True for n in PIPELINES),
            "project_semantic_equal": same(lambda r: r["build"]["project_semantic_sha256"]),
            "project_semantic_matches_repo": all(recs[n]["build"]["project_matches_repo_semantic"] for n in PIPELINES),
            "project_bytes_equal": same(lambda r: r["build"]["project_sha256"]),
            "render_png_equal": same(lambda r: r["render"]["png"]["sha256"] if r["render"]["png"] else None),
            "render_png_matches_repo": all(recs[n]["render"]["matches_repo_png"] for n in PIPELINES),
            "audits_pass": all(recs[n]["audit"]["ok"] for n in PIPELINES),
        }
        trial_ok = all(checks.values())
        all_checks_ok &= trial_ok
        trials_rec.append({"trial": ti + 1, "order": list(order),
                           "pipelines": recs, "checks": checks, "ok": trial_ok})
        if not trial_ok:
            print("  CHECKS:", {k: v for k, v in checks.items() if not v}, flush=True)

    summary = {}
    for name in PIPELINES:
        stage_stats = {}
        for stage in STAGES:
            stage_stats[stage] = {
                "wall_s": stats([t["pipelines"][name]["stages"][stage]["wall_s"] for t in trials_rec]),
                "maxrss_kb": stats([t["pipelines"][name]["stages"][stage]["maxrss_kb"] or 0 for t in trials_rec]),
                "cpu_s": stats([t["pipelines"][name]["stages"][stage]["cpu_s"] for t in trials_rec]),
            }
        stage_stats["total"] = {
            "wall_s": stats([t["pipelines"][name]["totals"]["total_s"] for t in trials_rec]),
            "cpu_s": stats([t["pipelines"][name]["totals"]["cpu_s"] for t in trials_rec]),
            "peak_rss_kb": stats([t["pipelines"][name]["totals"]["peak_rss_kb"] for t in trials_rec]),
        }
        summary[name] = stage_stats

    med_total = {n: summary[n]["total"]["wall_s"]["median"] for n in PIPELINES}
    sum_total = {n: summary[n]["total"]["wall_s"]["sum"] for n in PIPELINES}
    speedups = {
        "median": {
            "python/rust": round(med_total["python"] / med_total["rust"], 3) if med_total["rust"] else None,
            "python/blood": round(med_total["python"] / med_total["blood"], 3) if med_total["blood"] else None,
            "rust/blood": round(med_total["rust"] / med_total["blood"], 3) if med_total["blood"] else None,
        },
        "sum": {
            "python/rust": round(sum_total["python"] / sum_total["rust"], 3) if sum_total["rust"] else None,
            "python/blood": round(sum_total["python"] / sum_total["blood"], 3) if sum_total["blood"] else None,
            "rust/blood": round(sum_total["rust"] / sum_total["blood"], 3) if sum_total["blood"] else None,
        },
    }
    result = {
        "schema": "blood-landnav-clean-full-pipeline-benchmark/v1",
        "generated_at_utc": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "slug": slug,
        "process": ["declination", "prep", "build", "render_300dpi"],
        "trials": args.trials,
        "warmup": args.warmup,
        "dpi": args.dpi,
        "inputs": {
            "raw_source_files": raw_manifest,
            "raw_file_count": len(raw_manifest),
            "raw_total_bytes": sum(x["bytes"] for x in raw_manifest),
            "landnav_maps": str(maps),
            "prepared_data_seeded": False,
            "network": "none (local raw caches only)",
        },
        "environment": environment,
        "methodology": {
            "scratch_checkout": "fresh copy per pipeline per trial (areas, .py scripts, raw data only)",
            "order": "six pipeline-order permutations cycled across trials; discarded warmup round",
            "timing": "wall clock per stage; GNU /usr/bin/time peak RSS and user/sys CPU",
            "total": "sum of declination + prep + build + render wall times per trial",
            "canonical_comparison": "final PNG and declination SVG/PNG pixel content plus audit against landnav-maps",
            "source_date_epoch": "1700000000 for deterministic ImageMagick PNG metadata",
        },
        "canonical_reference": {
            "project": str(canonical_project),
            "project_semantic_sha256": canonical_project_semantic,
            "map_png_sha256": canonical_png_sha,
            "declination": canonical_decl,
            "vector_files": len(canonical_vectors),
        },
        "trials_records": trials_rec,
        "summary": {
            "pipelines": summary,
            "speedups": speedups,
            "equivalence": {
                "all_trials_ok": all_checks_ok,
                "checks_by_trial": [t["checks"] for t in trials_rec],
            },
        },
    }
    out_path = Path(args.out)
    out_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"\nwrote {out_path}")
    print("medians (s):", {n: round(med_total[n], 3) for n in PIPELINES})
    print("speedups (median):", speedups["median"])
    print("all equivalence checks ok:", all_checks_ok)
    if not args.keep_work:
        shutil.rmtree(work_root, ignore_errors=True)
    return 0 if all_checks_ok else 1


if __name__ == "__main__":
    sys.exit(main())
