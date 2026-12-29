#!/usr/bin/env python3
"""Shared helpers for the committed landnav-maps parity gates in ``tools/parity/``.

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
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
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


def _gpkg_connect_ro(path: str | os.PathLike[str]) -> sqlite3.Connection:
    p = Path(path)
    return sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)


def _gpkg_f32_round(d: float, up: bool) -> float:
    """Match terrio/SQLite R-tree outward float32 bounds."""
    f = struct.unpack(">f", struct.pack(">f", d))[0]
    if up:
        if f < d:
            scaled = d * (1.0 - 1.0 / 8388608.0 if d < 0.0 else 1.0 + 1.0 / 8388608.0)
            return struct.unpack(">f", struct.pack(">f", scaled))[0]
    else:
        if f > d:
            scaled = d * (1.0 + 1.0 / 8388608.0 if d < 0.0 else 1.0 - 1.0 / 8388608.0)
            return struct.unpack(">f", struct.pack(">f", scaled))[0]
    return f


def _gpkg_geom_envelope(blob) -> tuple[float, float, float, float] | None:
    if not isinstance(blob, (bytes, bytearray)) or len(blob) < 8:
        return None
    flags = blob[3]
    env = (flags >> 1) & 0x07
    if env == 1 and len(blob) >= 40:
        return struct.unpack_from("<4d", blob, 8)
    return None


def _parse_rtree_cell(blob: bytes, k: int) -> tuple[int, float, float, float, float]:
    return struct.unpack_from(">Qffff", blob, 4 + k * 24)


def _validate_gpkg_rtree_layer(conn: sqlite3.Connection, table: str) -> tuple[bool, str, list[tuple]]:
    """Validate extension row, shadow tables, tree structure, bounds and packing."""
    rt = f"rtree_{table}_geom"
    issues: list[str] = []
    try:
        meta = {
            r[0]: r[1]
            for r in conn.execute(
                "select name, sql from sqlite_master where name in (?, ?, ?, ?)",
                (rt, f"{rt}_rowid", f"{rt}_node", f"{rt}_parent"),
            ).fetchall()
        }
        expected_sql = {
            rt: f'CREATE VIRTUAL TABLE "{rt}" USING rtree(id, minx, maxx, miny, maxy)',
        }
        if meta.get(rt) != expected_sql[rt]:
            issues.append(f"{table}: virtual table schema missing/differs")
        root_row = conn.execute(
            "select type, tbl_name, rootpage from sqlite_master where name=?", (rt,)
        ).fetchone()
        if root_row != ("table", rt, 0):
            issues.append(f"{table}: virtual table rootpage/type not table/0")

        # Extension row.
        exts = conn.execute(
            "select table_name,column_name,extension_name,definition,scope "
            "from gpkg_extensions where extension_name='gpkg_rtree_index' and table_name=?",
            (table,),
        ).fetchall()
        want_ext = (
            table,
            "geom",
            "gpkg_rtree_index",
            "http://www.geopackage.org/spec120/#extension_rtree",
            "write-only",
        )
        if exts != [want_ext]:
            issues.append(f"{table}: gpkg_rtree_index extension row differs ({exts!r})")

        feature_rows = conn.execute(f'select fid, geom from "{table}" order by fid').fetchall()
        rtree_rows = conn.execute(
            f'select id,minx,maxx,miny,maxy from "{rt}" order by id'
        ).fetchall()
        if len(rtree_rows) != len(feature_rows):
            issues.append(
                f"{table}: rtree count {len(rtree_rows)} != feature count {len(feature_rows)}"
            )
        rtree_by_id = {r[0]: tuple(r[1:]) for r in rtree_rows}
        expected_rows: list[tuple] = []
        feature_envs: dict[int, tuple[float, float, float, float]] = {}
        for fid, blob in feature_rows:
            env = _gpkg_geom_envelope(blob)
            if env is None:
                issues.append(f"{table}: feature {fid} has no XY envelope")
                continue
            feature_envs[fid] = env
            exp = (
                fid,
                _gpkg_f32_round(env[0], False),
                _gpkg_f32_round(env[1], True),
                _gpkg_f32_round(env[2], False),
                _gpkg_f32_round(env[3], True),
            )
            expected_rows.append(exp)
            got = rtree_by_id.get(fid)
            if got != tuple(exp[1:]):
                issues.append(f"{table}: rtree bounds for feature {fid} differ from envelope")
                break
        expected_rows.sort()

        # Shadow tables and node blobs.
        nodes = {}
        for nodeno, data in conn.execute(
            f'select nodeno,data from "{rt}_node" order by nodeno'
        ).fetchall():
            if not isinstance(data, (bytes, bytearray)) or len(data) != 1228:
                issues.append(f"{table}: node {nodeno} blob size != 1228")
                continue
            level, ncell = struct.unpack_from(">HH", data, 0)
            if ncell > 51:
                issues.append(f"{table}: node {nodeno} has {ncell} > 51 cells")
                continue
            nodes[nodeno] = (level, ncell, bytes(data))
        if 1 not in nodes:
            issues.append(f"{table}: missing root node 1")
            return False, "; ".join(issues), expected_rows

        root_depth = nodes[1][0]
        if root_depth > 32:
            issues.append(f"{table}: root depth {root_depth} too large")
        parents = {
            int(r[0]): int(r[1])
            for r in conn.execute(f'select nodeno,parentnode from "{rt}_parent"').fetchall()
        }
        if 1 in parents:
            issues.append(f"{table}: root has parent row")
        for nodeno, (level, ncell, _) in nodes.items():
            if nodeno != 1:
                if level != 0:
                    issues.append(f"{table}: non-root node {nodeno} level {level} != 0")
                if nodeno not in parents or parents[nodeno] not in nodes:
                    issues.append(f"{table}: node {nodeno} missing/invalid parent")
            if nodeno == 1 and level != root_depth:
                issues.append(f"{table}: root level mismatch")

        rowid_map = {
            int(r[0]): int(r[1])
            for r in conn.execute(f'select rowid,nodeno from "{rt}_rowid"').fetchall()
        }
        if len(rowid_map) != len(feature_rows):
            issues.append(
                f"{table}: rowid table count {len(rowid_map)} != {len(feature_rows)}"
            )

        # Traverse from root using root depth; validate parent links and leaf ids.
        leaf_by_feature: dict[int, int] = {}
        stack: list[tuple[int, int]] = [(1, root_depth)]
        visited = 0
        while stack:
            nodeno, depth = stack.pop()
            if nodeno not in nodes:
                issues.append(f"{table}: missing child node {nodeno}")
                continue
            visited += 1
            _, ncell, data = nodes[nodeno]
            cells = [_parse_rtree_cell(data, k) for k in range(ncell)]
            if depth == 0:
                for cid, minx, maxx, miny, maxy in cells:
                    if cid in leaf_by_feature:
                        issues.append(f"{table}: duplicate leaf feature {cid}")
                    leaf_by_feature[int(cid)] = nodeno
                    env = feature_envs.get(int(cid))
                    if env is not None:
                        if not (minx <= env[0] and maxx >= env[1]
                                and miny <= env[2] and maxy >= env[3]):
                            issues.append(f"{table}: leaf cell {cid} does not cover envelope")
            else:
                for cid, minx, maxx, miny, maxy in cells:
                    child = int(cid)
                    if child not in nodes:
                        issues.append(f"{table}: internal cell child {child} missing")
                        continue
                    if parents.get(child) != nodeno:
                        issues.append(f"{table}: child {child} parent != {nodeno}")
                    _, cc, cdata = nodes[child]
                    if cc > 0:
                        ux0 = min(_parse_rtree_cell(cdata, k)[1] for k in range(cc))
                        ux1 = max(_parse_rtree_cell(cdata, k)[2] for k in range(cc))
                        uy0 = min(_parse_rtree_cell(cdata, k)[3] for k in range(cc))
                        uy1 = max(_parse_rtree_cell(cdata, k)[4] for k in range(cc))
                        if not (minx <= ux0 and maxx >= ux1
                                and miny <= uy0 and maxy >= uy1):
                            issues.append(f"{table}: internal cell {child} does not cover child cells")
                    stack.append((child, depth - 1))
        if visited != len(nodes):
            issues.append(f"{table}: tree reachable nodes {visited} != {len(nodes)}")
        if len(leaf_by_feature) != len(feature_rows):
            issues.append(
                f"{table}: leaf feature count {len(leaf_by_feature)} != {len(feature_rows)}"
            )
        for fid in feature_envs:
            if rowid_map.get(fid) != leaf_by_feature.get(fid):
                issues.append(f"{table}: rowid map for feature {fid} does not match leaf node")
                break
        if len(parents) != max(0, len(nodes) - 1):
            issues.append(f"{table}: parent rows {len(parents)} != non-root nodes {len(nodes) - 1}")
    except Exception as exc:
        issues.append(f"{table}: rtree validation error {exc}")
    return not issues, "; ".join(issues), expected_rows


def _rtree_query_boxes(exp_rows: list[tuple]) -> list[tuple[float, float, float, float]]:
    """Deterministic bbox queries over feature-index rows `(id, minx, maxx, miny, maxy)`."""
    if not exp_rows:
        return [(0.0, 0.0, 1.0, 1.0), (10.0, -10.0, 11.0, -9.0)]
    xs0 = [r[1] for r in exp_rows]
    xs1 = [r[2] for r in exp_rows]
    ys0 = [r[3] for r in exp_rows]
    ys1 = [r[4] for r in exp_rows]
    minx, miny, maxx, maxy = min(xs0), min(ys0), max(xs1), max(ys1)
    spanx = max(maxx - minx, 1e-9)
    spany = max(maxy - miny, 1e-9)
    first = exp_rows[0]
    fx0, fx1, fy0, fy1 = first[1], first[2], first[3], first[4]
    cx, cy = (fx0 + fx1) / 2.0, (fy0 + fy1) / 2.0
    return [
        (minx, miny, maxx, maxy),
        # Empty box outside the layer.
        (maxx + spanx + 1.0, miny, maxx + spanx + 2.0, maxy),
        # Edge boxes (zero-width / zero-height at the data bounds).
        (minx, miny, minx, maxy),
        (minx, miny, maxx, miny),
        # First feature envelope and its center point.
        (fx0, fy0, fx1, fy1),
        (cx, cy, cx, cy),
        # Quadrant slices.
        (minx, miny, minx + spanx / 2.0, miny + spany / 2.0),
        (maxx - spanx / 3.0, maxy - spany / 3.0, maxx, maxy),
    ]


def gpkg_rtree_compare(
    got_path: str | os.PathLike[str], want_path: str | os.PathLike[str]
) -> tuple[bool, str]:
    """Validate GeoPackage R-tree extension, shadow tables, triggers and spatial queries."""
    try:
        cg = _gpkg_connect_ro(got_path)
        cw = _gpkg_connect_ro(want_path)
    except Exception as exc:
        return False, f"rtree open error {exc}"
    try:
        issues: list[str] = []
        for conn, label in ((cg, "got"), (cw, "want")):
            integrity = conn.execute("pragma integrity_check").fetchall()
            if integrity != [("ok",)]:
                issues.append(f"{label}: integrity_check={integrity}")
        layers_g = [
            r[0]
            for r in cg.execute(
                "select table_name from gpkg_contents where data_type='features' order by table_name"
            ).fetchall()
        ]
        layers_w = [
            r[0]
            for r in cw.execute(
                "select table_name from gpkg_contents where data_type='features' order by table_name"
            ).fetchall()
        ]
        if layers_g != layers_w:
            issues.append(f"layers differ: {layers_g} vs {layers_w}")
        ext_g = cg.execute(
            "select table_name,column_name,extension_name,definition,scope "
            "from gpkg_extensions order by table_name,column_name,extension_name"
        ).fetchall()
        ext_w = cw.execute(
            "select table_name,column_name,extension_name,definition,scope "
            "from gpkg_extensions order by table_name,column_name,extension_name"
        ).fetchall()
        if ext_g != ext_w:
            issues.append("gpkg_extensions rows differ")
        def norm_triggers(conn) -> list[tuple]:
            rows = conn.execute(
                "select type,name,tbl_name,rootpage,sql from sqlite_master "
                "where type='trigger' order by name"
            ).fetchall()
            # Older GDAL/terrio files spell one keyword "UPDATE of"; SQL is
            # case-insensitive there, so compare the canonical uppercase spelling.
            return [
                (
                    r[0], r[1], r[2], r[3],
                    r[4].replace("UPDATE of ", "UPDATE OF ") if r[4] else r[4],
                )
                for r in rows
            ]
        trig_g = norm_triggers(cg)
        trig_w = norm_triggers(cw)
        if trig_g != trig_w:
            mis = sorted(set(x[1] for x in trig_g) ^ set(x[1] for x in trig_w))
            sql_mis = sorted(
                a[1] for a in trig_g if a[1] in {b[1] for b in trig_w}
                and a not in trig_w
            )
            issues.append(f"trigger schema differs names={mis} sql={sql_mis}")

        queries = 0
        for table in layers_w:
            rg, dg, exp_g = _validate_gpkg_rtree_layer(cg, table)
            rw, dw, exp_w = _validate_gpkg_rtree_layer(cw, table)
            if not rg:
                issues.append(f"got: {dg}")
            if not rw:
                issues.append(f"want: {dw}")
            rt = f"rtree_{table}_geom"
            # Compare feature-level index rows exactly (independent of node clustering).
            rows_g = cg.execute(
                f'select id,minx,maxx,miny,maxy from "{rt}" order by id'
            ).fetchall()
            rows_w = cw.execute(
                f'select id,minx,maxx,miny,maxy from "{rt}" order by id'
            ).fetchall()
            if rows_g != rows_w:
                issues.append(f"{table}: rtree feature rows differ")
            # Schema SQL for virtual table and shadow tables (rootpages differ).
            sch_g = cg.execute(
                "select type,name,tbl_name,sql from sqlite_master "
                "where name in (?, ?, ?, ?) order by name",
                (rt, f"{rt}_rowid", f"{rt}_node", f"{rt}_parent"),
            ).fetchall()
            sch_w = cw.execute(
                "select type,name,tbl_name,sql from sqlite_master "
                "where name in (?, ?, ?, ?) order by name",
                (rt, f"{rt}_rowid", f"{rt}_node", f"{rt}_parent"),
            ).fetchall()
            if sch_g != sch_w:
                issues.append(f"{table}: rtree schema SQL differs")
            # Query parity across full/empty/edge/feature/quadrant boxes.
            for box in _rtree_query_boxes(exp_w):
                qminx, qminy, qmaxx, qmaxy = box
                if qminx > qmaxx or qminy > qmaxy:
                    continue
                params = (qmaxx, qminx, qmaxy, qminy)
                sql = (
                    f'select id from "{rt}" where minx <= ? and maxx >= ? '
                    "and miny <= ? and maxy >= ? order by id"
                )
                ids_g = [r[0] for r in cg.execute(sql, params).fetchall()]
                ids_w = [r[0] for r in cw.execute(sql, params).fetchall()]
                exp_ids = sorted(
                    r[0] for r in exp_w
                    if r[1] <= qmaxx and r[2] >= qminx and r[3] <= qmaxy and r[4] >= qminy
                )
                queries += 1
                if ids_g != ids_w or ids_g != exp_ids:
                    issues.append(
                        f"{table}: rtree query {box} ids differ "
                        f"got={len(ids_g)} want={len(ids_w)} expected={len(exp_ids)}"
                    )
                    break
        if issues:
            return False, "; ".join(issues[:6])
        return True, f"layers={len(layers_w)}, queries={queries}, tree/schema/bounds ok"
    except Exception as exc:
        return False, f"rtree error {exc}"
    finally:
        try:
            cg.close()
        except Exception:
            pass
        try:
            cw.close()
        except Exception:
            pass


def gpkg_pass(got_path: str | os.PathLike[str], want_path: str | os.PathLike[str]) -> tuple[bool, str]:
    try:
        got = gpkg_schema_rows(got_path)
        want = gpkg_schema_rows(want_path)
    except Exception as exc:
        return False, f"error={exc}"
    rows_ok = got == want
    rt_ok, rt_detail = gpkg_rtree_compare(got_path, want_path)
    ok = rows_ok and rt_ok
    if ok:
        layers = list(want)
        n = sum(len(v["rows"]) for v in want.values())
        return True, (
            f"layers={','.join(layers)}, features={n}, geometry_blobs=exact, "
            f"rtree=ok ({rt_detail})"
        )
    detail = f"layers={list(got)} vs {list(want)}"
    if not rows_ok:
        for layer in sorted(set(got) & set(want)):
            if got[layer]["columns"] != want[layer]["columns"]:
                detail += f"; {layer}: columns differ"
            elif got[layer]["rows"] != want[layer]["rows"]:
                detail += (
                    f"; {layer}: features {len(got[layer]['rows'])} vs "
                    f"{len(want[layer]['rows'])}"
                )
    if not rt_ok:
        detail += f"; rtree: {rt_detail}"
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


def _compare_json_value(a, b, *, num_tol: float, key_order: bool, rel_tol: float = 0.0) -> tuple[bool, float]:
    """Return (equal, max numeric diff)."""
    if isinstance(a, dict) and isinstance(b, dict):
        keys_ok = list(a.keys()) == list(b.keys()) if key_order else set(a.keys()) == set(b.keys())
        if not keys_ok:
            return False, 0.0
        maxd = 0.0
        for k in a:
            ok, d = _compare_json_value(a[k], b[k], num_tol=num_tol, key_order=key_order, rel_tol=rel_tol)
            if not ok:
                return False, max(maxd, d)
            maxd = max(maxd, d)
        return True, maxd
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return False, 0.0
        maxd = 0.0
        for x, y in zip(a, b):
            ok, d = _compare_json_value(x, y, num_tol=num_tol, key_order=key_order, rel_tol=rel_tol)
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
        if isinstance(a, float) or isinstance(b, float):
            lim = max(num_tol, max(abs(a), abs(b)) * rel_tol)
            if d <= lim:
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
    rel_tol: float = 0.0,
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
    ok, maxd = _compare_json_value(got, want, num_tol=num_tol, key_order=key_order, rel_tol=rel_tol)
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
