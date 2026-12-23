#!/usr/bin/env python3
"""Three-way map build comparison: legacy Python vs pure Rust vs pure Blood + rustgis-cli.

Reads `/mnt/development/landnav-maps` READ-ONLY and builds each selected area in
isolated scratch directories (never writes into the official repo):

  1. legacy Python: `scripts/build_area.py <slug> --data-dir ... --project ... --cmds-out ...`
  2. pure Rust:     `target/release/landnav build <slug> ...`
  3. Blood/RustGIS: `landnav-kit build <slug> --root ... --data-dir ... --project ... --cmds-out ...`
     (pure-Blood command stream; `rustgis-cli` saves the `.rgis`; Blood portabilizes it)

For every slug it compares:
- normalized command streams (all three, plus the golden fixture when present)
- saved project bytes (SHA-256) and sizes
- official `landnav verify-pipeline --area --project --reference` audit + structural diff
- optional 300 DPI layout export (`--render`) pixel comparison
- stage wall-clock timings.

Usage:
  python3 tools/map-run/three_way.py --kit /tmp/opencode/bin/landnav-kit \
      --slugs rapa_nui,stone_mountain --out /tmp/opencode/three-way
  python3 tools/map-run/three_way.py --kit /tmp/opencode/bin/landnav-kit --all --render
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
from run_map import load_config  # noqa: E402

DEFAULT_MAPS = Path("/mnt/development/landnav-maps")
DEFAULT_KIT = Path("/tmp/opencode/bin/landnav-kit")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_timed(cmd, *, env=None, timeout=600):
    t0 = time.perf_counter()
    p = subprocess.run(cmd, env=env, text=True, capture_output=True, timeout=timeout)
    return p, (time.perf_counter() - t0) * 1000.0


def normalize_cmds(lines, *, data_dir: Path, scripts_dir: Path, project_path: Path) -> list[str]:
    ds = str(data_dir)
    ss = str(scripts_dir)
    out = []
    for line in lines:
        line = line.replace(ds, "<DATA>")
        line = line.replace(ss, "<SCRIPTS>")
        if line.startswith("project.save="):
            try:
                payload = json.loads(line.split("=", 1)[1])
                name = Path(str(payload.get("path", ""))).name
                line = 'project.save={"path":"<PROJECT>/%s"}' % name
            except Exception:
                pass
        out.append(line)
    return out


def slug_list(maps: Path, slugs_arg: str | None):
    if slugs_arg:
        return [s.strip() for s in slugs_arg.split(",") if s.strip()]
    fixtures = maps / "tests" / "fixtures"
    return sorted(p.name[: -len("_commands.txt")] for p in fixtures.glob("*_commands.txt"))


def pipeline_build(name, slug, cfg, maps, kit, work, snapshot, *, env, timeout):
    """Build one pipeline against a real (non-symlink) scratch copy of the prepared data,
    then move the resulting .rgis into its own snapshot dir with a sibling data symlink."""
    spec = cfg["project"]
    data_area = cfg.get("data_area") or slug
    src_data = maps / "data" / data_area
    if not src_data.exists():
        raise FileNotFoundError(f"missing prepared data dir: {src_data}")
    work_data = work / "data" / data_area
    if not work_data.exists():
        work_data.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src_data, work_data)
    (work / "projects").mkdir(parents=True, exist_ok=True)
    work_project = work / "projects" / spec
    if work_project.exists():
        work_project.unlink()
    cmds_out = work / f"{name}_commands.txt"
    if cmds_out.exists():
        cmds_out.unlink()
    if name == "python":
        cmd = [
            sys.executable, str(maps / "scripts" / "build_area.py"), slug,
            "--data-dir", str(work_data), "--project", str(work_project),
            "--cmds-out", str(cmds_out),
        ]
    elif name == "rust":
        cmd = [
            str(maps / "target" / "release" / "landnav"), "build", slug,
            "--data-dir", str(work_data), "--project", str(work_project),
            "--cmds-out", str(cmds_out),
        ]
    elif name == "blood":
        cmd = [
            str(kit), "build", slug, "--root", str(maps),
            "--data-dir", str(work_data), "--project", str(work_project),
            "--cmds-out", str(cmds_out),
        ]
    else:
        raise ValueError(name)
    p, ms = run_timed(cmd, env=env, timeout=timeout)
    if snapshot.exists():
        shutil.rmtree(snapshot)
    (snapshot / "projects").mkdir(parents=True)
    (snapshot / "data").mkdir(parents=True)
    (snapshot / "data" / data_area).symlink_to(src_data, target_is_directory=True)
    snap_project = snapshot / "projects" / spec
    if work_project.exists():
        shutil.copy2(work_project, snap_project)
    rec = {
        "pipeline": name,
        "cmd": cmd,
        "exit": p.returncode,
        "ms": round(ms, 2),
        "stdout_tail": p.stdout[-2000:],
        "stderr_tail": p.stderr[-2000:],
        "project": str(snap_project),
        "work_project": str(work_project),
        "cmds_file": str(cmds_out),
        "project_exists": snap_project.exists(),
    }
    if snap_project.exists():
        rec["project_bytes"] = snap_project.stat().st_size
        rec["project_sha256"] = sha256_file(snap_project)
    if cmds_out.exists():
        lines = cmds_out.read_text(encoding="utf-8").splitlines()
        rec["commands"] = len(lines)
        rec["commands_normalized"] = normalize_cmds(
            lines, data_dir=work_data, scripts_dir=maps / "scripts", project_path=work_project
        )
    return rec


def check_reference(maps, slug, project, reference, timeout):
    if not project.exists():
        return {"ok": False, "detail": "project missing"}
    cmd = [
        str(maps / "target" / "release" / "landnav"), "verify-pipeline",
        "--area", slug, "--project", str(project), "--reference", str(reference),
    ]
    p, ms = run_timed(cmd, timeout=timeout)
    text = p.stdout + p.stderr
    identical = "structural diff" in text and "identical" in text.split("structural diff", 1)[1].splitlines()[0]
    return {
        "ok": p.returncode == 0 and identical,
        "exit": p.returncode,
        "structural_identical": identical,
        "ms": round(ms, 2),
        "output_tail": text[-2000:],
    }


def render_sheet(maps, cfg, project, out_png, timeout):
    if out_png.exists():
        out_png.unlink()
    cmd = [
        "rustgis-cli", "run", "--project", str(project),
        "--cmd", 'layout.export={"layout":%s,"path":%s,"dpi":300}' % (
            json.dumps(cfg["layout"]), json.dumps(str(out_png))),
    ]
    p, ms = run_timed(cmd, timeout=timeout)
    rec = {
        "ok": p.returncode == 0 and out_png.exists(),
        "exit": p.returncode,
        "ms": round(ms, 2),
        "png": str(out_png),
        "stderr_tail": p.stderr[-1000:],
    }
    if out_png.exists():
        rec["bytes"] = out_png.stat().st_size
        rec["sha256"] = sha256_file(out_png)
        try:
            ident = subprocess.run(
                ["magick", "identify", "-format", "%wx%h", str(out_png)],
                text=True, capture_output=True, timeout=60,
            )
            rec["dimensions"] = ident.stdout.strip()
        except Exception:
            pass
    return rec


def image_diff(a: Path, b: Path):
    if not a.exists() or not b.exists():
        return {"ok": False, "detail": "missing png"}
    if sha256_file(a) == sha256_file(b):
        return {"ok": True, "ae": 0, "identical_bytes": True}
    p = subprocess.run(
        ["magick", "compare", "-metric", "AE", str(a), str(b), "null:"],
        text=True, capture_output=True, timeout=120,
    )
    ae = (p.stderr or p.stdout).strip().split()[0] if (p.stderr or p.stdout).strip() else "unknown"
    return {"ok": p.returncode == 0 and ae == "0", "ae": ae, "identical_bytes": False}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--landnav-maps", default=str(DEFAULT_MAPS))
    ap.add_argument("--kit", default=str(DEFAULT_KIT))
    ap.add_argument("--slugs", default=None, help="comma-separated slugs (default: all golden fixture slugs)")
    ap.add_argument("--all", action="store_true", help="all golden fixture slugs (default when --slugs omitted)")
    ap.add_argument("--out", default="/tmp/opencode/three-way")
    ap.add_argument("--render", action="store_true", help="also export 300 DPI PNGs and compare")
    ap.add_argument("--timeout", type=int, default=600)
    args = ap.parse_args()

    maps = Path(args.landnav_maps).resolve()
    kit = Path(args.kit).resolve()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    slugs = slug_list(maps, args.slugs)
    if not slugs:
        raise SystemExit("no slugs selected")

    base_env = os.environ.copy()
    base_env["LANDNAV_REPO_ROOT"] = str(maps)
    report = {
        "schema": "blood-landnav-three-way/v1",
        "landnav_maps": str(maps),
        "kit": str(kit),
        "slugs": slugs,
        "render": args.render,
        "results": {},
        "summary": {},
    }
    all_ok = True
    for slug in slugs:
        print(f"== {slug}", flush=True)
        try:
            cfg = load_config(slug, maps / "areas")
        except Exception as exc:
            print(f"  config error: {exc}")
            report["results"][slug] = {"error": str(exc)}
            all_ok = False
            continue
        reference = maps / "projects" / cfg["project"]
        slug_rec = {"config": {"project": cfg["project"], "data_area": cfg.get("data_area") or slug,
                               "layout": cfg.get("layout")}, "pipelines": {}, "checks": {}}
        try:
            slug_dir = out / slug
            if slug_dir.exists():
                shutil.rmtree(slug_dir)
            work = slug_dir / "work"
            work.mkdir(parents=True)
            for name in ("python", "rust", "blood"):
                rec = pipeline_build(
                    name, slug, cfg, maps, kit, work, slug_dir / name,
                    env=base_env, timeout=args.timeout,
                )
                slug_rec["pipelines"][name] = rec
                print(f"  {name:6} exit={rec['exit']} {rec['ms']:.0f} ms cmds={rec.get('commands')} bytes={rec.get('project_bytes')}", flush=True)
            # work data copy is no longer needed once all three builds finished
            shutil.rmtree(work / "data", ignore_errors=True)
            # command stream comparisons
            names = ("python", "rust", "blood")
            cmds = {n: slug_rec["pipelines"][n].get("commands_normalized", []) for n in names}
            fixture = maps / "tests" / "fixtures" / f"{slug}_commands.txt"
            if fixture.exists():
                fx = fixture.read_text(encoding="utf-8").splitlines()
                slug_rec["checks"]["fixture_commands"] = {
                    n: cmds[n] == fx for n in names
                }
            slug_rec["checks"]["commands_equal"] = {
                "rust==python": cmds["rust"] == cmds["python"],
                "blood==python": cmds["blood"] == cmds["python"],
                "blood==rust": cmds["blood"] == cmds["rust"],
            }
            # project hashes
            shas = {n: slug_rec["pipelines"][n].get("project_sha256") for n in names}
            slug_rec["checks"]["project_bytes_equal"] = {
                "rust==python": shas["rust"] == shas["python"],
                "blood==python": shas["blood"] == shas["python"],
                "blood==rust": shas["blood"] == shas["rust"],
            }
            # official verification per pipeline vs committed reference
            for n in names:
                proj = Path(slug_rec["pipelines"][n]["project"])
                slug_rec["checks"][f"verify_{n}"] = check_reference(maps, slug, proj, reference, args.timeout)
            # optional render comparison
            if args.render:
                pngs = {}
                for n in names:
                    png = out / slug / f"{n}.png"
                    r = render_sheet(maps, cfg, Path(slug_rec["pipelines"][n]["project"]), png, args.timeout)
                    slug_rec["pipelines"][n]["render"] = r
                    pngs[n] = png
                    print(f"    render {n:6} ok={r['ok']} {r['ms']:.0f} ms {r.get('dimensions')} sha={str(r.get('sha256'))[:12]}", flush=True)
                slug_rec["checks"]["render_diff"] = {
                    "rust_vs_python": image_diff(pngs["python"], pngs["rust"]),
                    "blood_vs_python": image_diff(pngs["python"], pngs["blood"]),
                    "blood_vs_rust": image_diff(pngs["rust"], pngs["blood"]),
                }
        except Exception as exc:
            slug_rec["error"] = str(exc)
            print(f"  ERROR: {exc}")
            all_ok = False
        report["results"][slug] = slug_rec
        # validate slug checks
        ck = slug_rec.get("checks", {})
        if ck.get("fixture_commands") and not all(ck["fixture_commands"].values()):
            all_ok = False
        if ck.get("commands_equal") and not all(ck["commands_equal"].values()):
            all_ok = False
        if ck.get("project_bytes_equal") and not all(ck["project_bytes_equal"].values()):
            all_ok = False
        for n in ("python", "rust", "blood"):
            if ck.get(f"verify_{n}") and not ck[f"verify_{n}"]["ok"]:
                all_ok = False
            if "error" in slug_rec:
                all_ok = False
        if args.render and ck.get("render_diff") and not all(v["ok"] for v in ck["render_diff"].values()):
            all_ok = False
    report["summary"] = {"slugs": len(slugs), "all_ok": all_ok}
    (out / "report.json").write_text(json.dumps(report, indent=2))
    print(f"\nWrote {out / 'report.json'}  all_ok={all_ok}")
    if not all_ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
