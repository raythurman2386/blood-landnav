#!/usr/bin/env python3
"""Compare Blood LandNav raster/terrain outputs against terrio-parity fixtures.

Examples
--------
# Decode a produced GeoTIFF (or JSON dump) and compare to one fixture by case id or path
python3 compare.py check --expected rapa_nui_64x64_int16__slope --actual out/slope.tif
python3 compare.py --expected fixtures/expected/utm_flat_16x16_int16__aspect.json --actual out/aspect.json

# Verify the fixtures themselves: expected JSON vs expected TIFF, and terrio rerun
python3 compare.py self-check

# Compare a directory of outputs named <case-id>.tif (or .json) against the manifest
python3 compare.py suite --dir /tmp/opencode/blood-out

# Run a producer command template for every fixture case and compare each output
# Placeholders: {input} {output} {case} {subcommand} {mode} {args}
python3 compare.py run --cmd "blood-kit {subcommand} {args} {input} {output}" --out-dir /tmp/opencode/kit-out

Tolerance rule (for each pixel where both are finite or both equal):
    abs(expected - actual) <= abs_tol + rel_tol * max(|expected|, |actual|)
Defaults: Byte/Int outputs exact (0, 0); Float32 outputs (1e-3, 1e-5);
Float64 outputs (1e-6, 1e-9). Override with --abs, --rel, or --exact.
Metadata (cols, rows, data_type, nodata, epsg, geo_transform) must match;
geo_transform uses absolute tolerance 1e-9 (override with --geo-tol).
Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

TOOL_DIR = Path(__file__).resolve().parent
FIXTURES_DIR = TOOL_DIR / "fixtures"
MANIFEST_PATH = FIXTURES_DIR / "manifest.json"
sys.path.insert(0, str(TOOL_DIR))
import oracle_tiff as ot  # noqa: E402

DEFAULT_TOLERANCES = {
    "Byte": {"kind": "exact", "abs": 0.0, "rel": 0.0},
    "Int8": {"kind": "exact", "abs": 0.0, "rel": 0.0},
    "Int16": {"kind": "exact", "abs": 0.0, "rel": 0.0},
    "UInt16": {"kind": "exact", "abs": 0.0, "rel": 0.0},
    "Int32": {"kind": "exact", "abs": 0.0, "rel": 0.0},
    "UInt32": {"kind": "exact", "abs": 0.0, "rel": 0.0},
    "Float32": {"kind": "float32", "abs": 1e-3, "rel": 1e-5},
    "Float64": {"kind": "float64", "abs": 1e-6, "rel": 1e-9},
}


def load_manifest(required=False):
    if not MANIFEST_PATH.exists():
        if required:
            raise SystemExit(f"error: manifest not found: {MANIFEST_PATH} "
                             "(run generate_fixtures.py first)")
        return None
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def manifest_case_by_id(manifest, cid):
    if not manifest:
        return None
    for c in manifest.get("cases", []):
        if c["id"] == cid:
            return c
    return None


def resolve_expected(spec, manifest=None):
    """Resolve a case id or path to an expected JSON path."""
    p = Path(spec)
    if p.exists():
        return p
    if manifest:
        c = manifest_case_by_id(manifest, spec)
        if c:
            return FIXTURES_DIR / c["expected_json"]
    for cand in (FIXTURES_DIR / "expected" / spec,
                 FIXTURES_DIR / "expected" / f"{spec}.json"):
        if cand.exists():
            return cand
    raise SystemExit(f"error: expected fixture not found: {spec}")


def load_actual(path):
    """Load an actual result from a TIFF or a JSON dump."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"actual output not found: {p}")
    head = p.read_bytes()[:4]
    is_tiff = head in (b"II*\x00", b"MM\x00*") or head in (b"II+\x00", b"MM\x00+")
    if is_tiff or p.suffix.lower() in (".tif", ".tiff"):
        try:
            dec = ot.read_tiff(p)
        except ot.TiffError as exc:
            raise ValueError(f"cannot decode TIFF {p}: {exc}") from exc
        return ot.dump_dict(dec)
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot parse {p} as TIFF or JSON: {exc}") from exc
    if not isinstance(obj, dict):
        raise ValueError(f"JSON output {p} must be an object")
    return obj


