#!/usr/bin/env python3
"""Reproducibly extract parity fixtures for `landnav-geo` from landnav-maps.

Reads (never writes) /mnt/development/landnav-maps:
  - areas/*.json (resolving `extends` chains exactly like src/config.rs deep_merge)
  - `target/release/landnav geo` output (the canonical Rust geodetic audit)
  - web/js/map-core.js (JS oracle via extract_js_oracle.js)

and runs the small Rust oracle in tools/parity/oracle-rs (mgrs-convert 0.1.0) for edge cases.

Usage:
  python3 tools/parity/extract_fixtures.py \
    [--landnav-maps /mnt/development/landnav-maps] \
    [--oracle tools/parity/oracle-rs/target/release/landnav-geo-oracle] \
    [--out-dir tools/parity/fixtures]

Writes sheets.json, edge_cases.json and js_cases.json (plus js_input.json under the
output directory's parent/tmp only if --keep-input is passed).
"""
from __future__ import annotations
import argparse
import json
import math
import random
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_MAPS = Path("/mnt/development/landnav-maps")
DEFAULT_ORACLE = HERE / "oracle-rs" / "target" / "release" / "landnav-geo-oracle"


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


def load_config(slug: str, areas_dir: Path, cache: dict):
    if slug in cache:
        return cache[slug]
    raw = json.loads((areas_dir / f"{slug}.json").read_text())
    if "extends" in raw:
        base = load_config(raw["extends"], areas_dir, cache)
        merged = deep_merge(base, raw)
    else:
        merged = raw
    cache[slug] = merged
    return merged


def parse_dms_label(text: str):
    pat = re.compile(r"(\d+)°(\d+)′([\d.]+)″\s*([NSEW])")
    lat = lon = None
    for m in pat.finditer(text):
        deg = float(m.group(1))
        minute = float(m.group(2))
        sec = float(m.group(3))
        hemi = m.group(4)
        value = deg + minute / 60.0 + sec / 3600.0
        if hemi == "N":
            lat = value
        elif hemi == "S":
            lat = -value
        elif hemi == "E":
            lon = value
        elif hemi == "W":
            lon = -value
    if lat is None or lon is None:
        raise ValueError(f"corner label did not parse: {text!r}")
    return lat, lon


def parse_geo_output(text: str):
    sections = {}
    current = None
    for line in text.splitlines():
        m = re.match(r"^== (.+)$", line)
        if m:
            current = m.group(1).strip()
            sections[current] = {}
            continue
        if current is None:
            continue
        m = re.match(r"^\s+(PASS|FAIL)\s+(.+?)\s+\[(.*)\]$", line)
        if m:
            sections[current][m.group(2).strip()] = {
                "ok": m.group(1) == "PASS",
                "detail": m.group(3),
            }
    # Pull the computed values out of the audit detail strings.
    for slug, checks in sections.items():
        conv = checks.get("grid convergence", {}).get("detail", "")
        m = re.search(r"computed ([+-]?[0-9.]+)°", conv)
        if m:
            checks["grid convergence"]["computed"] = float(m.group(1))
        sq = checks.get("MGRS square", {}).get("detail", "")
        m = re.search(r'computed "([^"]+)"', sq)
        if m:
            checks["MGRS square"]["computed"] = m.group(1)
    return sections


def run_oracle(oracle: Path, lines: list[str]):
    if not oracle.exists():
        raise SystemExit(
            f"missing Rust oracle binary {oracle}; build it with:\n"
            f"  cargo build --release --offline --manifest-path {HERE / 'oracle-rs' / 'Cargo.toml'}"
        )
    proc = subprocess.run(
        [str(oracle)], input="\n".join(lines) + "\n", text=True,
        capture_output=True, check=True,
    )
    return proc.stdout.strip().splitlines()


