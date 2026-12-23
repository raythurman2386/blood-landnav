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
    python3 parity/crs_datum.py [--kit PATH] [--grid-dir DIR ...]

Exit status: 0 when all available checks pass (including a clean skip when the kit or PROJ
tools are absent), 1 on any mismatch or tool failure.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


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


def real_grid_probe(path: Path) -> tuple[str, float, float] | None:
    """Return ('ntv2'|'gtx', lat, lon) for an interior point from a real grid header."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if path.suffix.lower() == ".gtx" and len(data) >= 40:
        lat0, lon0, dlat, dlon, rows, cols = struct.unpack(">ddddii", data[:40])
        if not all(math.isfinite(v) for v in (lat0, lon0, dlat, dlon)):
            return None
        if not (dlat > 0 and dlon > 0 and rows > 1 and cols > 1):
            return None
        lat = lat0 + dlat * (rows - 1) / 2.0
        lon = lon0 + dlon * (cols - 1) / 2.0
        if lon0 >= 180.0:
            lon -= 360.0
        return ("gtx", lat, lon)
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
            off = num_orec_le * 16 if endian == "<" else 11 * 16
            # subfile header starts after overview; NUM_SREC from record 2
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
            lat = (s_lat + n_lat) / 2.0 / 3600.0
            # Positive-west header values -> east-positive longitude.
            lon = -((e_long + w_long) / 2.0) / 3600.0
            return ("ntv2", lat, lon)
        except (KeyError, struct.error, UnicodeDecodeError):
            return None
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kit", default=os.environ.get("LANDNAV_KIT", ""))
    ap.add_argument("--grid-dir", action="append", default=[])
    ap.add_argument("--skip-real", action="store_true")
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
        if not args.skip_real:
            dirs = args.grid_dir or [
                "/usr/share/proj",
                "/home/raymondthurman/.local/opt/gdal/share/proj",
                "/home/raymondthurman/.local/share/proj",
                "/tmp/opencode",
                "/tmp",
            ]
            for grid in find_grids(dirs, max_depth=4):
                try:
                    if str(grid.resolve()).startswith(str(tmp.resolve())):
                        continue
                except OSError:
                    pass
                probe = real_grid_probe(grid)
                if not probe:
                    continue
                kind, lat, lon = probe
                if kind == "ntv2":
                    pok, _, perr = proj_cct(cct, "+proj=hgridshift", str(grid), lon, lat)
                    if not pok:
                        print(f"skip: real grid {grid} is not readable by PROJ cct ({perr})")
                        continue
                    n, ok = check_ntv2(kit, cct, grid, [(lat, lon)], f"real {grid.name}", tol_deg=1e-5)
                else:
                    pok, _, perr = proj_cct(cct, "+proj=vgridshift", str(grid), lon, lat, 0.0)
                    if not pok:
                        print(f"skip: real grid {grid} is not readable by PROJ cct ({perr})")
                        continue
                    n, ok = check_gtx(kit, cct, grid, [(lat, lon)], 0.0, f"real {grid.name}", tol_m=1e-2)
                idx += n
                real_checked += 1
                if not ok:
                    print(f"FAILED real grid {grid}")
                    return 1
        print(f"ok: {idx} PROJ/GDAL cross-check comparisons passed "
              f"(synthetic NTv2 BE/LE/nested + GTX; real grids checked: {real_checked})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
