#!/usr/bin/env python3
"""Shared helpers for the committed landnav-maps parity gates in ``parity/``.

Python 3 standard library only.  All gates are read-only on ``--landnav-maps`` and write
only under their scratch ``--work`` directory (removed at exit unless ``--keep-work``).
"""
from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True

_ORACLE_DIR = REPO_ROOT / "tools" / "terrio-parity"
if str(_ORACLE_DIR) not in sys.path:
    sys.path.insert(0, str(_ORACLE_DIR))
try:
    import oracle_tiff  # type: ignore
except Exception:  # pragma: no cover - the committed helper is always present
    oracle_tiff = None

DEFAULT_MAPS_ROOT = "/mnt/development/landnav-maps"


def default_maps_root() -> str:
    return os.environ.get("LANDNAV_MAPS_ROOT") or DEFAULT_MAPS_ROOT


def default_kit() -> str:
    env = os.environ.get("LANDNAV_KIT")
    if env:
        return env
    found = shutil.which("landnav-kit")
    if found:
        return found
    return "/tmp/opencode/bin/landnav-kit"


def add_common_args(ap: argparse.ArgumentParser) -> argparse.ArgumentParser:
    ap.add_argument("--kit", default=default_kit(), help="built landnav-kit binary")
    ap.add_argument(
        "--landnav-maps",
        "--root",
        dest="landnav_maps",
        default=default_maps_root(),
        help="read-only landnav-maps checkout (default: %(default)s)",
    )
    ap.add_argument(
        "--work",
        default=None,
        help="writable scratch directory (created fresh; auto-removed unless --keep-work)",
    )
    ap.add_argument("--keep-work", action="store_true", help="keep the scratch directory")
    return ap