def py_dms_short(value: float, precise: bool) -> str:
    """Exact mirror of src/declination.rs dms(value, precise) / scripts/make_declination.py."""
    hemi = "E" if value >= 0 else "W"
    v = abs(value)
    deg = int(v)
    minutes = (v - deg) * 60.0
    minute = round(minutes) if precise else int(minutes)
    if minute == 60:
        deg += 1
        minute = 0
    return f"{deg}°{minute:02d}′{hemi}"


def py_gm_mils(deg: float) -> int:
    return round(abs(deg) * 17.7777778 / 10.0) * 10


def py_conv_mils(deg: float) -> int:
    return round(abs(deg) * 17.7777778)


def edge_latlon_points():
    return [
        ("equator_prime", 0.0, 0.0),
        ("equator_west", 0.0, -0.0001),
        ("equator_east", 0.0, 0.0001),
        ("zone31_edge_east", 0.0, 5.999999),
        ("zone32_edge_east", 0.0, 6.0),
        ("antimeridian_east", 10.0, 179.999999),
        ("antimeridian_west", 10.0, -179.999999),
        ("lon_180", 10.0, 180.0),
        ("lon_neg180", 10.0, -180.0),
        ("zone17_west_edge", 37.86, -84.0),
        ("zone17_west_inside", 37.86, -83.999999),
        ("zone17_east_inside", 37.86, -78.000001),
        ("zone17_east_edge", 37.86, -78.0),
        ("slade", 37.860342945, -83.597444784),
        ("kilauea", 19.416750963, -155.261765003),
        ("machu_picchu", -13.163413425, -72.550732725),
        ("table_mountain", -33.939744173, 18.408708237),
        ("norway_inside", 60.0, 3.0),
        ("norway_east_inside", 60.0, 11.999999),
        ("norway_south_edge", 56.0, 5.0),
        ("norway_north_edge", 64.0, 5.0),
        ("svalbard_31", 78.0, 5.0),
        ("svalbard_33", 78.0, 10.0),
        ("svalbard_35", 78.0, 25.0),
        ("svalbard_37", 78.0, 40.0),
        ("svalbard_edge_0", 78.0, -0.0001),
        ("svalbard_edge_9", 78.0, 9.0),
        ("svalbard_edge_21", 78.0, 21.0),
        ("svalbard_edge_33", 78.0, 33.0),
        ("svalbard_edge_42", 78.0, 42.0),
        ("high_lat_83", 83.999999, 10.0),
        ("ups_north_84", 84.0, 10.0),
        ("ups_north_pole", 90.0, 0.0),
        ("ups_north_pole_lon", 90.0, 123.0),
        ("ups_south_pole", -90.0, 0.0),
        ("ups_south_pole_lon", -90.0, -45.0),
        ("ups_north_89", 89.9999999, 10.0),
        ("ups_south_89", -89.9999999, 10.0),
        ("utm_south_80", -80.0, 10.0),
        ("ups_south_80", -80.000001, 10.0),
        ("ups_south_85", -85.0, 0.0),
        ("ups_south_85_east", -85.0, 90.0),
        ("band_8_north", 8.0, 0.0),
        ("band_8_below", 7.999999, 0.0),
        ("band_neg8", -8.0, 0.0),
        ("band_neg8_more", -8.000001, 0.0),
        ("zone1_east", 10.0, -179.0),
        ("zone60_west", 10.0, 179.0),
        ("slade_corner_nw", 37.91308333333333, -83.65616666666667),
        ("slade_corner_se", 37.80494444444444, -83.53825),
        ("negative_zero", -0.0, -0.0),
    ]


