#!/usr/bin/env python3
"""Cross-check the pure-Blood NTv2/GTX grid engine against PROJ `cct` (and optional real grids).

The pure tests in `datum_tests.blood` need no external files. This script is the optional
interoperability gate:

1. Generates synthetic big-endian and little-endian NTv2 `.gsb` files (varying 2x2 grid plus a
   nested root/child grid) and a big-endian GTX file in a temp directory.
2. Runs `/tmp`-built or PATH `landnav-kit geo datum` / `geo vertical` and compares every point
   with PROJ 9.x `cct +proj=hgridshift` / `+proj=vgridshift` (forward and inverse).
3. Scans known PROJ data directories (or `--grid-dir`) for real `.gsb`/`.gtx` grids and, when
   found, compares the interior center of each grid with `cct` too.

Usage:
    python3 tools/parity/crs_datum.py [--kit PATH] [--grid-dir DIR ...]

Exit status: 0 when all available checks pass (including a clean skip when the kit or PROJ
tools are absent), 1 on any mismatch or tool failure.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def field8(s: str) -> bytes:
    return s.encode("ascii")[:8].ljust(8, b" ")


def rec_int(key: str, value: int, endian: str) -> bytes:
    return field8(key) + struct.pack(endian + "i", value) + b"\0" * 4


def rec_f64(key: str, value: float, endian: str) -> bytes:
    return field8(key) + struct.pack(endian + "d", value)


def rec_str(key: str, value: str) -> bytes:
    return field8(key) + field8(value)


def make_ntv2(endian: str, subgrids: list[dict]) -> bytes:
    out = bytearray()
    out += rec_int("NUM_OREC", 11, endian)
    out += rec_int("NUM_SREC", 11, endian)
    out += rec_int("NUM_FILE", len(subgrids), endian)
    out += rec_str("GS_TYPE", "SECONDS")
    out += rec_str("VERSION", "NTv2.0")
    out += rec_str("SYSTEM_F", "NAD27")
    out += rec_str("SYSTEM_T", "NAD83")
    out += rec_f64("MAJOR_F", 6378206.4, endian)
    out += rec_f64("MINOR_F", 6356583.8, endian)
    out += rec_f64("MAJOR_T", 6378137.0, endian)
    out += rec_f64("MINOR_T", 6356752.314, endian)
    for sg in subgrids:
        rows = int(round((sg["n_lat"] - sg["s_lat"]) / sg["lat_inc"])) + 1
        cols = int(round((sg["w_long"] - sg["e_long"]) / sg["long_inc"])) + 1
        nodes = sg["nodes"]
        assert len(nodes) == rows * cols, (len(nodes), rows, cols)
        out += rec_str("SUB_NAME", sg["name"])
        out += rec_str("PARENT", sg["parent"])
        out += rec_str("CREATED", "20260101")
        out += rec_str("UPDATED", "20260101")
        out += rec_f64("S_LAT", sg["s_lat"], endian)
        out += rec_f64("N_LAT", sg["n_lat"], endian)
        out += rec_f64("E_LONG", sg["e_long"], endian)
        out += rec_f64("W_LONG", sg["w_long"], endian)
        out += rec_f64("LAT_INC", sg["lat_inc"], endian)
        out += rec_f64("LONG_INC", sg["long_inc"], endian)
        out += rec_int("GS_COUNT", len(nodes), endian)
        for lat_sh, lon_sh in nodes:
            out += struct.pack(endian + "ffff", lat_sh, lon_sh, 0.01, 0.02)
    return bytes(out)


def const_sub(name: str, parent: str, s_lat: float, n_lat: float, e_long: float, w_long: float,
              lat_inc: float, lon_inc: float, lat_sh: float, lon_sh: float) -> dict:
    rows = int(round((n_lat - s_lat) / lat_inc)) + 1
    cols = int(round((w_long - e_long) / lon_inc)) + 1
    return {
        "name": name, "parent": parent, "s_lat": s_lat, "n_lat": n_lat,
        "e_long": e_long, "w_long": w_long, "lat_inc": lat_inc, "long_inc": lon_inc,
        "nodes": [(lat_sh, lon_sh)] * (rows * cols),
    }


def varying_ntv2_sub() -> dict:
    return {
        "name": "TEST", "parent": "NONE",
        "s_lat": 10.0 * 3600.0, "n_lat": 11.0 * 3600.0,
        "e_long": -21.0 * 3600.0, "w_long": -20.0 * 3600.0,
        "lat_inc": 3600.0, "long_inc": 3600.0,
        # File order: south->north rows, east->west columns.
        "nodes": [(2.0, 20.0), (1.0, 10.0), (4.0, 40.0), (3.0, 30.0)],
    }


def make_gtx(lat0: float, lon0: float, dlat: float, dlon: float,
             rows: int, cols: int, vals: list[float]) -> bytes:
    out = bytearray(struct.pack(">ddddii", lat0, lon0, dlat, dlon, rows, cols))
    for v in vals:
        out += struct.pack(">f", v)
    return bytes(out)


def run(cmd: list[str], stdin: str | None = None, cwd: Path | None = None) -> tuple[int, str, str]:
    p = subprocess.run(cmd, input=stdin, text=True, capture_output=True, cwd=cwd)
    return p.returncode, p.stdout, p.stderr


def kit_json(kit: str, args: list[str]) -> tuple[bool, dict | str]:
    rc, out, err = run([kit, *args])
    if rc != 0:
        return False, (err or out).strip()
    try:
        return True, json.loads(out)
    except json.JSONDecodeError as exc:
        return False, f"invalid JSON: {exc}: {out!r}"


def proj_cct(cct: str, proj: str, grid: str, lon: float, lat: float, z: float = 0.0,
             inverse: bool = False, decimals: int = 12) -> tuple[bool, tuple[float, float, float], str]:
    cmd = [cct, "-d", str(decimals)]
    if inverse:
        cmd.append("-I")
    cmd += [proj, f"+grids={grid}"]
    rc, out, err = run(cmd, stdin=f"{lon:.12f} {lat:.12f} {z:.12f}\n")
    if rc != 0:
        return False, (math.nan, math.nan, math.nan), (err or out).strip()
    parts = out.split()
    if len(parts) < 3:
        return False, (math.nan, math.nan, math.nan), f"unexpected cct output: {out!r}"
    try:
        return True, (float(parts[0]), float(parts[1]), float(parts[2])), ""
    except ValueError:
        return False, (math.nan, math.nan, math.nan), f"unexpected cct output: {out!r}"


def check_ntv2(kit: str, cct: str, path: Path, points: list[tuple[float, float]],
               label: str, tol_deg: float = 2e-9) -> tuple[int, bool]:
    checks = 0
    ok_all = True
    for lat, lon in points:
        ok, data = kit_json(kit, ["geo", "datum", str(path), f"{lat:.12f}", f"{lon:.12f}"])
        prow, pxyz, perr = proj_cct(cct, "+proj=hgridshift", str(path), lon, lat)
        if not ok or not prow:
            print(f"FAIL {label} forward lat={lat} lon={lon}: kit={data!r} proj={perr!r}")
            ok_all = False
            checks += 1
            continue
        assert isinstance(data, dict)
        dlat = abs(data["lat"] - pxyz[1])
        dlon = abs(data["lon"] - pxyz[0])
        checks += 1
        if dlat > tol_deg or dlon > tol_deg:
            print(f"FAIL {label} forward ({lat},{lon}): max diff lat={dlat:.3e} lon={dlon:.3e}")
            ok_all = False
        # Inverse at the PROJ target.
        ok_i, data_i = kit_json(kit, ["geo", "datum", str(path), f"{pxyz[1]:.12f}", f"{pxyz[0]:.12f}", "--inverse"])
        prow_i, pxyz_i, perr_i = proj_cct(cct, "+proj=hgridshift", str(path), pxyz[0], pxyz[1], inverse=True)
        checks += 1
        if not ok_i or not prow_i:
            # A source at the grid boundary can shift outside the grid; both engines should
            # then refuse. Only a disagreement is a failure.
            if not ok_i and not prow_i and ("outside" in str(data_i).lower() or "outside" in perr_i.lower()):
                continue
            print(f"FAIL {label} inverse ({lat},{lon}): kit={data_i!r} proj={perr_i!r}")
            ok_all = False
            continue
        assert isinstance(data_i, dict)
        dlat_i = abs(data_i["lat"] - pxyz_i[1])
        dlon_i = abs(data_i["lon"] - pxyz_i[0])
        if dlat_i > tol_deg or dlon_i > tol_deg:
            print(f"FAIL {label} inverse ({lat},{lon}): max diff lat={dlat_i:.3e} lon={dlon_i:.3e}")
            ok_all = False
    return checks, ok_all


def check_gtx(kit: str, cct: str, path: Path, points: list[tuple[float, float]],
              height: float, label: str, tol_m: float = 2e-4) -> tuple[int, bool]:
    checks = 0
    ok_all = True
    for lat, lon in points:
        ok, data = kit_json(kit, ["geo", "vertical", str(path), f"{lat:.12f}", f"{lon:.12f}", f"{height:.6f}"])
        prow, pxyz, perr = proj_cct(cct, "+proj=vgridshift", str(path), lon, lat, height, decimals=8)
        if not ok or not prow:
            print(f"FAIL {label} forward lat={lat} lon={lon}: kit={data!r} proj={perr!r}")
            ok_all = False
            checks += 1
            continue
        assert isinstance(data, dict)
        checks += 1
        if abs(data["height_m"] - pxyz[2]) > tol_m:
            print(f"FAIL {label} forward ({lat},{lon}): diff={abs(data['height_m'] - pxyz[2]):.3e} m")
            ok_all = False
        ok_i, data_i = kit_json(kit, ["geo", "vertical", str(path), f"{lat:.12f}", f"{lon:.12f}", f"{height:.6f}", "--inverse"])
        prow_i, pxyz_i, perr_i = proj_cct(cct, "+proj=vgridshift", str(path), lon, lat, height, inverse=True, decimals=8)
        checks += 1
        if not ok_i or not prow_i:
            print(f"FAIL {label} inverse lat={lat} lon={lon}: kit={data_i!r} proj={perr_i!r}")
            ok_all = False
            continue
        assert isinstance(data_i, dict)
        if abs(data_i["height_m"] - pxyz_i[2]) > tol_m:
            print(f"FAIL {label} inverse ({lat},{lon}): diff={abs(data_i['height_m'] - pxyz_i[2]):.3e} m")
            ok_all = False
    return checks, ok_all


def find_grids(dirs: list[str], max_depth: int = 4) -> list[Path]:
    found: list[Path] = []
    seen: set[str] = set()
    for d in dirs:
        base = Path(d)
        if not base.exists():
            continue
        base_depth = len(base.parts)
        for root, subdirs, files in os.walk(base):
            if len(Path(root).parts) - base_depth >= max_depth:
                subdirs[:] = []
            for name in files:
                low = name.lower()
                if low.endswith(".gsb") or low.endswith(".gtx"):
                    p = Path(root) / name
                    if str(p) not in seen:
                        seen.add(str(p))
                        found.append(p)
    return found


# Pinned PROJ test-data grids (MIT-licensed PROJ repository test fixtures; BETA2007 /
# ntf_r93 / ntv2_0 / EGM96 are derived from published national/geoid grids). Downloaded
# only when --fetch-real is passed; SHA-256 pins make the optional real-grid gate
# reproducible against an explicit PROJ snapshot.
REAL_PROJ_TEST_GRIDS: dict[str, str] = {
    "ntv2_0_downsampled.gsb": "adf5357f48a3cc8374b89ed5e1ed6bc9b361f1b5e839e5a741fd47946777d027",
    "BETA2007.gsb": "6588e7b5fcca7dfad848085b7b621bf4b2e73866a0af3c459daa955deaacc3da",
    "ntf_r93.gsb": "08734dadf9158ceeee3590120a26710f4abcdacb7ecde2782370b1919fc19db2",
    "egm96_15_downsampled.gtx": "d04f9af2e817e1b4db3a244f6c2fcfbb1b191e6c8ef470fc687cf1fb6f374e39",
    "test_hgrid_big_endian.gsb": "ecf003c4f9452144c6394d2d2b098f8a249ca06c6b9e4e8a67334c1bdcdc7915",
    "test_hgrid_little_endian.gsb": "32553c6c770fadb392e2607aeef91a9c320fd5bddc01fe778c0f23001524860b",
}
REAL_GRID_URL_BASE = "https://raw.githubusercontent.com/OSGeo/PROJ/master/data/tests/"


def fetch_real_proj_grids(dest: Path) -> list[Path]:
    dest.mkdir(parents=True, exist_ok=True)
    out: list[Path] = []
    for name, want_sha in REAL_PROJ_TEST_GRIDS.items():
        target = dest / name
        if not target.exists():
            url = REAL_GRID_URL_BASE + name
            with urllib.request.urlopen(url, timeout=60) as resp:
                target.write_bytes(resp.read())
        got_sha = hashlib.sha256(target.read_bytes()).hexdigest()
        if got_sha != want_sha:
            raise RuntimeError(f"real grid {name} sha256 {got_sha} != pinned {want_sha}")
        out.append(target)
    return out


def real_grid_profile(path: Path) -> tuple[str, list[tuple[float, float]]] | None:
    """Return ('ntv2'|'gtx', interior sample points) from a real grid header."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    fracs = (0.5, 0.25, 0.75)

    def grid_points(south: float, north: float, west: float, east: float) -> list[tuple[float, float]]:
        pts: list[tuple[float, float]] = []
        for fy in fracs:
            for fx in fracs:
                pts.append((south + (north - south) * fy, west + (east - west) * fx))
        return pts

    if path.suffix.lower() == ".gtx" and len(data) >= 40:
        lat0, lon0, dlat, dlon, rows, cols = struct.unpack(">ddddii", data[:40])
        if not all(math.isfinite(v) for v in (lat0, lon0, dlat, dlon)):
            return None
        if not (dlat > 0 and dlon > 0 and rows > 1 and cols > 1):
            return None
        lon_start = lon0 - 360.0 if lon0 >= 180.0 else lon0
        lat1 = lat0 + dlat * (rows - 1)
        lon1 = lon_start + dlon * (cols - 1)
        return ("gtx", grid_points(lat0, lat1, lon_start, lon1))
    if path.suffix.lower() == ".gsb" and len(data) >= 176 + 176:
        num_orec_le = struct.unpack_from("<i", data, 8)[0]
        num_orec_be = struct.unpack_from(">i", data, 8)[0]
        if num_orec_le == 11:
            endian = "<"
        elif num_orec_be == 11:
            endian = ">"
        else:
            return None
        try:
            if data[56:63] != b"SECONDS":
                return None
            num_orec = num_orec_le if endian == "<" else num_orec_be
            off = num_orec * 16
            num_srec = struct.unpack_from(endian + "i", data, 24)[0]
            records = {}
            for r in range(num_srec):
                at = off + r * 16
                if at + 16 > len(data):
                    return None
                key = data[at:at + 8].decode("ascii", "replace").strip()
                records[key] = data[at + 8:at + 16]
            s_lat = struct.unpack(endian + "d", records["S_LAT"])[0]
            n_lat = struct.unpack(endian + "d", records["N_LAT"])[0]
            e_long = struct.unpack(endian + "d", records["E_LONG"])[0]
            w_long = struct.unpack(endian + "d", records["W_LONG"])[0]
            south, north = s_lat / 3600.0, n_lat / 3600.0
            # Positive-west header values -> east-positive bounds.
            west, east = -w_long / 3600.0, -e_long / 3600.0
            if not (north > south and east > west):
                return None
            return ("ntv2", grid_points(south, north, west, east))
        except (KeyError, struct.error, UnicodeDecodeError):
            return None
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kit", default=os.environ.get("LANDNAV_KIT", ""))
    ap.add_argument("--grid-dir", action="append", default=[])
    ap.add_argument("--skip-real", action="store_true")
    ap.add_argument("--fetch-real", action="store_true",
                    help="download pinned PROJ test-data grids (network) and include them")
    args = ap.parse_args()

    kit = args.kit or str(ROOT.parent / "landnav-verify" / "bin" / "landnav-kit")
    if not Path(kit).exists():
        for cand in ("/tmp/opencode/bin-crs/landnav-kit", "/tmp/opencode/landnav-verify/bin/landnav-kit"):
            if Path(cand).exists():
                kit = cand
                break
    if not Path(kit).exists():
        print("SKIP: landnav-kit binary not found (pass --kit PATH); pure tests cover the grids")
        return 0
    cct = shutil.which("cct")
    if not cct:
        print("SKIP: PROJ `cct` not on PATH; pure tests cover the grids")
        return 0

    idx = 0
    with tempfile.TemporaryDirectory(prefix="landnav-crs-parity-") as td:
        tmp = Path(td)
        # 1) Synthetic NTv2 BE/LE with varying 2x2 grid.
        points = [(10.0, 20.0), (10.0, 21.0), (11.0, 20.0), (11.0, 21.0),
                  (10.5, 20.5), (10.75, 20.25)]
        for endian, name in ((">", "vary_be.gsb"), ("<", "vary_le.gsb")):
            p = tmp / name
            p.write_bytes(make_ntv2(endian, [varying_ntv2_sub()]))
            n, ok = check_ntv2(kit, cct, p, points, f"synthetic {name}")
            idx += n
            if not ok:
                print(f"FAILED synthetic {name}")
                return 1
        # 2) Nested subgrid (root + child), exercising deepest-subgrid selection vs PROJ.
        root = const_sub("ROOT", "NONE", 10 * 3600.0, 12 * 3600.0,
                         -22 * 3600.0, -20 * 3600.0, 3600.0, 3600.0, 10.0, 0.0)
        child = const_sub("CHILD", "ROOT", 10.5 * 3600.0, 11.0 * 3600.0,
                          -21 * 3600.0, -20.5 * 3600.0, 1800.0, 1800.0, 1.0, 0.0)
        pn = tmp / "nested.gsb"
        pn.write_bytes(make_ntv2(">", [root, child]))
        n, ok = check_ntv2(kit, cct, pn, [(10.75, 20.75), (11.5, 21.5)], "synthetic nested")
        idx += n
        if not ok:
            return 1
        # 3) Synthetic GTX.
        g = tmp / "test.gtx"
        g.write_bytes(make_gtx(10.0, 20.0, 1.0, 1.0, 2, 2, [100.0, 200.0, 300.0, 400.0]))
        n, ok = check_gtx(kit, cct, g, points, 1250.0, "synthetic gtx")
        idx += n
        if not ok:
            print("FAILED synthetic gtx")
            return 1

        # 4) Optional real PROJ grids found under standard data dirs or --grid-dir.
        real_checked = 0
        real_points = 0
        if not args.skip_real:
            dirs = list(args.grid_dir)
            if args.fetch_real:
                dirs.append(str(tmp / "real-proj"))
                try:
                    fetched = fetch_real_proj_grids(tmp / "real-proj")
                    print(f"fetched {len(fetched)} pinned PROJ test-data grids")
                except Exception as exc:  # network/hash failure is a real failure
                    print(f"FAIL fetching pinned real grids: {exc}")
                    return 1
            if not dirs:
                dirs = [
                    "/usr/share/proj",
                    "/home/raymondthurman/.local/opt/gdal/share/proj",
                    "/home/raymondthurman/.local/share/proj",
                    "/tmp/opencode",
                    "/tmp",
                ]
            for grid in find_grids(dirs, max_depth=4):
                try:
                    if str(grid.resolve()).startswith(str(tmp.resolve())) and not args.fetch_real:
                        continue
                except OSError:
                    pass
                probe = real_grid_profile(grid)
                if not probe:
                    continue
                kind, points = probe
                if kind == "ntv2":
                    pok, _, perr = proj_cct(cct, "+proj=hgridshift", str(grid), points[0][1], points[0][0])
                    if not pok:
                        print(f"skip: real grid {grid} is not readable by PROJ cct ({perr})")
                        continue
                    n, ok = check_ntv2(kit, cct, grid, points, f"real {grid.name}", tol_deg=1e-7)
                else:
                    pok, _, perr = proj_cct(cct, "+proj=vgridshift", str(grid), points[0][1], points[0][0], 0.0)
                    if not pok:
                        print(f"skip: real grid {grid} is not readable by PROJ cct ({perr})")
                        continue
                    n, ok = check_gtx(kit, cct, grid, points, 0.0, f"real {grid.name}", tol_m=1e-5)
                idx += n
                real_checked += 1
                real_points += len(points)
                if not ok:
                    print(f"FAILED real grid {grid}")
                    return 1
        print(f"ok: {idx} PROJ/GDAL cross-check comparisons passed "
              f"(synthetic NTv2 BE/LE/nested + GTX; real grids checked: {real_checked}, "
              f"real interior sample points: {real_points})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