def tolerance_for(expected_dtype, case=None, cli_abs=None, cli_rel=None, exact=False):
    base = dict(DEFAULT_TOLERANCES.get(expected_dtype, {"kind": "custom", "abs": 0.0, "rel": 0.0}))
    if case and isinstance(case.get("tolerance"), dict):
        base.update(case["tolerance"])
    abs_tol = base.get("abs", 0.0)
    rel_tol = base.get("rel", 0.0)
    if exact:
        abs_tol, rel_tol = 0.0, 0.0
    if cli_abs is not None:
        abs_tol = cli_abs
    if cli_rel is not None:
        rel_tol = cli_rel
    return {"kind": base.get("kind", "custom"), "abs": abs_tol, "rel": rel_tol}


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _nan(v):
    return isinstance(v, float) and math.isnan(v)


def compare_objects(expected, actual, *, abs_tol=0.0, rel_tol=0.0,
                    geo_tol=1e-9, max_samples=10):
    """Compare two parity objects; returns a report dict with ok bool."""
    metadata_errors = []
    for key in ("cols", "rows", "data_type", "nodata", "geo_transform", "epsg", "values"):
        if key not in expected:
            metadata_errors.append(f"expected is missing key {key}")
        if key not in actual:
            metadata_errors.append(f"actual is missing key {key}")

    e_cols, e_rows = expected.get("cols"), expected.get("rows")
    a_cols, a_rows = actual.get("cols"), actual.get("rows")
    if e_cols != a_cols:
        metadata_errors.append(f"cols: expected {e_cols}, got {a_cols}")
    if e_rows != a_rows:
        metadata_errors.append(f"rows: expected {e_rows}, got {a_rows}")
    if expected.get("data_type") != actual.get("data_type"):
        metadata_errors.append(
            f"data_type: expected {expected.get('data_type')}, got {actual.get('data_type')}"
        )
    e_epsg, a_epsg = expected.get("epsg"), actual.get("epsg")
    if e_epsg != a_epsg:
        metadata_errors.append(f"epsg: expected {e_epsg}, got {a_epsg}")

    e_nd, a_nd = expected.get("nodata"), actual.get("nodata")
    if e_nd is None or a_nd is None:
        if e_nd is not a_nd:
            metadata_errors.append(f"nodata: expected {e_nd!r}, got {a_nd!r}")
    elif _is_num(e_nd) and _is_num(a_nd):
        if not math.isclose(float(e_nd), float(a_nd), rel_tol=1e-9, abs_tol=1e-6):
            metadata_errors.append(f"nodata: expected {e_nd!r}, got {a_nd!r}")
    elif e_nd != a_nd:
        metadata_errors.append(f"nodata: expected {e_nd!r}, got {a_nd!r}")

    e_gt, a_gt = expected.get("geo_transform"), actual.get("geo_transform")
    if e_gt is None or a_gt is None:
        if e_gt is not a_gt:
            metadata_errors.append(f"geo_transform: expected {e_gt!r}, got {a_gt!r}")
    else:
        if not isinstance(e_gt, (list, tuple)) or not isinstance(a_gt, (list, tuple)) \
                or len(e_gt) != 6 or len(a_gt) != 6:
            metadata_errors.append(f"geo_transform must be 6 numbers: expected {e_gt!r}, got {a_gt!r}")
        else:
            bad = []
            for i, (ev, av) in enumerate(zip(e_gt, a_gt)):
                if not (_is_num(ev) and _is_num(av)) or abs(float(ev) - float(av)) > geo_tol:
                    bad.append((i, ev, av))
            if bad:
                detail = ", ".join(f"[{i}] expected {ev!r} got {av!r}" for i, ev, av in bad)
                metadata_errors.append(f"geo_transform differs beyond {geo_tol:g}: {detail}")

    e_vals = expected.get("values")
    a_vals = actual.get("values")
    values_ok = True
    mismatches = 0
    total = 0
    max_abs = 0.0
    max_rel = 0.0
    max_signed = 0.0  # max actual-expected, useful to see rounding bias
    sample_mismatches = []

    if not isinstance(e_vals, list) or not isinstance(a_vals, list):
        metadata_errors.append("values must be arrays in both expected and actual")
        values_ok = False
    elif _is_num(e_cols) and _is_num(e_rows) and len(e_vals) != int(e_cols) * int(e_rows):
        metadata_errors.append(
            f"expected values length {len(e_vals)} != cols*rows {int(e_cols) * int(e_rows)}"
        )
        values_ok = False
    elif _is_num(a_cols) and _is_num(a_rows) and len(a_vals) != int(a_cols) * int(a_rows):
        metadata_errors.append(
            f"actual values length {len(a_vals)} != cols*rows {int(a_cols) * int(a_rows)}"
        )
        values_ok = False
    elif len(e_vals) != len(a_vals):
        metadata_errors.append(f"values length: expected {len(e_vals)}, got {len(a_vals)}")
        values_ok = False
    else:
        total = len(e_vals)
        cols = int(e_cols) if _is_num(e_cols) else 0
        for idx, (ev, av) in enumerate(zip(e_vals, a_vals)):
            if not (_is_num(ev) and _is_num(av)):
                if type(ev) is type(av) and ev == av:
                    continue
                mismatches += 1
                values_ok = False
                if len(sample_mismatches) < max_samples:
                    sample_mismatches.append({
                        "index": idx, "row": idx // cols if cols else None,
                        "col": idx % cols if cols else None,
                        "expected": ev, "actual": av,
                        "abs_error": None, "tol": None,
                    })
                continue
            if _nan(ev) or _nan(av):
                if _nan(ev) and _nan(av):
                    continue
                mismatches += 1
                values_ok = False
                if len(sample_mismatches) < max_samples:
                    sample_mismatches.append({
                        "index": idx, "row": idx // cols if cols else None,
                        "col": idx % cols if cols else None,
                        "expected": ev, "actual": av,
                        "abs_error": None, "tol": None,
                    })
                continue
            fe, fa = float(ev), float(av)
            diff = abs(fe - fa)
            scale = max(abs(fe), abs(fa))
            tol = abs_tol + rel_tol * scale
            if diff > tol:
                mismatches += 1
                values_ok = False
                if len(sample_mismatches) < max_samples:
                    rel_err = diff / max(abs(fe), 1e-30)
                    sample_mismatches.append({
                        "index": idx,
                        "row": idx // cols if cols else None,
                        "col": idx % cols if cols else None,
                        "expected": ev,
                        "actual": av,
                        "abs_error": diff,
                        "rel_error": rel_err,
                        "tol": tol,
                    })
            if diff >= max_abs:
                max_abs = diff
                max_signed = fa - fe
            denom = max(abs(fe), 1e-30)
            rel_err = diff / denom
            if rel_err > max_rel:
                max_rel = rel_err
    if total == 0 and values_ok:
        values_ok = len(e_vals) == len(a_vals) if isinstance(e_vals, list) and isinstance(a_vals, list) else False

    metadata_ok = not metadata_errors
    ok = metadata_ok and values_ok
    return {
        "ok": ok,
        "metadata_ok": metadata_ok,
        "values_ok": values_ok,
        "metadata_errors": metadata_errors,
        "cols": a_cols,
        "rows": a_rows,
        "data_type": actual.get("data_type"),
        "tolerance": {"abs": abs_tol, "rel": rel_tol},
        "total": total,
        "mismatches": mismatches,
        "max_abs_error": max_abs,
        "max_rel_error": max_rel,
        "sample_mismatches": sample_mismatches,
    }