def load_sheets(maps: Path, out_dir: Path):
    areas = maps / "areas"
    slugs = sorted(p.stem for p in areas.glob("*.json"))
    cache = {}
    geo_bin = maps / "target" / "release" / "landnav"
    if not geo_bin.exists():
        raise SystemExit(f"missing canonical Rust binary {geo_bin}")
    geo = subprocess.run([str(geo_bin), "geo"], cwd=maps, text=True, capture_output=True, check=True)
    audit = parse_geo_output(geo.stdout)
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=maps, text=True, capture_output=True, check=True
        ).stdout.strip()
    except Exception:
        commit = None
    sheets = []
    for slug in slugs:
        cfg = load_config(slug, areas, cache)
        dec = cfg["declination"]
        center = cfg["center"]
        labels = []
        for text in cfg["corner_labels"]:
            lat, lon = parse_dms_label(text)
            labels.append({"text": text, "lat": lat, "lon": lon})
        checks = audit.get(slug, {})
        sheets.append({
            "slug": slug,
            "extends": json.loads((areas / f"{slug}.json").read_text()).get("extends"),
            "prototype": bool(cfg.get("prototype", False)),
            "crs": cfg["crs"],
            "zone": cfg["zone"],
            "north": center["lat"] >= 0.0,
            "center": {
                "lat": center["lat"],
                "lon": center["lon"],
                "e": center["e"],
                "n": center["n"],
            },
            "mgrs_square_config": cfg["mgrs_square"],
            "mgrs_square_expected": checks.get("MGRS square", {}).get("computed"),
            "decl": dec["decl"],
            "conv": dec["conv"],
            "gm": dec["gm"],
            "year": dec["year"],
            "gm_text": dec["gm_text"],
            "convergence_audit": checks.get("grid convergence", {}).get("computed"),
            "corner_labels": labels,
        })
    manifest = {
        "source_repo": "landnav-maps",
        "source_commit": commit,
        "oracle_command": "target/release/landnav geo",
        "sheet_count": len(sheets),
        "sheets": sheets,
    }
    (out_dir / "sheets.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return sheets


def build_edge_cases(oracle: Path, out_dir: Path):
    pts = edge_latlon_points()
    ll_lines = [f"ll {repr(lat)} {repr(lon)}" for _, lat, lon in pts]
    ll_out = run_oracle(oracle, ll_lines)
    mgrs_latlon = []
    for (name, lat, lon), line in zip(pts, ll_out):
        parts = line.split("\t")
        if parts[0] != "ok":
            raise SystemExit(f"oracle refused {name}: {line}")
        zone = int(parts[1])
        north = parts[2] == "1"
        easting = float(parts[3])
        northing = float(parts[4])
        mgrs_latlon.append({
            "name": name, "lat": lat, "lon": lon,
            "utm": {"zone": zone, "north": north, "easting": easting, "northing": northing},
            "mgrs0": parts[5], "mgrs5": parts[6], "mgrs11": parts[7],
        })

    inv_cases = [
        ("slade", 17, True, 271500.0, 4193500.0),
        ("equator_central", 31, True, 500000.0, 0.0),
        ("zone1_central", 1, True, 500000.0, 0.0),
        ("zone60_central", 60, True, 500000.0, 8000000.0),
        ("machu_south", 18, False, 765500.0, 8543500.0),
        ("south_equator", 18, False, 500000.0, 10000000.0),
        ("rapa_nui", 12, False, 669500.0, 7000500.0),
        ("ups_north_center", 0, True, 2000000.0, 2000000.0),
        ("ups_north_quad", 0, True, 1500000.0, 2500000.0),
        ("ups_south_center", 0, False, 2000000.0, 2000000.0),
        ("ups_south_quad", 0, False, 2500000.0, 1500000.0),
        ("utm_west_inside", 17, True, 100000.0, 4193500.0),
        ("utm_east_inside", 17, True, 900000.0, 4193500.0),
        ("high_north_frame", 33, True, 441721.909, 9330624.291),
    ]
    inv_lines = [f"inv {z} {1 if n else 0} {repr(e)} {repr(no)}" for _, z, n, e, no in inv_cases]
    inv_out = run_oracle(oracle, inv_lines)
    utm_inverse = []
    for (name, zone, north, easting, northing), line in zip(inv_cases, inv_out):
        parts = line.split("\t")
        if parts[0] != "ok":
            raise SystemExit(f"oracle inv refused {name}: {line}")
        utm_inverse.append({
            "name": name, "zone": zone, "north": north,
            "easting": easting, "northing": northing,
            "lat": float(parts[1]), "lon": float(parts[2]),
            "mgrs0": parts[3],
        })

    conv_cases = [
        ("slade", 17, True, 271500.0, 4193500.0),
        ("slade_central", 17, True, 500000.0, 4193500.0),
        ("zone17_east", 17, True, 700000.0, 4193500.0),
        ("equator_zone31", 31, True, 500000.0, 0.0),
        ("machu_south", 18, False, 765500.0, 8543500.0),
        ("table_mountain_south", 34, False, 260500.0, 6241500.0),
        ("mount_everest", 45, True, 488500.0, 3095500.0),
        ("thingvellir", 27, True, 494000.0, 7123500.0),
        ("giants_causeway", 29, True, 658500.0, 6123500.0),
        ("kilauea", 5, True, 262500.0, 2148500.0),
    ]
    conv_lines = [f"conv {z} {1 if n else 0} {repr(e)} {repr(no)}" for _, z, n, e, no in conv_cases]
    conv_out = run_oracle(oracle, conv_lines)
    grid_convergence = []
    for (name, zone, north, easting, northing), line in zip(conv_cases, conv_out):
        parts = line.split("\t")
        if parts[0] != "ok":
            raise SystemExit(f"oracle conv refused/skipped {name}: {line}")
        grid_convergence.append({
            "name": name, "zone": zone, "north": north,
            "easting": easting, "northing": northing,
            "deg": float(parts[1]),
        })

    short_values = [
        (-1.5957, True), (-1.5957, False), (1.585238, True), (1.349891, True),
        (-0.500477, True), (0.911838, True), (1.446522, True), (1.239014, True),
        (-0.7529, True), (-0.0443, True), (0.0, True), (0.0, False),
        (59.999, True), (-59.999, True), (10.5000001, False),
    ]
    dms_short = [
        {"value": v, "precise": p, "expected": py_dms_short(v, p)}
        for v, p in short_values
    ]
    mils_values = [
        -5.0, -13.2, -28.301522, 4.645759, 10.007439, 0.0,
        -11.607891, -10.487552, 8.053671, -7.386238, 13.879884,
        1.0, 0.5, -0.5,
    ]
    mils = [
        {"value": v, "gm_mils": py_gm_mils(v), "conv_mils": py_conv_mils(v)}
        for v in mils_values
    ]
    edge = {
        "mgrs_latlon": mgrs_latlon,
        "utm_inverse": utm_inverse,
        "grid_convergence": grid_convergence,
        "dms_short": dms_short,
        "mils": mils,
    }
    (out_dir / "edge_cases.json").write_text(json.dumps(edge, indent=2) + "\n")
    return edge


def build_random_cases(oracle: Path, count: int = 128):
    rnd = random.Random(0x5EED2026)
    zone_edges = [-180, -174, -168, -84, -78, -6, 0, 3, 6, 9, 12, 21, 33, 42, 60, 120, 174, 180]
    lat_edges = [-90, -80, -72, -64, -56, -8, 0, 8, 56, 64, 72, 80, 84, 90]
    pts = []
    for i in range(count):
        mode = i % 10
        if mode < 6:
            lat = -90.0 + rnd.random() * 180.0
            lon = -180.0 + rnd.random() * 360.0
        elif mode < 8:
            lat = lat_edges[rnd.randrange(len(lat_edges))] + (rnd.random() - 0.5) * 2e-7
            if rnd.random() < 0.5:
                lat = max(-90.0, min(90.0, lat))
            lon = zone_edges[rnd.randrange(len(zone_edges))] + (rnd.random() - 0.5) * 2e-7
        elif mode == 8:
            lat = -90.0 + rnd.random() * 180.0
            lon = [-180.0, 180.0, -180.0 + 1e-9, 180.0 - 1e-9][rnd.randrange(4)]
        else:
            lat = 55.0 + rnd.random() * 30.0
            lon = -1.0 + rnd.random() * 44.0
        lat = max(-90.0, min(90.0, lat))
        pts.append(("random:" + str(i), lat, lon))
    lines = [f"ll {repr(lat)} {repr(lon)}" for _, lat, lon in pts]
    out = run_oracle(oracle, lines)
    cases = []
    for (name, lat, lon), line in zip(pts, out):
        parts = line.split("\t")
        if parts[0] != "ok":
            raise SystemExit(f"oracle refused {name}: {line}")
        cases.append({
            "name": name, "lat": lat, "lon": lon,
            "utm": {
                "zone": int(parts[1]), "north": parts[2] == "1",
                "easting": float(parts[3]), "northing": float(parts[4]),
            },
            "mgrs0": parts[5], "mgrs5": parts[6], "mgrs11": parts[7],
        })
    return cases


def build_mgrs_extra_cases(oracle: Path):
    parse_texts = [
        ("square_slade", "17SKB"),
        ("full_slade", "17SKB7150093499"),
        ("trim_case", " 17skb7150093499 "),
        ("kilauea", "05QKB6249948499"),
        ("one_digit_zone", "5QKB6249948499"),
        ("machu", "18LYL6549943500"),
        ("precision6", "31NAA660214000000"),
        ("precision5_equator", "31NAA6602100000"),
        ("precision11", "17SKB7150000001293499999998"),
        ("ups_square", "ZAH"),
        ("ups_full", "ZAH0000000000"),
        ("ups_south_square", "BAT"),
        ("ups_south_full", "BAT0000055457"),
        ("ups_south_other", "BBY9326196042"),
        ("norway", "32VJM6564066593"),
        ("svalbard", "33XVP4172130624"),
        ("south_80", "32CNS1938418247"),
        ("trim_tabs", "\t17SKB7150093499\t"),
        ("zone5_short", "05qkb"),
        ("zero_digits", "17SKB0000000000"),
        ("bad_empty", ""),
        ("bad_spaces", "   "),
        ("bad_grid_zone_only", "18T"),
        ("bad_zone_61", "61SKB"),
        ("bad_zone_00", "00SKB"),
        ("bad_band_I", "17IKB"),
        ("bad_col_I", "17SIB"),
        ("bad_odd_digits", "17SKB123"),
        ("bad_too_many_digits", "17SKB123456789012345678901234"),
        ("bad_internal_space", "17S KB7150093499"),
        ("bad_non_ascii", "17SKBé"),
        ("bad_trailing", "17SKB12x4"),
        ("bad_zone_col", "17AKB7150093499"),
        ("bad_band_row", "17SZB7150093499"),
        ("bad_word", "INVALID"),
        ("bad_odd_long", "17SKB71500934990"),
        ("bad_odd_short", "17SKB715009349"),
        ("bad_ups_square", "ZAZ"),
        ("bad_ups_word", "ZZZ"),
        ("bad_extra", "17SKB7150093499extra"),
    ]
    lines = [f"parse\t{text}" for _, text in parse_texts]
    out = run_oracle(oracle, lines)
    parse_cases = []
    for (name, text), line in zip(parse_texts, out):
        parts = line.split("\t")
        if parts[0] == "ok":
            parse_cases.append({
                "name": name, "text": text, "ok": True,
                "canonical": parts[1], "zone": int(parts[2]),
                "north": parts[3] == "1",
                "easting": float(parts[4]), "northing": float(parts[5]),
                "lat": float(parts[6]), "lon": float(parts[7]),
                "precision": int(parts[8]),
            })
        else:
            parse_cases.append({"name": name, "text": text, "ok": False})

    from_utm_cases = [
        ("slade_p0", 17, True, 271500.0, 4193500.0, 0),
        ("slade_p5", 17, True, 271500.0, 4193500.0, 5),
        ("slade_p11", 17, True, 271500.0, 4193500.0, 11),
        ("west_inside", 17, True, 100000.0, 4193500.0, 5),
        ("east_edge", 17, True, 900000.0, 4193500.0, 5),
        ("north_top_edge", 17, True, 500000.0, 9500000.0, 5),
        ("equator_north", 17, True, 500000.0, 0.0, 5),
        ("equator_south_frame", 17, False, 500000.0, 10000000.0, 5),
        ("south_sheet", 18, False, 765500.0, 8543500.0, 5),
        ("ups_north_pole", 0, True, 2000000.0, 2000000.0, 5),
        ("ups_north_low", 0, True, 1300000.0, 1300000.0, 5),
        ("ups_north_high", 0, True, 2700000.0, 2700000.0, 5),
        ("ups_south_low", 0, False, 800000.0, 800000.0, 5),
        ("ups_south_high", 0, False, 3200000.0, 3200000.0, 5),
        ("ups_square", 0, True, 1500000.0, 2500000.0, 0),
        ("bad_precision", 17, True, 271500.0, 4193500.0, 12),
        ("bad_zone", 61, True, 500000.0, 0.0, 0),
        ("bad_easting", 17, True, -1.0, 4193500.0, 0),
        ("bad_northing", 17, True, 500000.0, 20000000.0, 0),
        ("outside_west", 17, True, 50000.0, 4193500.0, 0),
        ("outside_top", 17, True, 500000.0, 9600000.0, 0),
        ("outside_ups", 0, True, 2800000.0, 2800000.0, 0),
    ]
    flines = [f"fromutmups {z} {1 if n else 0} {repr(e)} {repr(no)} {p}" for _, z, n, e, no, p in from_utm_cases]
    fout = run_oracle(oracle, flines)
    from_utm = []
    for (name, z, n, e, no, p), line in zip(from_utm_cases, fout):
        parts = line.split("\t")
        from_utm.append({
            "name": name, "zone": z, "north": n, "easting": e, "northing": no,
            "precision": p, "ok": parts[0] == "ok",
            "expected": parts[1] if parts[0] == "ok" else None,
        })
    return {"parse": parse_cases, "from_utm": from_utm}


def build_js_cases(sheets, edge, maps: Path, out_dir: Path):
    points = []
    for s in sheets:
        c = s["center"]
        points.append({"name": s["slug"] + ":center", "lat": c["lat"], "lon": c["lon"]})
        for i, corner in enumerate(s["corner_labels"]):
            points.append({
                "name": f"{s['slug']}:corner{i}",
                "lat": corner["lat"], "lon": corner["lon"],
            })
    for p in edge["mgrs_latlon"]:
        points.append({"name": "edge:" + p["name"], "lat": p["lat"], "lon": p["lon"]})
    for p in edge.get("random_latlon", []):
        points.append({"name": p["name"], "lat": p["lat"], "lon": p["lon"]})

    segments = []
    for s in sheets:
        c = s["center"]
        nw = s["corner_labels"][0]
        segments.append({
            "name": s["slug"] + ":center-nw",
            "a_lat": c["lat"], "a_lon": c["lon"],
            "b_lat": nw["lat"], "b_lon": nw["lon"],
        })
    edge_segments = [
        ("equator_1deg", 0.0, 0.0, 0.0, 1.0),
        ("equator_west", 0.0, 0.0, 0.0, -1.0),
        ("meridian_1deg", 0.0, 0.0, 1.0, 0.0),
        ("same_point", 37.86, -83.59, 37.86, -83.59),
        ("antimeridian_short", 0.0, 179.9, 0.0, -179.9),
        ("antipodal_equator", 0.0, 0.0, 0.0, 180.0),
        ("antipodal_diagonal", 45.0, 0.0, -45.0, 180.0),
        ("north_pole", 89.0, 0.0, 90.0, 0.0),
        ("south_pole", -89.0, 0.0, -90.0, 0.0),
        ("high_lat", 80.0, 10.0, 80.0, 20.0),
        ("slade_short", 37.860342945, -83.597444784, 37.861342945, -83.597444784),
    ]
    for name, alat, alon, blat, blon in edge_segments:
        segments.append({
            "name": "edge:" + name,
            "a_lat": alat, "a_lon": alon, "b_lat": blat, "b_lon": blon,
        })

    polygons = []
    for s in sheets:
        # NW, NE, SE, SW -> lon/lat pairs, matching map-core.js convention.
        corners = s["corner_labels"]
        pts = [[c["lon"], c["lat"]] for c in [corners[0], corners[1], corners[3], corners[2]]]
        polygons.append({"name": s["slug"] + ":frame", "points": pts})
    polygons.extend([
        {"name": "edge:unit_equator", "points": [[0, 0], [1, 0], [1, 1], [0, 1]]},
        {"name": "edge:unit_equator_cw", "points": [[0, 0], [0, 1], [1, 1], [1, 0]]},
        {"name": "edge:triangle", "points": [[0, 0], [1, 0], [0, 1]]},
        {"name": "edge:two_points", "points": [[0, 0], [1, 0]]},
        {"name": "edge:one_point", "points": [[0, 0]]},
        {"name": "edge:duplicate_points", "points": [[5, 5], [5, 5], [5, 5]]},
        {"name": "edge:antimeridian_square", "points": [[179.9, 0], [-179.9, 0], [-179.9, 1], [179.9, 1]]},
        {"name": "edge:high_lat_square", "points": [[10, 80], [20, 80], [20, 81], [10, 81]]},
    ])

    dms_values = [
        0.0, -0.0, 12.345, -12.345, 59.95, 59.949999, -59.95, 59.9999,
        0.99999, -0.0001, 89.99999, -89.99999, 179.99999, -179.99999,
        45.5, -45.5, 1.0083333333, -1.9999999, 37.860342945, -83.597444784,
        1.0 / 3.0, -2.0 / 3.0,
    ]
    dms_pair = []
    for i, v in enumerate(dms_values):
        dms_pair.append({"name": f"value{i}", "lon": v, "lat": v})
    dms_pair.extend([
        {"name": "slade", "lon": -83.597444784, "lat": 37.860342945},
        {"name": "fort_sill_corner", "lon": -98.5843333333, "lat": 34.7743055556},
        {"name": "cross_hemi", "lon": 179.99999, "lat": -89.99999},
    ])

    js_input = {
        "points": points,
        "segments": segments,
        "polygons": polygons,
        "dms_pair": dms_pair,
    }
    input_path = out_dir / "_js_input.json"
    input_path.write_text(json.dumps(js_input, indent=2) + "\n")
    try:
        subprocess.run(
            ["node", str(HERE / "extract_js_oracle.js"),
             str(maps / "web" / "js" / "map-core.js"),
             str(input_path), str(out_dir / "js_cases.json")],
            check=True,
        )
    finally:
        input_path.unlink(missing_ok=True)
    return js_input


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--landnav-maps", default=str(DEFAULT_MAPS))
    ap.add_argument("--oracle", default=str(DEFAULT_ORACLE))
    ap.add_argument("--out-dir", default=str(HERE / "fixtures"))
    args = ap.parse_args()
    maps = Path(args.landnav_maps).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    oracle = Path(args.oracle).resolve()
    sheets = load_sheets(maps, out_dir)
    edge = build_edge_cases(oracle, out_dir)
    extra = build_mgrs_extra_cases(oracle)
    edge.update(extra)
    edge["random_latlon"] = build_random_cases(oracle)
    (out_dir / "edge_cases.json").write_text(json.dumps(edge, indent=2) + "\n")
    build_js_cases(sheets, edge, maps, out_dir)
    print(f"wrote {out_dir}/sheets.json ({len(sheets)} sheets), edge_cases.json, js_cases.json")


if __name__ == "__main__":
    main()
