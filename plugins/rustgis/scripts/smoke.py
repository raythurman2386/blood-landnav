#!/usr/bin/env python3
"""Exercise the packaged pure-Blood plugin with the official rustgis-cli.

    python3 scripts/smoke.py [--cli PATH] [--strict]

Checks:
* rustgis-cli loads the plugin manifest/commands/tools;
* `field-check` runs on the built-in World Atlas sample and a real LandNav `.rgis` project
  (when the read-only landnav-maps checkout is available), returning MGRS/UTM/DMS and layer counts;
* the three file-based tools run through RustGIS's real file-parameter path on a committed
  LandNav GeoTIFF fixture (terrain-inspect, terrain-contours, terrain-metric);
* terrain-inspect also runs on the real official LandNav DEM when present;
* the `.rgplugin` installs into an isolated plugins folder and runs installed.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = ROOT.parent.parent
FIXTURE = REPO_ROOT / "tools" / "terrio-parity" / "fixtures" / "inputs" / "stone_mountain_64x64_float32.tif"
REAL_DEM = Path("/mnt/development/landnav-maps/data/stone_mountain/dem_wgs84.tif")
REAL_PROJECT = Path("/mnt/development/landnav-maps/projects/stone_mountain_landnav.rgis")


def run(cli: str, args: list[str], plugins_dir: str, timeout: float = 180.0) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["RUSTGIS_PLUGINS_DIR"] = plugins_dir
    return subprocess.run([cli, *args], capture_output=True, text=True, env=env, timeout=timeout)


def json_payload(stdout: str):
    start = stdout.find("{")
    end = stdout.rfind("}")
    if start < 0 or end < start:
        raise ValueError(f"no JSON object in stdout: {stdout[:240]!r}")
    return json.loads(stdout[start : end + 1])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cli", default=os.environ.get("RUSTGIS_CLI") or shutil.which("rustgis-cli") or "rustgis-cli")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()
    manifest = json.loads((ROOT / "plugin.json").read_text())
    plugin_id = manifest["id"]
    folder = ROOT / "dist" / plugin_id
    archive = ROOT / "dist" / f"{plugin_id}-{manifest['version']}.rgplugin"
    if not (folder / "plugin.json").is_file() or not archive.is_file():
        print("error: run scripts/package.py first", file=sys.stderr)
        return 1

    passed = 0
    failed = 0

    def check(name: str, ok: bool, detail: str = "") -> None:
        nonlocal passed, failed
        print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f" ({detail})" if detail else ""))
        if ok:
            passed += 1
        else:
            failed += 1

    with tempfile.TemporaryDirectory() as plugins_dir:
        # 1. Plugin loads and commands/tools are listed.
        r = run(args.cli, ["run", "--no-plugins", "--plugin", str(folder), "--sample", "--cmd", "info.commands"], plugins_dir)
        check("rustgis-cli loads plugin and lists commands", r.returncode == 0 and "blood-landnav" in r.stdout, (r.stderr or r.stdout).strip()[:160])

        # 2. field-check on World Atlas sample.
        r = run(args.cli, ["run", "--no-plugins", "--plugin", str(folder), "--sample", "--cmd", f"plugin:{plugin_id}/field-check"], plugins_dir)
        try:
            data = json_payload(r.stdout)
        except ValueError as err:
            data = {"parse_error": str(err)}
        ok = (
            r.returncode == 0
            and data.get("command") == "field-check"
            and isinstance(data.get("mgrs"), str) and len(data["mgrs"]) == 15
            and data.get("center", {}).get("lat") == 18.0
            and data.get("layers", {}).get("total") == 4
            and "Blood LandNav field check" in r.stderr
        )
        check("field-check on World Atlas sample", ok, f"mgrs={data.get('mgrs')} layers={data.get('layers', {}).get('total')}")

        # 3. field-check on the real LandNav project (read-only) when available.
        if REAL_PROJECT.is_file():
            r = run(
                args.cli,
                ["run", "--no-plugins", "--plugin", str(folder), "--project", str(REAL_PROJECT), "--cmd", f"plugin:{plugin_id}/field-check"],
                plugins_dir,
            )
            try:
                pdata = json_payload(r.stdout)
            except ValueError as err:
                pdata = {"parse_error": str(err)}
            ok = (
                r.returncode == 0
                and pdata.get("mgrs", "").startswith("16S")
                and pdata.get("layers", {}).get("total") == 12
                and pdata.get("layers", {}).get("raster") == 1
                and pdata.get("layers", {}).get("vector") == 11
            )
            check("field-check on official stone_mountain project", ok, f"mgrs={pdata.get('mgrs')} layers={pdata.get('layers', {}).get('total')}")
        else:
            print("  SKIP  official landnav-maps project not available")

        # 4. Terrain tools on the committed real LandNav fixture.
        if FIXTURE.is_file():
            fixture = str(FIXTURE)
            tool_cases = [
                ("terrain-inspect", {"raster": fixture}, "stone_mountain_64x64_float32.tif", "267.668"),
                ("terrain-contours", {"raster": fixture, "interval": 25, "offset": 0}, "contour lines at 25.0 m", "25.0 m"),
                ("terrain-metric", {"raster": fixture, "mode": "slope", "compute_edges": True}, "slope:", "degrees"),
                ("terrain-metric", {"raster": fixture, "mode": "aspect", "compute_edges": True}, "aspect:", "degrees"),
                ("terrain-metric", {"raster": fixture, "mode": "hillshade", "compute_edges": True}, "hillshade:", "8-bit shade"),
                ("terrain-metric", {"raster": fixture, "mode": "TPI", "compute_edges": True, "radius": 2}, "tpi:", "metres"),
                ("terrain-metric", {"raster": fixture, "mode": "TRI", "compute_edges": True}, "tri:", "metres"),
                ("terrain-metric", {"raster": fixture, "mode": "roughness", "compute_edges": True}, "roughness:", "metres"),
            ]
            for tool, params, needle, needle2 in tool_cases:
                cmd = "gp.run=" + json.dumps({"tool": f"plugin:{plugin_id}/{tool}", "params": params})
                r = run(args.cli, ["run", "--no-plugins", "--plugin", str(folder), "--sample", "--cmd", cmd], plugins_dir)
                ok = r.returncode == 0 and needle in r.stderr and needle2 in r.stderr
                check(f"{tool} {params.get('mode', '')}".strip(), ok, (r.stderr or r.stdout).strip().splitlines()[0][:150] if (r.stderr or r.stdout).strip() else "")
        else:
            print(f"  SKIP  fixture missing: {FIXTURE}")

        # 5. Real official LandNav DEM inspect.
        if REAL_DEM.is_file():
            cmd = "gp.run=" + json.dumps({"tool": f"plugin:{plugin_id}/terrain-inspect", "params": {"raster": str(REAL_DEM)}})
            r = run(args.cli, ["run", "--no-plugins", "--plugin", str(folder), "--sample", "--cmd", cmd], plugins_dir, timeout=300)
            check("terrain-inspect on official stone_mountain DEM", r.returncode == 0 and "1546×1458" in r.stderr and "2254068 valid" in r.stderr, (r.stderr or r.stdout).strip().splitlines()[0][:150] if (r.stderr or r.stdout).strip() else "")
        else:
            print("  SKIP  official landnav-maps DEM not available")

        # 6. Install the deterministic .rgplugin archive and run the installed plugin.
        install_dir = Path(plugins_dir) / "installed"
        install_dir.mkdir()
        env = dict(os.environ, RUSTGIS_PLUGINS_DIR=str(install_dir))
        ri = subprocess.run([args.cli, "plugins", "install", str(archive)], capture_output=True, text=True, env=env, timeout=120)
        r = subprocess.run(
            [args.cli, "run", "--sample", "--cmd", f"plugin:{plugin_id}/field-check"],
            capture_output=True, text=True, env=env, timeout=120,
        )
        check("packaged .rgplugin installs and runs", ri.returncode == 0 and r.returncode == 0 and '"command"' in r.stdout, (ri.stderr or r.stderr or "").strip()[:160])

        # 7. Bad inputs fail cleanly: CLI rejects unknown command ids; the plugin returns its
        # standard error envelope for an unreadable GeoTIFF.
        r = run(args.cli, ["run", "--no-plugins", "--plugin", str(folder), "--sample", "--cmd", f"plugin:{plugin_id}/nope"], plugins_dir)
        check("unknown command fails cleanly", r.returncode != 0 and "unknown command" in (r.stderr + r.stdout), (r.stderr or r.stdout).strip()[:140])
        bad = Path(plugins_dir) / "not_a_tiff.tif"
        bad.write_bytes(b"this is not a GeoTIFF")
        cmd = "gp.run=" + json.dumps({"tool": f"plugin:{plugin_id}/terrain-inspect", "params": {"raster": str(bad)}})
        r = run(args.cli, ["run", "--no-plugins", "--plugin", str(folder), "--sample", "--cmd", cmd], plugins_dir)
        check("bad GeoTIFF returns plugin error envelope", r.returncode != 0 and "cannot read GeoTIFF" in (r.stderr + r.stdout), (r.stderr or r.stdout).strip()[:160])

    print(f"smoke: {passed} passed, {failed} failed")
    return 0 if failed == 0 or not args.strict else 1


if __name__ == "__main__":
    sys.exit(main())