def format_report(label, report):
    status = "PASS" if report["ok"] else "FAIL"
    lines = [
        f"{status} {label} ({report['data_type']} {report['cols']}x{report['rows']}; "
        f"tol abs={report['tolerance']['abs']:g} rel={report['tolerance']['rel']:g}; "
        f"max_abs={report['max_abs_error']:.6g} max_rel={report['max_rel_error']:.6g}; "
        f"mismatches={report['mismatches']}/{report['total']})"
    ]
    for err in report["metadata_errors"]:
        lines.append(f"  metadata: {err}")
    for s in report["sample_mismatches"]:
        loc = f"row {s['row']}, col {s['col']} (index {s['index']})"
        if s["abs_error"] is None:
            lines.append(f"  sample {loc}: expected {s['expected']!r}, actual {s['actual']!r}")
        else:
            lines.append(
                f"  sample {loc}: expected {s['expected']!r}, actual {s['actual']!r}, "
                f"abs={s['abs_error']:.6g}, tol={s['tol']:.6g}"
            )
    return "\n".join(lines)


def run_check(args, manifest):
    expected_path = resolve_expected(args.expected, manifest)
    try:
        expected = json.loads(expected_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"error: cannot read expected JSON {expected_path}: {exc}", file=sys.stderr)
        return 2
    case = manifest_case_by_id(manifest, args.expected) if manifest else None
    try:
        actual = load_actual(args.actual)
    except (OSError, ValueError) as exc:
        print(f"FAIL {args.expected}: {exc}")
        return 1
    tol = tolerance_for(expected.get("data_type"), case,
                        cli_abs=args.abs, cli_rel=args.rel, exact=args.exact)
    report = compare_objects(expected, actual, abs_tol=tol["abs"], rel_tol=tol["rel"],
                             geo_tol=args.geo_tol, max_samples=args.max_samples)
    report["label"] = args.expected
    report["expected"] = str(expected_path)
    report["actual"] = str(Path(args.actual).resolve())
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_report(args.expected, report))
    if args.json_report:
        Path(args.json_report).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0 if report["ok"] else 1


