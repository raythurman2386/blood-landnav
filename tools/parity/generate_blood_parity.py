#!/usr/bin/env python3
"""Generate parity_tests.blood from the JSON fixtures in tools/parity/fixtures."""
from __future__ import annotations
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
OUT = HERE.parent.parent / "packages" / "landnav-geo" / "parity_tests.blood"


def s(text: str) -> str:
    escaped = (text.replace("\\", "\\\\").replace('"', '\\"')
               .replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r"))
    return '"' + escaped + '"'


def f(x: float) -> str:
    if x == 0:
        return "0.0"
    return repr(float(x))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixtures", default=str(FIX))
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()
    fix = Path(args.fixtures)
    out = Path(args.out)
    sheets = json.loads((fix / "sheets.json").read_text())["sheets"]
    edge = json.loads((fix / "edge_cases.json").read_text())
    js = json.loads((fix / "js_cases.json").read_text())["results"]

    L = []
    add = L.append
    add("// SPDX-FileCopyrightText: Copyright (c) 2026 Raymond Thurman")
    add("// SPDX-License-Identifier: MIT")
    add("//! Generated parity tests pinned from landnav-maps (Rust audit + JS map-core.js) and")
    add("//! the Rust mgrs-convert oracle. Do not edit by hand: regenerate with")
    add("//!   python3 tools/parity/generate_blood_parity.py")
    add("namespace landnav_geo")
    add("")
    add("priv fn near_parity(a: f64, b: f64, tol: f64) -> bool {")
    add("    std.f64.abs(a - b) <= tol")
    add("}")
    add("")
    add("priv fn assert_sheet_case(lat: f64, lon: f64, zone: u8, north: bool, e: f64, n: f64,")
    add("    mgrs: str, conv_audit: f64, decl: f64, conv_cfg: f64, gm: f64, gm_text: str) fails { GeoError } {")
    add("    let u: Utm = utm_forward(lat, lon)?")
    add("    assert u.zone == zone")
    add("    assert u.north == north")
    add("    assert near_parity(u.easting, e, 1.0)")
    add("    assert near_parity(u.northing, n, 1.0)")
    add("    let sq: str = mgrs_square(lat, lon)?")
    add("    assert normalize_mgrs_square(sq) == normalize_mgrs_square(mgrs)")
    add("    let conv: f64 = grid_convergence(u)?")
    add("    assert near_parity(conv, conv_audit, 1.0e-4)")
    add("    assert format_gm_text(gm, decl) == gm_text")
    add("    let gm_calc: f64 = gm_angle_deg(decl, conv_cfg)")
    add("    assert near_parity(gm_calc, gm, 0.06)")
    add("    assert gm_direction(gm) == (if gm < 0.0 { \"W\" } else { \"E\" })")
    add("    assert gm_mils(gm) % 10i64 == 0i64")
    add("}")
    add("")
    add("priv fn assert_corner(label: str, lat: f64, lon: f64) {")
    add("    let ll: Option<LatLon> = parse_latlon_dms(label)")
    add("    if ll is .Some(p) {")
    add("        assert near_parity(p.lat, lat, 1.0e-12)")
    add("        assert near_parity(p.lon, lon, 1.0e-12)")
    add("    } else {")
    add("        assert false")
    add("    }")
    add("}")
    add("")

    # ---- sheet centers ----
    add('test "all landnav-maps configs: UTM, MGRS, convergence and G-M text" {')
    for sh in sheets:
        c = sh["center"]
        add(f"    // {sh['slug']} ({sh['crs']})")
        add(
            "    assert_sheet_case("
            f"{f(c['lat'])}, {f(c['lon'])}, {sh['zone']}u8, {'true' if sh['north'] else 'false'}, "
            f"{f(c['e'])}, {f(c['n'])}, {s(sh['mgrs_square_expected'])}, "
            f"{f(sh['convergence_audit'])}, {f(sh['decl'])}, {f(sh['conv'])}, {f(sh['gm'])}, "
            f"{s(sh['gm_text'])})?"
        )
    add("}")
    add("")

    # ---- corners ----
    add('test "all landnav-maps corner DMS labels parse to their oracle values" {')
    for sh in sheets:
        for i, corner in enumerate(sh["corner_labels"]):
            add(
                f"    assert_corner({s(corner['text'])}, {f(corner['lat'])}, {f(corner['lon'])})"
                f" // {sh['slug']} corner {i}"
            )
    add("}")
    add("")

    # ---- edge mgrs / utm ----
    add("priv fn assert_mgrs_case(lat: f64, lon: f64, zone: u8, north: bool, e: f64, n: f64,")
    add("    m0: str, m5: str, m11: str) fails { GeoError } {")
    add("    let u: Utm = utm_forward(lat, lon)?")
    add("    assert u.zone == zone")
    add("    assert u.north == north")
    add("    assert near_parity(u.easting, e, 1.0e-5)")
    add("    assert near_parity(u.northing, n, 1.0e-5)")
    add("    assert mgrs_square(lat, lon)? == m0")
    add("    assert mgrs_at(lat, lon, 5u8)? == m5")
    add("    assert mgrs_at(lat, lon, 11u8)? == m11")
    add("}")
    add("")
    add('test "mgrs-convert oracle edge cases: UTM/UPS and MGRS at p0, p5, p11" {')
    for c in edge["mgrs_latlon"]:
        u = c["utm"]
        add(f"    // {c['name']}")
        add(
            "    assert_mgrs_case("
            f"{f(c['lat'])}, {f(c['lon'])}, {u['zone']}u8, {'true' if u['north'] else 'false'}, "
            f"{f(u['easting'])}, {f(u['northing'])}, {s(c['mgrs0'])}, {s(c['mgrs5'])}, {s(c['mgrs11'])})?"
        )
    add("}")
    add("")

    add('test "mgrs-convert oracle random points: UTM/UPS and MGRS p0, p5, p11" {')
    for c in edge.get("random_latlon", []):
        u = c["utm"]
        add(f"    // {c['name']}")
        add(
            "    assert_mgrs_case("
            f"{f(c['lat'])}, {f(c['lon'])}, {u['zone']}u8, {'true' if u['north'] else 'false'}, "
            f"{f(u['easting'])}, {f(u['northing'])}, {s(c['mgrs0'])}, {s(c['mgrs5'])}, {s(c['mgrs11'])})?"
        )
    add("}")
    add("")

    # ---- edge inverse ----
    add("priv fn assert_inv_case(zone: u8, north: bool, e: f64, n: f64, lat: f64, lon: f64) fails { GeoError } {")
    add("    let ll: LatLon = utm_inverse(Utm { zone, north, easting: e, northing: n })?")
    add("    assert near_parity(ll.lat, lat, 1.0e-8)")
    add("    assert near_parity(ll.lon, lon, 1.0e-8)")
    add("}")
    add("")
    add('test "mgrs-convert oracle edge cases: UTM/UPS inverse" {')
    for c in edge["utm_inverse"]:
        add(f"    // {c['name']}")
        add(
            "    assert_inv_case("
            f"{c['zone']}u8, {'true' if c['north'] else 'false'}, {f(c['easting'])}, {f(c['northing'])}, "
            f"{f(c['lat'])}, {f(c['lon'])})?"
        )
    add("}")
    add("")

    # ---- edge convergence ----
    add("priv fn assert_conv_case(zone: u8, north: bool, e: f64, n: f64, deg: f64) fails { GeoError } {")
    add("    let got: f64 = grid_convergence_deg(zone, north, e, n)?")
    add("    assert near_parity(got, deg, 1.0e-8)")
    add("}")
    add("")
    add('test "mgrs-convert oracle edge cases: grid convergence" {')
    for c in edge["grid_convergence"]:
        add(f"    // {c['name']}")
        add(
            "    assert_conv_case("
            f"{c['zone']}u8, {'true' if c['north'] else 'false'}, {f(c['easting'])}, {f(c['northing'])}, {f(c['deg'])})?"
        )
    add("}")
    add("")

    add("priv fn assert_from_utm_case(zone: u8, north: bool, e: f64, n: f64, p: u8, ok: bool, want: str) {")
    add("    let got: str = mgrs_from_utm(Utm { zone, north, easting: e, northing: n }, p) ?? \"ERR\"")
    add("    if ok { assert got == want } else { assert got == \"ERR\" }")
    add("}")
    add("")
    add('test "mgrs-convert oracle edge cases: mgrs_from_utm" {')
    for c in edge.get("from_utm", []):
        add(f"    // {c['name']}")
        add(
            "    assert_from_utm_case("
            f"{c['zone']}u8, {'true' if c['north'] else 'false'}, {f(c['easting'])}, {f(c['northing'])}, "
            f"{c['precision']}u8, {'true' if c['ok'] else 'false'}, {s(c['expected'] or '')})"
        )
    add("}")
    add("")
    add("priv fn assert_parse_mgrs_case(text: str, ok: bool, canonical: str, zone: u8, north: bool,")
    add("    e: f64, n: f64, lat: f64, lon: f64, precision: u8) {")
    add("    let parsed: Option<Mgrs> = parse_mgrs(text)")
    add("    if ok {")
    add("        if parsed is .Some(m) {")
    add("            assert m.to_text() == canonical")
    add("            assert m.zone == zone && m.north == north && m.precision == precision")
    add("            let u: Utm = m.to_utm()")
    add("            assert near_parity(u.easting, e, 1.0e-5)")
    add("            assert near_parity(u.northing, n, 1.0e-5)")
    add("            let ll: LatLon = m.to_latlon()")
    add("            assert near_parity(ll.lat, lat, 1.0e-8)")
    add("            assert near_parity(ll.lon, lon, 1.0e-8)")
    add("            if normalize_mgrs(text) is .Some(canon) { assert canon == canonical } else { assert false }")
    add("        } else {")
    add("            assert false")
    add("        }")
    add("    } else {")
    add("        assert parsed is .None")
    add("        assert normalize_mgrs(text) is .None")
    add("    }")
    add("}")
    add("")
    add('test "mgrs-convert oracle edge cases: parse_mgrs" {')
    for c in edge.get("parse", []):
        add(f"    // {c['name']}")
        if c["ok"]:
            add(
                "    assert_parse_mgrs_case("
                f"{s(c['text'])}, true, {s(c['canonical'])}, {c['zone']}u8, {'true' if c['north'] else 'false'}, "
                f"{f(c['easting'])}, {f(c['northing'])}, {f(c['lat'])}, {f(c['lon'])}, {c['precision']}u8)"
            )
        else:
            add(
                "    assert_parse_mgrs_case("
                f"{s(c['text'])}, false, \"\", 0u8, false, 0.0, 0.0, 0.0, 0.0, 0u8)"
            )
    add("}")
    add("")
    add('test "declination helpers: compact DMS and mils parity" {')
    for c in edge["dms_short"]:
        add(
            f"    assert format_dms_short({f(c['value'])}, {'true' if c['precise'] else 'false'}) == {s(c['expected'])}"
        )
    for c in edge["mils"]:
        add(f"    assert gm_mils({f(c['value'])}) == {c['gm_mils']}i64")
        add(f"    assert convergence_mils({f(c['value'])}) == {c['conv_mils']}i64")
    add("}")
    add("")

    # ---- JS parity ----
    add("priv fn assert_js_point(lat: f64, lon: f64, zone: u8, north: bool, e: f64, n: f64, dms: str) {")
    add("    let u: Utm = utm_forward_js(lat, lon)")
    add("    assert u.zone == zone")
    add("    assert u.north == north")
    add("    assert near_parity(u.easting, e, 1.0e-4)")
    add("    assert near_parity(u.northing, n, 1.0e-4)")
    add("    assert format_dms_pair(lon, lat) == dms")
    add("}")
    add("")
    add('test "map-core.js parity: latLonToUtm and formatDMS on all fixture points" {')
    for p in js["points"]:
        u = p["utm"]
        add(f"    // {p['name']}")
        add(
            "    assert_js_point("
            f"{f(p['lat'])}, {f(p['lon'])}, {u['zone']}u8, {'true' if u['hemisphere'] == 'N' else 'false'}, "
            f"{f(u['easting'])}, {f(u['northing'])}, {s(p['dms'])})"
        )
    add("}")
    add("")
    add('test "map-core.js parity: formatDMS rollover cases" {')
    for d in js["dms_pair"]:
        add(f"    // {d['name']}")
        add(f"    assert format_dms_pair({f(d['lon'])}, {f(d['lat'])}) == {s(d['expected'])}")
    add("}")
    add("")

    add("priv fn assert_segment(a_lat: f64, a_lon: f64, b_lat: f64, b_lon: f64,")
    add("    want_dist: f64, want_bearing: f64, check_bearing: bool) {")
    add("    let d: f64 = haversine_m(a_lat, a_lon, b_lat, b_lon)")
    add("    assert near_parity(d, want_dist, 1.0e-4 + 1.0e-12 * std.f64.abs(want_dist))")
    add("    if check_bearing {")
    add("        let b: f64 = initial_bearing_deg(a_lat, a_lon, b_lat, b_lon)")
    add("        assert near_parity(b, want_bearing, 1.0e-7)")
    add("    }")
    add("}")
    add("")
    add('test "map-core.js parity: haversine distance and initial bearing" {')
    for seg in js["segments"]:
        if seg["distance"] is None:
            continue
        check_bearing = seg["bearing"] is not None and "antipodal" not in seg["name"]
        want_bearing = seg["bearing"] if seg["bearing"] is not None else 0.0
        add(f"    // {seg['name']}")
        add(
            "    assert_segment("
            f"{f(seg['a_lat'])}, {f(seg['a_lon'])}, {f(seg['b_lat'])}, {f(seg['b_lon'])}, "
            f"{f(seg['distance'])}, {f(want_bearing)}, {'true' if check_bearing else 'false'})"
        )
    add("}")
    add("")

    add('test "map-core.js parity: spherical polygon area" {')
    for poly in js["polygons"]:
        if poly["area"] is None:
            continue
        add(f"    // {poly['name']}")
        add("    let pts: Vec<LatLon> = [")
        for lon, lat in poly["points"]:
            add(f"        LatLon {{ lat: {f(lat)}, lon: {f(lon)} }},")
        add("    ]")
        add(
            f"    let area: f64 = polygon_area_m2(pts)"
        )
        add(
            f"    assert near_parity(area, {f(poly['area'])}, 1.0e-3 + 1.0e-12 * std.f64.abs({f(poly['area'])}))"
        )
    add("}")
    add("")

    out.write_text("\n".join(L) + "\n")
    print(f"wrote {out} ({len(L)} lines)")


if __name__ == "__main__":
    main()
