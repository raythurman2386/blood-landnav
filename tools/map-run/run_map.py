#!/usr/bin/env python3
"""Run the pure-Blood LandNav Field Kit against one landnav-maps area.

This is the map-level acceptance harness for the next map run. It reads a
`landnav-maps/areas/<slug>.json` config (resolving `extends`) and the area's prepared
`data/<data_area>/dem_wgs84.tif` READ-ONLY, then:

  1. Runs Blood `landnav-kit geo` helpers and checks the map's geodetic values:
     center UTM vs config, MGRS 100 km square, grid convergence vs config and the
     official `landnav geo` audit (when the Rust binary is present), G-M angle/text,
     and all four corner DMS labels.
  2. Runs Blood `landnav-kit dem` for the full DEM in all six terrain modes
     (hillshade, slope, aspect, TRI, TPI, roughness), records timings, and compares
     every output against a fresh `terrio` 0.15.0 reference on the same DEM using the
     shared `tools/terrio-parity` comparator.
  3. Optionally runs `viewshed` if a projected DEM/observer is supplied (standard
     map `dem_wgs84.tif` is geographic, so viewshed is skipped with a note).
  4. Writes `<out>/report.json` and `<out>/report.md`.

All computation is done by the pure-Blood kit; Python is orchestration/reporting only.
`landnav-maps` is never modified.

Usage:
  python3 tools/map-run/run_map.py --slug rapa_nui \
      --kit /tmp/opencode/landnav-verify/bin/landnav-kit
"""
from __future__ import annotations
import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
TOOLS = ROOT / "tools" / "terrio-parity"
sys.path.insert(0, str(TOOLS))
import oracle_tiff as ot  # noqa: E402
import compare as tcompare  # noqa: E402

DEFAULT_MAPS = Path("/mnt/development/landnav-maps")
DEFAULT_KIT = Path("/tmp/opencode/landnav-verify/bin/landnav-kit")
MODES = ["hillshade", "slope", "aspect", "TRI", "TPI", "roughness"]
DMS_RE = re.compile(r"(\d+)°(\d+)′([\d.]+)″\s*([NSEW])")


def find_kit(explicit):
    for cand in (explicit, shutil.which("landnav-kit"), DEFAULT_KIT):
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


def parse_dms_label(text):
    lat = lon = None
    for m in DMS_RE.finditer(text):
        deg, minute, sec = float(m.group(1)), float(m.group(2)), float(m.group(3))
        hemi = m.group(4)
        val = deg + minute / 60.0 + sec / 3600.0
        if hemi == "N": lat = val
        elif hemi == "S": lat = -val
        elif hemi == "E": lon = val
        elif hemi == "W": lon = -val
    if lat is None or lon is None:
        raise ValueError(f"corner label did not parse: {text!r}")
    return lat, lon


def norm_mgrs(s):
    compact = "".join(str(s).split())
    digits = ""
    rest = ""
    for ch in compact:
        if ch.isdigit() and not rest:
            digits += ch
        else:
            rest += ch
    return (digits.lstrip("0") or "0") + rest.upper()


def run_cmd(cmd, timeout=600):
    t0 = time.perf_counter()
    p = subprocess.run(cmd, text=True, capture_output=True, timeout=timeout)
    ms = (time.perf_counter() - t0) * 1000.0
    return p, ms