def _select_cases(manifest, pattern):
    cases = manifest.get("cases", [])
    if pattern:
        cases = [c for c in cases if pattern in c["id"]]
    return cases


def _run_terrio_case(case, out_path):
    terrio = os.environ.get("TERRIO", "terrio")
    in_path = (FIXTURES_DIR / case["input"]).resolve()
    cmd = [terrio] + list(case["subcommand"]) + list(case.get("args", [])) + [str(in_path), str(out_path)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"terrio failed ({proc.returncode}): {' '.join(shlex.quote(c) for c in cmd)}\n"
            f"{proc.stderr.strip()}"
        )


def run_self_check(args, manifest):
    if manifest is None:
        print("error: fixtures/manifest.json missing; run generate_fixtures.py", file=sys.stderr)
        return 2
    cases = _select_cases(manifest, args.filter)
    if not cases:
        print("error: no cases matched", file=sys.stderr)
        return 2
    failures = []
    reports = []
    tmp_dir = None
    try:
        if not args.no_rerun:
            base = Path("/tmp/opencode") if Path("/tmp/opencode").exists() else None
            tmp_dir = tempfile.mkdtemp(prefix="terrio-parity-selfcheck-", dir=str(base) if base else None)
        for case in cases:
            cid = case["id"]
            exp_json_path = FIXTURES_DIR / case["expected_json"]
            exp_tif_path = FIXTURES_DIR / case["expected_tiff"]
            expected = json.loads(exp_json_path.read_text(encoding="utf-8"))
            # 1) expected JSON vs expected TIFF decoded by oracle_tiff (exact canonical match)
            decoded_tif = ot.dump_dict(ot.read_tiff(exp_tif_path))
            r1 = compare_objects(expected, decoded_tif, abs_tol=0.0, rel_tol=0.0,
                                 geo_tol=1e-12, max_samples=args.max_samples)
            r1["label"] = f"{cid} [expected JSON vs expected TIFF]"
            reports.append(r1)
            if not r1["ok"]:
                failures.append(format_report(cid + " [expected JSON vs expected TIFF]", r1))
            # 2) rerun terrio and compare to expected JSON (oracle vs itself)
            if not args.no_rerun:
                out_path = Path(tmp_dir) / f"{cid}.tif"
                try:
                    _run_terrio_case(case, out_path)
                    actual = load_actual(out_path)
                    tol = tolerance_for(expected.get("data_type"), case,
                                        cli_abs=args.abs, cli_rel=args.rel, exact=args.exact)
                    r2 = compare_objects(expected, actual, abs_tol=tol["abs"], rel_tol=tol["rel"],
                                         geo_tol=args.geo_tol, max_samples=args.max_samples)
                except Exception as exc:
                    r2 = {
                        "ok": False, "metadata_ok": False, "values_ok": False,
                        "metadata_errors": [str(exc)], "cols": None, "rows": None,
                        "data_type": "?", "tolerance": {"abs": 0, "rel": 0},
                        "total": 0, "mismatches": 0, "max_abs_error": 0,
                        "max_rel_error": 0, "sample_mismatches": [],
                    }
                r2["label"] = f"{cid} [terrio rerun vs expected JSON]"
                reports.append(r2)
                if not r2["ok"]:
                    failures.append(format_report(cid + " [terrio rerun vs expected JSON]", r2))
            else:
                r2 = None
            if not args.quiet:
                print(f"PASS {cid}" if r1["ok"] and (r2 is None or r2["ok"])
                      else f"FAIL {cid}")
        print(f"\nSelf-check: {len(cases)} cases, "
              f"{len(reports)} checks, {len(failures)} failures"
              + (" (terrio rerun skipped)" if args.no_rerun else ""))
        for f in failures:
            print(f)
        if args.json_report:
            Path(args.json_report).write_text(
                json.dumps({"ok": not failures, "reports": reports}, indent=2) + "\n",
                encoding="utf-8",
            )
        return 0 if not failures else 1
    finally:
        if tmp_dir:
            import shutil
            shutil.rmtree(tmp_dir, ignore_errors=True)