def env_no_pyc(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra:
        env.update(extra)
    return env


def proc(
    cmd: list[str] | tuple[str, ...],
    *,
    cwd: str | os.PathLike[str] | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
) -> tuple[int, bytes, bytes]:
    p = subprocess.run(
        [str(x) for x in cmd],
        cwd=str(cwd) if cwd is not None else None,
        env=env if env is not None else env_no_pyc(),
        capture_output=True,
        timeout=timeout,
    )
    return p.returncode, p.stdout, p.stderr


def proc_text(
    cmd: list[str] | tuple[str, ...],
    *,
    cwd: str | os.PathLike[str] | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
) -> tuple[int, str, str]:
    rc, out, err = proc(cmd, cwd=cwd, env=env, timeout=timeout)
    return rc, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def skip(label: str, reason: str) -> int:
    print(f"SKIP: {label}: {reason}")
    return 0


@contextlib.contextmanager
def work_dir(work_arg: str | None, prefix: str, keep: bool = False):
    if work_arg:
        work = Path(work_arg).resolve()
        if work.exists():
            shutil.rmtree(work)
        work.mkdir(parents=True, exist_ok=True)
    else:
        work = Path(tempfile.mkdtemp(prefix=prefix))
    try:
        yield work
    finally:
        if keep:
            print(f"work kept: {work}")
        elif work.exists():
            shutil.rmtree(work, ignore_errors=True)


class Checks:
    """Print deterministic PASS/FAIL rows and track failures."""

    def __init__(self, title: str):
        self.title = title
        self.passed = 0
        self.failed = 0
        self.failures: list[str] = []

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        status = "PASS" if ok else "FAIL"
        suffix = f" ({detail})" if detail else ""
        print(f"  {status}  {name}{suffix}", flush=True)
        if ok:
            self.passed += 1
        else:
            self.failed += 1
            self.failures.append(name)
        return ok

    def finish(self) -> int:
        ok = self.failed == 0
        print(
            f"{self.title}: {self.passed} passed, {self.failed} failed -> "
            f"{'PASS' if ok else 'FAIL'}",
            flush=True,
        )
        return 0 if ok else 1


def short(text: bytes | str, limit: int = 200) -> str:
    s = text.decode("utf-8", "replace") if isinstance(text, bytes) else text
    s = s.replace("\n", "\\n")
    return s if len(s) <= limit else s[: limit - 3] + "..."


# ---------------------------------------------------------------- raster comparison
def tiff_metrics(
    got_path: str | os.PathLike[str],
    want_path: str | os.PathLike[str],
    *,
    abs_tol: float = 0.0,
    rel_tol: float = 0.0,
) -> dict:
    """Compare two GeoTIFFs via the committed terrio canonical TIFF reader."""
    if oracle_tiff is None:
        raise RuntimeError("tools/terrio-parity/oracle_tiff.py unavailable")
    gp = Path(got_path)
    wp = Path(want_path)
    got = oracle_tiff.read_tiff_bytes(gp.read_bytes())
    want = oracle_tiff.read_tiff_bytes(wp.read_bytes())
    meta_ok: dict[str, bool] = {}
    for key in ("cols", "rows", "data_type", "nodata", "epsg", "geo_transform"):
        va, vb = got.get(key), want.get(key)
        if key == "geo_transform" and isinstance(va, list) and isinstance(vb, list):
            eq = len(va) == len(vb) and all(abs(x - y) <= 1e-9 for x, y in zip(va, vb))
        else:
            eq = va == vb
        meta_ok[key] = eq
    gv = got.get("values") or []
    wv = want.get("values") or []
    diffs = 0
    tol_diffs = 0
    max_abs = 0.0
    max_rel = 0.0
    n = min(len(gv), len(wv))
    if len(gv) != len(wv):
        tol_diffs += abs(len(gv) - len(wv))
    for i in range(n):
        x, y = gv[i], wv[i]
        if x == y or (
            isinstance(x, float)
            and isinstance(y, float)
            and math.isnan(x)
            and math.isnan(y)
        ):
            continue
        diffs += 1
        d = abs(x - y)
        if d > max_abs:
            max_abs = d
        scale = max(abs(x), abs(y))
        if scale > 0:
            r = d / scale
            if r > max_rel:
                max_rel = r
        if d > abs_tol + rel_tol * scale:
            tol_diffs += 1
    return {
        "metadata_equal": all(meta_ok.values()),
        "metadata": meta_ok,
        "cells": n,
        "value_diffs": diffs,
        "tol_diffs": tol_diffs,
        "max_abs": max_abs,
        "max_rel": max_rel,
        "bytes_equal": gp.read_bytes() == wp.read_bytes(),
    }


def tiff_pass(
    got_path: str | os.PathLike[str],
    want_path: str | os.PathLike[str],
    *,
    abs_tol: float = 0.0,
    rel_tol: float = 0.0,
) -> tuple[bool, str]:
    m = tiff_metrics(got_path, want_path, abs_tol=abs_tol, rel_tol=rel_tol)
    ok = m["metadata_equal"] and m["tol_diffs"] == 0
    detail = (
        f"meta={'ok' if m['metadata_equal'] else 'DIFF'}, "
        f"diffs={m['value_diffs']}/{m['cells']}, max_abs={m['max_abs']:.3g}"
    )
    if m["tol_diffs"]:
        detail += f", over_tol={m['tol_diffs']}"
    return ok, detail


# ---------------------------------------------------------------- GeoPackage comparison
def gpkg_schema_rows(path: str | os.PathLike[str]) -> dict:
    """Read feature layers/columns/rows (including geometry blobs) read-only."""
    p = Path(path)
    conn = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
    try:
        out: dict = {}
        contents = conn.execute(
            "select table_name, srs_id from gpkg_contents where data_type='features'"
        ).fetchall()
        for table, srs in contents:
            cols = [
                (r[1], r[2])
                for r in conn.execute(f'pragma table_info("{table}")').fetchall()
            ]
            rows = conn.execute(f'select * from "{table}" order by fid').fetchall()
            out[table] = {"srs": srs, "columns": cols, "rows": rows}
        return out
    finally:
        conn.close()


def gpkg_pass(got_path: str | os.PathLike[str], want_path: str | os.PathLike[str]) -> tuple[bool, str]:
    try:
        got = gpkg_schema_rows(got_path)
        want = gpkg_schema_rows(want_path)
    except Exception as exc:
        return False, f"error={exc}"
    ok = got == want
    if ok:
        layers = list(want)
        n = sum(len(v["rows"]) for v in want.values())
        return True, f"layers={','.join(layers)}, features={n}, geometry_blobs=exact"
    detail = f"layers={list(got)} vs {list(want)}"
    for layer in sorted(set(got) & set(want)):
        if got[layer]["columns"] != want[layer]["columns"]:
            detail += f"; {layer}: columns differ"
        elif got[layer]["rows"] != want[layer]["rows"]:
            detail += (
                f"; {layer}: features {len(got[layer]['rows'])} vs "
                f"{len(want[layer]['rows'])}"
            )
    return False, detail


# ---------------------------------------------------------------- GeoJSON / JSON comparison
def _num_close(a, b, tol: float) -> bool:
    if a == b:
        return True
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        if isinstance(a, float) or isinstance(b, float):
            return math.isnan(a) and math.isnan(b) or abs(a - b) <= tol
        return False
    return False


def _compare_json_value(a, b, *, num_tol: float, key_order: bool) -> tuple[bool, float]:
    """Return (equal, max numeric diff)."""
    if isinstance(a, dict) and isinstance(b, dict):
        keys_ok = list(a.keys()) == list(b.keys()) if key_order else set(a.keys()) == set(b.keys())
        if not keys_ok:
            return False, 0.0
        maxd = 0.0
        for k in a:
            ok, d = _compare_json_value(a[k], b[k], num_tol=num_tol, key_order=key_order)
            if not ok:
                return False, max(maxd, d)
            maxd = max(maxd, d)
        return True, maxd
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return False, 0.0
        maxd = 0.0
        for x, y in zip(a, b):
            ok, d = _compare_json_value(x, y, num_tol=num_tol, key_order=key_order)
            if not ok:
                return False, max(maxd, d)
            maxd = max(maxd, d)
        return True, maxd
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b, 0.0
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if a == b:
            return True, 0.0
        if (isinstance(a, float) or isinstance(b, float)) and math.isnan(a) and math.isnan(b):
            return True, 0.0
        d = abs(a - b)
        if (isinstance(a, float) or isinstance(b, float)) and d <= num_tol:
            return True, d
        return False, d
    return a == b, 0.0


def compare_geojson(
    got_path: str | os.PathLike[str],
    want_path: str | os.PathLike[str],
    *,
    coord_tol: float = 0.0,
    prop_tol: float = 0.0,
) -> dict:
    """Compare two GeoJSON files semantically with explicit coordinate/property tolerances."""
    gp = Path(got_path)
    wp = Path(want_path)
    gb = gp.read_bytes()
    wb = wp.read_bytes()
    out = {
        "bytes_equal": gb == wb,
        "json_equal": False,
        "features_equal": False,
        "props_equal": False,
        "props_max_diff": 0.0,
        "topology_equal": False,
        "coord_max_diff": 0.0,
        "coord_mismatches": 0,
        "features": 0,
        "want_features": 0,
        "error": "",
    }
    try:
        got = json.loads(gb)
        want = json.loads(wb)
    except Exception as exc:
        out["error"] = str(exc)
        return out
    out["json_equal"] = got == want
    gf = got.get("features") or []
    wf = want.get("features") or []
    out["features"] = len(gf)
    out["want_features"] = len(wf)
    out["topology_equal"] = (
        list(got.keys()) == list(want.keys())
        and got.get("type") == want.get("type")
        and got.get("name") == want.get("name")
        and len(gf) == len(wf)
    )
    props_ok = True
    props_max = 0.0
    for a, b in zip(gf, wf):
        if not isinstance(a, dict) or not isinstance(b, dict):
            props_ok = False
            continue
        if a.get("type") != b.get("type"):
            props_ok = False
        ok, d = _compare_json_value(
            a.get("properties"), b.get("properties"), num_tol=prop_tol, key_order=True
        )
        if not ok:
            props_ok = False
        props_max = max(props_max, d)
    out["props_equal"] = props_ok
    out["props_max_diff"] = props_max

    def compare_geom(a, b) -> tuple[bool, float, int]:
        if isinstance(a, dict) and isinstance(b, dict):
            if list(a.keys()) != list(b.keys()) or a.get("type") != b.get("type"):
                return False, 0.0, 1
            maxd = 0.0
            mism = 0
            if "coordinates" in a:
                ok, d, m = compare_coords(a.get("coordinates"), b.get("coordinates"))
                if not ok:
                    return False, d, m
                maxd = max(maxd, d)
                mism += m
            for key in ("geometries",):
                if key in a:
                    return compare_coords(a[key], b.get(key))
            if maxd == 0.0 and mism == 0:
                # compare any additional geometry metadata keys
                for key in a:
                    if key in ("type", "coordinates", "geometries"):
                        continue
                    if a[key] != b.get(key):
                        return False, 0.0, 1
            return True, maxd, mism
        return a == b, 0.0, 0 if a == b else 1

    def compare_coords(a, b) -> tuple[bool, float, int]:
        if isinstance(a, list) and isinstance(b, list):
            if len(a) != len(b):
                return False, 0.0, 1
            maxd = 0.0
            mism = 0
            for x, y in zip(a, b):
                ok, d, m = compare_coords(x, y)
                if not ok:
                    return False, d, m
                maxd = max(maxd, d)
                mism += m
            return True, maxd, mism
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
            d = abs(a - b)
            if d <= coord_tol:
                return True, d, 0
            return False, d, 1
        ok = a == b
        return ok, 0.0, 0 if ok else 1

    geo_ok = True
    max_coord = 0.0
    mismatches = 0
    # Avoid duplicate geometry comparisons: compare each feature's geometry field only.
    for a, b in zip(gf, wf):
        if not isinstance(a, dict) or not isinstance(b, dict):
            geo_ok = False
            mismatches += 1
            continue
        if list(a.keys()) != list(b.keys()):
            geo_ok = False
            mismatches += 1
            continue
        ok, d, m = compare_geom(a.get("geometry"), b.get("geometry"))
        if not ok:
            geo_ok = False
            mismatches += m
        max_coord = max(max_coord, d)
        # non-geometry/non-property fields (id etc) must match exactly
        for k in a:
            if k in ("type", "properties", "geometry"):
                continue
            if a[k] != b.get(k):
                geo_ok = False
                mismatches += 1
    out["coord_max_diff"] = max_coord
    out["coord_mismatches"] = mismatches
    out["features_equal"] = out["topology_equal"] and props_ok and geo_ok
    return out


def geojson_pass(
    got_path: str | os.PathLike[str],
    want_path: str | os.PathLike[str],
    *,
    coord_tol: float = 1e-12,
    prop_tol: float = 1e-12,
) -> tuple[bool, str, dict]:
    m = compare_geojson(got_path, want_path, coord_tol=coord_tol, prop_tol=prop_tol)
    ok = (
        bool(m["features_equal"])
        and m["props_max_diff"] <= prop_tol
        and m["coord_max_diff"] <= coord_tol
    )
    detail = (
        f"features={m['features']}/{m['want_features']}, "
        f"bytes={'exact' if m['bytes_equal'] else 'semantic'}, "
        f"coord_max_diff={m['coord_max_diff']:.3g}, "
        f"prop_max_diff={m['props_max_diff']:.3g}"
    )
    if m["error"]:
        detail += f", error={m['error']}"
    return ok, detail, m


def json_pass(
    got_path: str | os.PathLike[str],
    want_path: str | os.PathLike[str],
    *,
    num_tol: float = 0.0,
    key_order: bool = True,
) -> tuple[bool, str]:
    gp = Path(got_path)
    wp = Path(want_path)
    gb = gp.read_bytes()
    wb = wp.read_bytes()
    try:
        got = json.loads(gb)
        want = json.loads(wb)
    except Exception as exc:
        return False, f"JSON parse error: {exc}"
    ok, maxd = _compare_json_value(got, want, num_tol=num_tol, key_order=key_order)
    detail = (
        f"bytes={'exact' if gb == wb else 'semantic'}, "
        f"max_num_diff={maxd:.3g}"
    )
    return ok, detail


def report_list(prefix: str, bad: list, limit: int = 12) -> None:
    if not bad:
        return
    print(f"  {prefix} failures ({len(bad)}):", flush=True)
    for item in bad[:limit]:
        print(f"    {item}", flush=True)
    if len(bad) > limit:
        print(f"    ... and {len(bad) - limit} more", flush=True)
