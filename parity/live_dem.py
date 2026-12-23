#!/usr/bin/env python3
"""Optional live USGS 3DEP real-tile validation (OFFLINE/SKIP by default).

Downloads the real historical `slade` 3DEP 1/3" tile (454,604,429 bytes, MD5 checked),
then runs Blood `prep --only dem` on the scratch config with the tile cached in input and
compares `dem_nad83.tif`, `dem_wgs84.tif`, `dem_ft.tif` pixels/metadata against the
committed `landnav-maps/data/slade` oracle (0 diffs, exact metadata).

Runs only with `--live` or `LANDNAV_LIVE=1`; without it (and in CI/tools/verify_all.sh)
it prints SKIP and exits 0 without touching the network. Pass `--tile PATH` to reuse an
already-downloaded copy (kept outside `--work`), or `--work DIR --keep-work` to cache it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import parity_common as pc  # noqa: E402

SLADE_URL = (
    "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/13/TIFF/"
    "historical/n38w084/USGS_13_n38w084_20170202.tif"
)
TILE_NAME = "USGS_13_n38w084_20170202.tif"
TILE_SIZE = 454604429
TILE_MD5 = "eb1008e48fc76a694af1c0bc165b78a8"


def _md5(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _download_range(url: str, start: int, end: int, dest: Path) -> None:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "landnav-maps/1.0",
            "Range": f"bytes={start}-{end}",
        },
    )
    with urllib.request.urlopen(req, timeout=300) as r, dest.open("wb") as f:
        shutil.copyfileobj(r, f)


def download_tile(url: str, dest: Path, size: int = TILE_SIZE, chunks: int = 8) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part_dir = dest.with_name(dest.name + ".parts")
    shutil.rmtree(part_dir, ignore_errors=True)
    part_dir.mkdir(parents=True, exist_ok=True)
    chunk = (size + chunks - 1) // chunks
    ranges = []
    for i in range(chunks):
        start = i * chunk
        end = min(start + chunk - 1, size - 1)
        if start <= end:
            ranges.append((start, end, part_dir / f"part.{i:02d}"))
    with ThreadPoolExecutor(max_workers=chunks) as ex:
        list(ex.map(lambda r: _download_range(url, r[0], r[1], r[2]), ranges))
    with dest.open("wb") as out:
        for _, _, p in ranges:
            with p.open("rb") as src:
                shutil.copyfileobj(src, out)
    shutil.rmtree(part_dir, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live", action="store_true", help="enable real network validation")
    ap.add_argument("--kit", default=pc.default_kit(), help="built landnav-kit binary")
    ap.add_argument(
        "--landnav-maps", default=pc.default_maps_root(), help="read-only landnav-maps checkout"
    )
    ap.add_argument("--work", default=None, help="scratch directory (removed unless --keep-work)")
    ap.add_argument("--keep-work", action="store_true")
    ap.add_argument("--tile", default=None, help="existing raw tile path to reuse")
    ap.add_argument("--url", default=SLADE_URL, help="tile URL (default: slade historical tile)")
    args = ap.parse_args()

    live = args.live or os.environ.get("LANDNAV_LIVE") == "1"
    if not live:
        return pc.skip(
            "live DEM validation",
            "set LANDNAV_LIVE=1 or pass --live to download a real USGS 3DEP tile",
        )
    kit = Path(args.kit).resolve()
    root = Path(args.landnav_maps).resolve()
    data = root / "data" / "slade"
    cfg_path = root / "areas" / "slade.json"
    if not kit.is_file():
        print(f"FAIL: landnav-kit binary not found: {kit} (pass --kit)", file=sys.stderr)
        return 2
    if not cfg_path.is_file() or not (data / "dem_wgs84.tif").is_file():
        return pc.skip("live DEM validation", f"slade config/committed DEM absent under {root}")
    if not args.tile and shutil.which("curl") is None:
        return pc.skip("live DEM validation", "curl not on PATH")

    checks = pc.Checks("Live DEM USGS 3DEP validation")
    with pc.work_dir(args.work, "landnav-live-dem-", args.keep_work) as work:
        if args.tile:
            tile = Path(args.tile).resolve()
            if not tile.is_file():
                print(f"FAIL: --tile not found: {tile}", file=sys.stderr)
                return 2
        else:
            tile = work / "tile" / TILE_NAME
            download_tile(args.url, tile)
            got_md5 = _md5(tile)
            checks.check(
                "downloaded real 3DEP tile size/MD5",
                tile.stat().st_size == TILE_SIZE and got_md5 == TILE_MD5,
                f"{tile.stat().st_size} bytes md5={got_md5}",
            )
            if tile.stat().st_size != TILE_SIZE or got_md5 != TILE_MD5:
                return checks.finish()

        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir(parents=True, exist_ok=True)
        (in_dir / TILE_NAME).symlink_to(tile)
        cfg = json.loads(cfg_path.read_text())
        cfg_file = work / "slade.json"
        cfg_file.write_text(json.dumps(cfg, indent=1) + "\n")
        rc, out_b, err_b = pc.proc(
            [
                str(kit),
                "prep",
                "--config",
                str(cfg_file),
                "--data-dir",
                str(in_dir),
                "--out-dir",
                str(out_dir),
                "--only",
                "dem",
            ],
            timeout=600,
        )
        checks.check("prep --only dem exits 0", rc == 0, pc.short(err_b, 160))
        expected = {"dem_nad83.tif", "dem_wgs84.tif", "dem_ft.tif"}
        produced = {p.name for p in out_dir.iterdir() if p.is_file()} if out_dir.is_dir() else set()
        checks.check(
            "output file set matches official legacy prep",
            produced == expected,
            f"produced={sorted(produced)}",
        )
        for name in sorted(expected):
            gp = out_dir / name
            wp = data / name
            if not gp.exists() or not wp.exists():
                checks.check(f"{name} pixels/metadata exact", False, "missing output/oracle")
                continue
            m = pc.tiff_metrics(gp, wp, abs_tol=0.0, rel_tol=0.0)
            ok = m.get("metadata_equal") is True and m.get("value_diffs") == 0
            checks.check(
                f"{name} pixels/metadata exact",
                ok,
                f"{m.get('value_diffs')}/{m.get('cells')} diffs max_abs={m.get('max_abs')}",
            )
    return checks.finish()


if __name__ == "__main__":
    sys.exit(main())