def run_suite(args, manifest):
    if manifest is None:
        print("error: fixtures/manifest.json missing; run generate_fixtures.py", file=sys.stderr)
        return 2
    out_dir = Path(args.dir)
    if not out_dir.is_dir():
        print(f"error: suite directory not found: {out_dir}", file=sys.stderr)
        return 2
    cases = _select_cases(manifest, args.filter)
    if not cases:
        print("error: no cases matched", file=sys.stderr)
        return 2
    reports = []
    failures = 0
    for case in cases:
        cid = case["id"]
        exp_json = FIXTURES_DIR / case["expected_json"]
        expected = json.loads(exp_json.read_text(encoding="utf-8"))
        candidates = []
        for ext in (args.ext or (".tif", ".json", "")):
            candidates.append(out_dir / f"{cid}{ext}")
        actual_path = next((p for p in candidates if p.exists()), None)
        if actual_path is None:
            failures += 1
            rep = {
                "ok": False, "label": cid, "metadata_ok": False, "values_ok": False,
                "metadata_errors": [f"missing output under {out_dir} for {cid}"],
                "cols": None, "rows": None, "data_type": "?", "tolerance": {"abs": 0, "rel": 0},
                "total": 0, "mismatches": 0, "max_abs_error": 0, "max_rel_error": 0,
                "sample_mismatches": [],
            }
            reports.append(rep)
            if not args.quiet:
                print(format_report(cid, rep))
            continue
        try:
            actual = load_actual(actual_path)
            tol = tolerance_for(expected.get("data_type"), case,
                                cli_abs=args.abs, cli_rel=args.rel, exact=args.exact)
            rep = compare_objects(expected, actual, abs_tol=tol["abs"], rel_tol=tol["rel"],
                                  geo_tol=args.geo_tol, max_samples=args.max_samples)
        except Exception as exc:
            rep = {
                "ok": False, "label": cid, "metadata_ok": False, "values_ok": False,
                "metadata_errors": [str(exc)], "cols": None, "rows": None, "data_type": "?",
                "tolerance": {"abs": 0, "rel": 0}, "total": 0, "mismatches": 0,
                "max_abs_error": 0, "max_rel_error": 0, "sample_mismatches": [],
            }
        rep["label"] = cid
        rep["actual"] = str(actual_path)
        reports.append(rep)
        if not rep["ok"]:
            failures += 1
        if not args.quiet or not rep["ok"]:
            print(format_report(cid, rep))
    passed = len(cases) - failures
    print(f"\nSuite: {passed}/{len(cases)} passed, {failures} failed")
    if args.json_report:
        Path(args.json_report).write_text(
            json.dumps({"ok": failures == 0, "reports": reports}, indent=2) + "\n",
            encoding="utf-8",
        )
    return 0 if failures == 0 else 1