def kit_json(kit, args):
    p, ms = run_cmd([str(kit)] + args)
    if p.returncode != 0:
        raise RuntimeError(f"kit {' '.join(args)} failed ({p.returncode}): {p.stderr.strip()}")
    return json.loads(p.stdout), ms


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--slug", required=True)
    ap.add_argument("--landnav-maps", default=str(DEFAULT_MAPS))
    ap.add_argument("--kit", default=None)
    ap.add_argument("--dem", default=None, help="override DEM path (default data/<data_area>/dem_wgs84.tif)")
    ap.add_argument("--data-dir", default=None)
    ap.add_argument("--out", default=None, help="output directory (default /tmp/opencode/map-runs/<slug>)")
    ap.add_argument("--terrio", default="terrio")
    ap.add_argument("--no-terrio", action="store_true")
    ap.add_argument("--modes", default=",".join(MODES))
    ap.add_argument("--byte-abs", type=float, default=1.0,
                    help="hillshade Byte tolerance (default 1 LSB, matching terrio rounding notes; 0 = strict exact)")
    ap.add_argument("--viewshed", action="store_true", help="also run viewshed (requires projected DEM)")
    ap.add_argument("--ox", type=float, default=None)
    ap.add_argument("--oy", type=float, default=None)
    ap.add_argument("--oz", type=float, default=2.0)
    ap.add_argument("--tz", type=float, default=0.0)
    ap.add_argument("--md", type=float, default=0.0)
    args = ap.parse_args()

    maps = Path(args.landnav_maps).resolve()
    areas = maps / "areas"
    cfg = load_config(args.slug, areas)
    kit = find_kit(args.kit)
    out_dir = Path(args.out) if args.out else Path("/tmp/opencode/map-runs") / args.slug
    (out_dir / "blood").mkdir(parents=True, exist_ok=True)
    if not args.no_terrio:
        (out_dir / "terrio").mkdir(parents=True, exist_ok=True)

    report = {
        "schema": "blood-landnav-map-run/v1",
        "slug": args.slug,
        "source_config": str(areas / f"{args.slug}.json"),
        "landnav_maps": str(maps),
        "kit": str(kit),
        "out_dir": str(out_dir),
        "geodetic": {},
        "official_geo_audit": {},
        "terrain": {},
        "viewshed": {},
        "ok": True,
        "failures": [],
    }
    failures = report["failures"]

    def check(name, ok, detail):
        if not ok:
            failures.append(f"{name}: {detail}")
        return {"ok": bool(ok), "detail": detail}

    # ----------------------------------------------------------- geodetic
    center = cfg["center"]
    zone = int(cfg["zone"])
    north = center["lat"] >= 0.0
    hemi = "N" if north else "S"
    geo = report["geodetic"]

    u, u_ms = kit_json(kit, ["geo", "utm", repr(center["lat"]), repr(center["lon"])])
    de = abs(u["easting"] - center["e"])
    dn = abs(u["northing"] - center["n"])
    geo["utm"] = {
        **check("center UTM zone/hemisphere", u["zone"] == zone and u["north"] == north,
                f"kit {u['zone']}{'N' if u['north'] else 'S'} vs config {zone}{hemi}"),
        **check("center UTM easting/northing vs config", de <= 1.0 and dn <= 1.0,
                f"|dE|={de:.6g} m, |dN|={dn:.6g} m (config rounding tolerance 1.0 m)"),
        "kit": u, "config_e": center["e"], "config_n": center["n"],
        "ms": round(u_ms, 3),
    }
    mgrs0, _ = kit_json(kit, ["geo", "mgrs", repr(center["lat"]), repr(center["lon"]), "0"])
    mgrs5, _ = kit_json(kit, ["geo", "mgrs", repr(center["lat"]), repr(center["lon"]), "5"])
    geo["mgrs"] = {
        **check("center MGRS 100 km square", norm_mgrs(mgrs0["mgrs"]) == norm_mgrs(cfg["mgrs_square"]),
                f"kit {mgrs0['mgrs']} vs config {cfg['mgrs_square']}"),
        "square": mgrs0["mgrs"], "precision5": mgrs5["mgrs"],
    }
    conv, _ = kit_json(kit, ["geo", "convergence", str(zone), hemi, repr(center["e"]), repr(center["n"])])
    decl = cfg["declination"]
    conv_cfg = float(decl["conv"])
    geo["convergence"] = {
        **check("grid convergence vs config", abs(conv["deg"] - conv_cfg) <= 0.02,
                f"kit {conv['deg']:+.6f} deg vs config {conv_cfg:+.6f} deg (tol 0.02)"),
        "kit": conv, "config": conv_cfg, "delta_deg": conv["deg"] - conv_cfg,
    }
    wmm_year = int(decl.get("year", 2026))
    try:
        wmm, wmm_ms = kit_json(kit, ["geo", "wmm", repr(center["lat"]), repr(center["lon"]), str(wmm_year)])
        decl_cfg = float(decl["decl"])
        tol = 0.06  # landnav geo DECL_ROUNDING_TOL_DEG
        geo["wmm"] = {
            **check("declination vs WMM year span", wmm["min_deg"] - tol <= decl_cfg <= wmm["max_deg"] + tol,
                    f"config {decl_cfg:+.3f} deg; WMM {wmm_year} span {wmm['min_deg']:+.3f}..{wmm['max_deg']:+.3f} (tol {tol})"),
            "kit": wmm, "config_decl": decl_cfg, "ms": round(wmm_ms, 2),
        }
    except Exception as exc:
        geo["wmm"] = {"ok": False, "detail": str(exc)}
        failures.append("declination vs WMM year span: " + str(exc))
    gm, _ = kit_json(kit, ["geo", "gm", repr(float(decl["decl"])), repr(conv_cfg)])
    gm_cfg = float(decl["gm"])
    gm_ok = abs(gm["gm_deg"] - gm_cfg) <= 0.06
    want_dir = "W" if gm_cfg < 0 else "E"
    text_exact = gm["text"] == decl.get("gm_text", "")
    geo["gm"] = {
        **check("G-M angle vs config", gm_ok and gm["direction"] == want_dir,
                f"kit {gm['gm_deg']:+.6f} {gm['direction']} vs config {gm_cfg:+.6f} {want_dir} (tol 0.06)"),
        "kit": gm, "config": gm_cfg, "gm_text_matches_config": text_exact,
        "note": "" if text_exact else "config gm_text differs from decl-conv formatting (expected if config gm was rounded separately)",
    }
    dms, _ = kit_json(kit, ["geo", "dms", repr(center["lon"]), repr(center["lat"])])
    geo["center_dms"] = dms

    corners = []
    for idx, label in enumerate(cfg.get("corner_labels", [])):
        lat, lon = parse_dms_label(label)
        got, _ = kit_json(kit, ["geo", "parse-latlon", label])
        ok = abs(got["lat"] - lat) <= 1e-12 and abs(got["lon"] - lon) <= 1e-12
        corners.append({
            **check(f"corner {idx} DMS parse", ok,
                    f"kit {got['lat']:.12f},{got['lon']:.12f} vs oracle {lat:.12f},{lon:.12f}"),
            "label": label, "expected": {"lat": lat, "lon": lon}, "kit": got,
        })
    geo["corners"] = corners

    # Official Rust audit cross-check (read-only, when available)
    landnav_bin = maps / "target" / "release" / "landnav"
    if landnav_bin.exists():
        p, ms = run_cmd([str(landnav_bin), "geo", args.slug], timeout=120)
        lines = p.stdout.splitlines()
        conv_line = next((ln for ln in lines if "grid convergence" in ln), "")
        m = re.search(r"computed ([+-]?[0-9.]+)°", conv_line)
        official_conv = float(m.group(1)) if m else None
        checks = [ln.strip() for ln in lines if ln.strip().startswith(("PASS", "FAIL"))]
        all_ok = p.returncode == 0 and all(c.startswith("PASS") for c in checks) and bool(checks)
        report["official_geo_audit"] = {
            **check("official landnav geo audit", all_ok,
                    f"exit {p.returncode}, {sum(c.startswith('PASS') for c in checks)}/{len(checks)} PASS"),
            "checks": checks,
            "computed_convergence_deg": official_conv,
            "ms": round(ms, 2),
        }
        if official_conv is not None:
            geo["convergence"]["official_computed"] = official_conv
            geo["convergence"]["delta_vs_official_printed_deg"] = conv["deg"] - official_conv
            report["geodetic"]["convergence"] = {**geo["convergence"],
                **check("grid convergence vs official audit printed", abs(conv["deg"] - official_conv) <= 1e-4,
                        f"kit {conv['deg']:+.6f} vs official {official_conv:+.4f} (printed 4 decimals)")}
    else:
        report["official_geo_audit"] = {"ok": None, "detail": "official landnav binary not found; skipped"}

    # ------------------------------------------------- declination diagram
    asset = decl.get("asset")
    if asset:
        stem = str(asset)
        if stem.endswith(".png"):
            stem = stem[:-4]
        official_svg = maps / "scripts" / f"{stem}.svg"
        blood_svg = out_dir / "blood" / f"{stem}.svg"
        if official_svg.exists():
            p, ms = run_cmd([str(kit), "declination-svg", repr(float(decl["decl"])),
                             repr(float(decl["conv"])), repr(float(decl["gm"])),
                             str(decl["year"]), str(blood_svg)])
            ok = p.returncode == 0 and blood_svg.exists() and blood_svg.read_bytes() == official_svg.read_bytes()
            report["declination_svg"] = {
                **check("declination diagram SVG exact", ok,
                        f"{blood_svg.name} vs {official_svg.name} ({official_svg.stat().st_size} bytes)"),
                "blood_output": str(blood_svg), "official": str(official_svg),
                "ms": round(ms, 2),
            }
        else:
            report["declination_svg"] = {"ok": None, "detail": f"official SVG not found: {official_svg}"}
    else:
        report["declination_svg"] = {"ok": None, "detail": "config has no declination.asset"}

    # ------------------------------------------------------------- terrain
    data_area = cfg.get("data_area") or args.slug
    data_dir = Path(args.data_dir) if args.data_dir else maps / "data" / data_area
    dem = Path(args.dem) if args.dem else data_dir / "dem_wgs84.tif"
    if not dem.exists():
        raise SystemExit(f"DEM not found: {dem}")
    meta, _ = kit_json(kit, ["info", str(dem)])
    report["dem"] = {"path": str(dem), "info": meta}
    report["terrain"] = {"dem": str(dem), "modes": {}, "terrio": not args.no_terrio}

    terrio_bin = None if args.no_terrio else shutil.which(args.terrio)
    if not args.no_terrio and not terrio_bin:
        report["terrain"]["terrio_note"] = f"{args.terrio} not found; Blood outputs generated but not compared"
    for mode in [m for m in args.modes.split(",") if m]:
        blood_out = out_dir / "blood" / f"{mode}.tif"
        p, ms = run_cmd([str(kit), "dem", mode, str(dem), str(blood_out)])
        entry = {
            "blood_ok": p.returncode == 0 and blood_out.exists(),
            "blood_ms": round(ms, 2),
            "blood_output": str(blood_out),
            "blood_stderr": p.stderr.strip(),
        }
        if not entry["blood_ok"]:
            failures.append(f"terrain {mode}: kit failed ({p.returncode}): {p.stderr.strip()}")
        elif terrio_bin:
            ref_out = out_dir / "terrio" / f"{mode}.tif"
            tp, tms = run_cmd([terrio_bin, "dem", mode, str(dem), str(ref_out)])
            if tp.returncode != 0:
                failures.append(f"terrain {mode}: terrio reference failed: {tp.stderr.strip()}")
            else:
                expected = ot.dump_dict(ot.read_tiff(ref_out))
                actual = ot.dump_dict(ot.read_tiff(blood_out))
                tol = tcompare.tolerance_for(expected["data_type"])
                abs_tol, rel_tol = tol["abs"], tol["rel"]
                if expected["data_type"] == "Byte" and mode == "hillshade":
                    abs_tol = args.byte_abs
                cmp_rep = tcompare.compare_objects(expected, actual, abs_tol=abs_tol, rel_tol=rel_tol)
                exact_mismatches = 0
                if abs_tol > 0.0 or rel_tol > 0.0:
                    ev, av = expected.get("values", []), actual.get("values", [])
                    if isinstance(ev, list) and isinstance(av, list) and len(ev) == len(av):
                        exact_mismatches = sum(1 for x, y in zip(ev, av) if x != y)
                entry.update({
                    "terrio_ms": round(tms, 2),
                    "terrio_output": str(ref_out),
                    "compare": {
                        "ok": cmp_rep["ok"], "data_type": cmp_rep["data_type"],
                        "cols": cmp_rep["cols"], "rows": cmp_rep["rows"],
                        "tolerance": {"abs": abs_tol, "rel": rel_tol},
                        "total": cmp_rep["total"], "mismatches": cmp_rep["mismatches"],
                        "exact_mismatches": exact_mismatches,
                        "max_abs_error": cmp_rep["max_abs_error"],
                        "max_rel_error": cmp_rep["max_rel_error"],
                        "metadata_errors": cmp_rep["metadata_errors"],
                    },
                })
                if not cmp_rep["ok"]:
                    failures.append(f"terrain {mode}: compare failed: {tcompare.format_report(mode, cmp_rep)}")
        report["terrain"]["modes"][mode] = entry

    # ------------------------------------------------------------ viewshed
    if args.viewshed:
        epsg = meta.get("epsg")
        projected = epsg is not None and not (4000 <= epsg <= 4999)
        if not projected:
            report["viewshed"] = {"ok": None, "detail": f"viewshed requires a projected DEM; input EPSG:{epsg} is geographic"}
        else:
            vs_cfg = (cfg.get("prep") or {}).get("viewshed") or {}
            if isinstance(vs_cfg, bool):
                vs_cfg = {}
            ox = args.ox if args.ox is not None else vs_cfg.get("observer_e")
            oy = args.oy if args.oy is not None else vs_cfg.get("observer_n")
            if ox is None or oy is None:
                report["viewshed"] = {"ok": None, "detail": "no observer supplied (use --ox/--oy or prep.viewshed)"}
            else:
                oz = args.oz if args.oz != 2.0 else float(vs_cfg.get("observer_height", args.oz))
                md = args.md if args.md != 0.0 else float(vs_cfg.get("max_distance_m", args.md))
                bs = out_dir / "blood" / "viewshed.tif"
                cmd = [str(kit), "viewshed", "--ox", str(ox), "--oy", str(oy), "--oz", str(oz),
                       "--tz", str(args.tz), "--md", str(md), str(dem), str(bs)]
                p, ms = run_cmd(cmd)
                entry = {"blood_ok": p.returncode == 0 and bs.exists(), "ok": p.returncode == 0 and bs.exists(), "blood_ms": round(ms, 2)}
                if entry["blood_ok"] and terrio_bin:
                    rs = out_dir / "terrio" / "viewshed.tif"
                    tc = [terrio_bin, "viewshed", "--ox", str(ox), "--oy", str(oy), "--oz", str(oz),
                          "--tz", str(args.tz), "--md", str(md), str(dem), str(rs)]
                    tp, tms = run_cmd(tc)
                    if tp.returncode == 0:
                        expected = ot.dump_dict(ot.read_tiff(rs))
                        actual = ot.dump_dict(ot.read_tiff(bs))
                        cmp_rep = tcompare.compare_objects(expected, actual, abs_tol=0.0, rel_tol=0.0)
                        entry["compare"] = {"ok": cmp_rep["ok"], "mismatches": cmp_rep["mismatches"],
                                            "max_abs_error": cmp_rep["max_abs_error"],
                                            "total": cmp_rep["total"]}
                        entry["ok"] = cmp_rep["ok"]
                        if not cmp_rep["ok"]:
                            failures.append("viewshed compare failed")
                    else:
                        failures.append("viewshed terrio reference failed: " + tp.stderr.strip())
                elif not entry["blood_ok"]:
                    entry["ok"] = False
                    failures.append("viewshed kit failed: " + p.stderr.strip())
                report["viewshed"] = entry
    else:
        report["viewshed"] = {"ok": None, "detail": "not requested (pass --viewshed with a projected DEM and --ox/--oy)"}

    report["ok"] = not failures
    (out_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    # Markdown summary
    md = [f"# Blood map run — {args.slug}", ""]
    md.append(f"- status: **{'PASS' if report['ok'] else 'FAIL'}**")
    md.append(f"- config: `{report['source_config']}`")
    md.append(f"- DEM: `{dem}` ({meta['cols']}x{meta['rows']} {meta['data_type']}, EPSG:{meta.get('epsg')})")
    md.append("")
    md.append("## Geodetic")
    for key in ("utm", "mgrs", "convergence", "wmm", "gm"):
        e = geo[key]
        md.append(f"- {'PASS' if e['ok'] else 'FAIL'} **{key}** — {e['detail']}")
    if report["official_geo_audit"].get("checks") is not None:
        md.append(f"- {'PASS' if report['official_geo_audit']['ok'] else 'FAIL'} **official landnav geo** — {report['official_geo_audit']['detail']}")
    bad_corners = [c for c in corners if not c["ok"]]
    md.append(f"- {'PASS' if not bad_corners else 'FAIL'} **corner DMS labels** — {len(corners) - len(bad_corners)}/{len(corners)} parse")
    if report.get("declination_svg", {}).get("ok") is not None:
        ds = report["declination_svg"]
        md.append(f"- {'PASS' if ds['ok'] else 'FAIL'} **declination diagram SVG** — {ds['detail']}")
    md.append("")
    md.append("## Terrain")
    md.append("| mode | Blood ms | terrio ms | compare | max abs | out-of-tol | exact diffs |")
    md.append("|---|---:|---:|---|---:|---:|---:|")
    for mode, e in report["terrain"]["modes"].items():
        if "compare" in e:
            c = e["compare"]
            md.append(f"| {mode} | {e['blood_ms']} | {e['terrio_ms']} | {'PASS' if c['ok'] else 'FAIL'} | {c['max_abs_error']:.6g} | {c['mismatches']}/{c['total']} | {c.get('exact_mismatches', 0)} |")
        else:
            md.append(f"| {mode} | {e['blood_ms']} | — | {'OK' if e['blood_ok'] else 'FAIL'} | — | — |")
    md.append("")
    md.append("## Viewshed")
    md.append(f"- {report['viewshed'].get('detail') or ('PASS' if report['viewshed'].get('ok') else 'FAIL')}")
    if failures:
        md.append("")
        md.append("## Failures")
        for f in failures:
            md.append(f"- {f}")
    (out_dir / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