def run_producer(args, manifest):
    if manifest is None:
        print("error: fixtures/manifest.json missing; run generate_fixtures.py", file=sys.stderr)
        return 2
    if "{output}" not in args.cmd:
        print("error: --cmd template must contain {output}", file=sys.stderr)
        return 2
    cases = _select_cases(manifest, args.filter)
    if not cases:
        print("error: no cases matched", file=sys.stderr)
        return 2
    if args.out_dir:
        out_dir = Path(args.out_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        cleanup = False
    else:
        base = Path("/tmp/opencode") if Path("/tmp/opencode").exists() else None
        out_dir = Path(tempfile.mkdtemp(prefix="terrio-parity-blood-", dir=str(base) if base else None))
        cleanup = False  # keep outputs for inspection; path is printed
    reports = []
    failures = 0
    for case in cases:
        cid = case["id"]
        in_path = (FIXTURES_DIR / case["input"]).resolve()
        out_path = out_dir / f"{cid}{args.ext}"
        if out_path.exists():
            out_path.unlink()
        subcommand = " ".join(case["subcommand"])
        mode = case["subcommand"][-1]
        arg_tokens = [shlex.quote(a) for a in case.get("args", [])]
        cmd = args.cmd
        replacements = {
            "{input}": str(in_path),
            "{output}": str(out_path),
            "{case}": cid,
            "{subcommand}": subcommand,
            "{mode}": mode,
            "{args}": " ".join(arg_tokens),
        }
        for k, v in replacements.items():
            cmd = cmd.replace(k, v)
        try:
            proc = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                                  timeout=args.timeout)
            if proc.returncode != 0:
                raise RuntimeError(
                    f"producer exited {proc.returncode}: {cmd}\n"
                    f"stderr: {proc.stderr.strip()[-2000:]}"
                )
            expected = json.loads((FIXTURES_DIR / case["expected_json"]).read_text(encoding="utf-8"))
            actual = load_actual(out_path)
            tol = tolerance_for(expected.get("data_type"), case,
                                cli_abs=args.abs, cli_rel=args.rel, exact=args.exact)
            rep = compare_objects(expected, actual, abs_tol=tol["abs"], rel_tol=tol["rel"],
                                  geo_tol=args.geo_tol, max_samples=args.max_samples)
        except Exception as exc:
            rep = {
                "ok": False, "metadata_ok": False, "values_ok": False,
                "metadata_errors": [str(exc)], "cols": None, "rows": None,
                "data_type": "?", "tolerance": {"abs": 0, "rel": 0}, "total": 0,
                "mismatches": 0, "max_abs_error": 0, "max_rel_error": 0,
                "sample_mismatches": [],
            }
        rep["label"] = cid
        rep["actual"] = str(out_path)
        rep["cmd"] = cmd
        reports.append(rep)
        if not rep["ok"]:
            failures += 1
        if not args.quiet or not rep["ok"]:
            print(format_report(cid, rep))
    passed = len(cases) - failures
    print(f"\nRun: {passed}/{len(cases)} passed, {failures} failed; outputs in {out_dir}")
    if args.json_report:
        Path(args.json_report).write_text(
            json.dumps({"ok": failures == 0, "reports": reports}, indent=2) + "\n",
            encoding="utf-8",
        )
    return 0 if failures == 0 else 1


def cmd_list(args, manifest):
    if manifest is None:
        print("error: fixtures/manifest.json missing", file=sys.stderr)
        return 2
    cases = _select_cases(manifest, args.filter)
    for c in cases:
        args_txt = " ".join(c.get("args", []))
        sub = " ".join(c["subcommand"])
        print(f"{c['id']}\t{c['input']}\t{sub} {args_txt}\t{c['expected_data_type']}\t"
              f"{c['cols']}x{c['rows']}")
    print(f"{len(cases)} cases")
    return 0


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--abs", type=float, default=None,
                        help="override absolute tolerance")
    common.add_argument("--rel", type=float, default=None,
                        help="override relative tolerance")
    common.add_argument("--exact", action="store_true",
                        help="require exact value equality (abs=0, rel=0)")
    common.add_argument("--geo-tol", type=float, default=1e-9,
                        help="geo_transform absolute tolerance (default 1e-9)")
    common.add_argument("--max-samples", type=int, default=10,
                        help="maximum sample mismatches to print (default 10)")
    common.add_argument("--json-report", metavar="PATH",
                        help="write machine-readable JSON report to PATH")
    common.add_argument("-q", "--quiet", action="store_true",
                        help="only print failures for multi-case commands")
    common.add_argument("--filter", metavar="SUBSTR", default=None,
                        help="only cases whose id contains SUBSTR")

    parser = argparse.ArgumentParser(
        description="Compare Blood LandNav outputs against terrio-parity fixtures.",
        epilog=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", parents=[common],
                             help="compare one expected fixture with an actual TIFF/JSON")
    p_check.add_argument("--expected", required=True,
                         help="case id (e.g. rapa_nui_64x64_int16__slope) or expected JSON path")
    p_check.add_argument("--actual", required=True, help="produced TIFF or JSON path")
    p_check.add_argument("--json", action="store_true", help="print full JSON report")
    p_check.set_defaults(func=run_check, multi=False)

    p_self = sub.add_parser("self-check", parents=[common],
                            help="verify fixtures: expected JSON == decoded expected TIFF, "
                                 "and rerun terrio vs expected")
    p_self.add_argument("--no-rerun", action="store_true",
                        help="skip rerunning terrio (only compare stored JSON/TIFF)")
    p_self.set_defaults(func=run_self_check, multi=True)

    p_suite = sub.add_parser("suite", parents=[common],
                             help="compare a directory of <case-id>.tif/.json outputs")
    p_suite.add_argument("--dir", required=True, help="directory containing produced outputs")
    p_suite.add_argument("--ext", default=None,
                         help="force one output extension (e.g. .tif or .json); "
                              "default tries .tif then .json")
    p_suite.set_defaults(func=run_suite, multi=True)

    p_run = sub.add_parser("run", parents=[common],
                           help="run a producer command template per case and compare")
    p_run.add_argument("--cmd", required=True,
                       help="shell command template with placeholders {input} {output} "
                            "{case} {subcommand} {mode} {args}")
    p_run.add_argument("--out-dir", default=None,
                       help="directory for produced outputs (default temp under /tmp/opencode)")
    p_run.add_argument("--ext", default=".tif", help="output extension (default .tif)")
    p_run.add_argument("--timeout", type=float, default=120.0,
                       help="per-case timeout seconds (default 120)")
    p_run.set_defaults(func=run_producer, multi=True)

    p_list = sub.add_parser("list", help="list fixture cases")
    p_list.add_argument("--filter", metavar="SUBSTR", default=None)
    p_list.set_defaults(func=cmd_list, multi=False)
    return parser


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    # Allow `compare.py --expected X --actual Y` as shorthand for `check`.
    if argv and argv[0] not in ("check", "self-check", "suite", "run", "list",
                                "-h", "--help") and (
            "--expected" in argv or "--actual" in argv):
        argv = ["check"] + argv
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "list":
        return cmd_list(args, load_manifest())
    manifest = load_manifest()
    return args.func(args, manifest)


if __name__ == "__main__":
    raise SystemExit(main())
