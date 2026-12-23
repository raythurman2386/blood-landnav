#!/usr/bin/env python3
"""Generate bench/native/main.blood (Blood 0.0.19) from the shared benchmark spec."""
from pathlib import Path
import json

PTS = [
    (37.860342945, -83.597444784),
    (-13.163413425, -72.550732725),
    (19.416750963, -155.261765003),
    (64.237628226, -21.123720684),
    (-33.939744173, 18.408708237),
    (27.984582462, 86.883054676),
    (43.178227211, -79.025184647),
    (-25.34275612, 131.061767081),
]
DMS_TEXTS = [
    "37°51′37.2″N",
    "83°35′50.8″W",
    "33°51′46.6″ S",
    "98°35′03.6″ W",
]
DEG_TEXTS = ["37.860342945", "-83.597444784", "33.8629444444", "-98.5843333333"]
LL_DMS_TEXTS = [
    "37°54′47.1″ N  83°39′22.2″ W",
    "33°51′46.6″S  151°12′33.4″E",
    "19°25′00.3″N  155°15′42.4″W",
    "-13°09′48.3″N  72°33′02.6″W",
]
MGRS_TEXTS = ["5Q KB", "05QKB", "17s kb", "18LYL"]
MGRS_FULL_TEXTS = ["17SKB7150093499", "05QKB6249948499", "18LYL6549943500", "32VJM6564066593"]
MGRS_NORM_TEXTS = [" 17skb7150093499 ", "05qkb", "17SKB", "ZAH0000000000"]

def arr(s):
    return ", ".join(s)

def q(x):
    return json.dumps(x, ensure_ascii=False)

# each op: (name, n, pre, body, checksum_expr)
# body is Python format string with {chk}; uses i (u64) and existing setup vars
OPS = []

def add(name, n, body, pre=""):
    OPS.append((name, n, pre, body))

add("utm_forward", 100000, """
                let p: landnav_geo.LatLon = PTS[i % 8u64]
                let u: landnav_geo.Utm = try { landnav_geo.utm_forward(p.lat, p.lon)? } catch { _ => return 90u8 }
                chk = chk + u.easting + u.northing
""")
add("utm_forward_js", 100000, """
                let p: landnav_geo.LatLon = PTS[i % 8u64]
                let u: landnav_geo.Utm = landnav_geo.utm_forward_js(p.lat, p.lon)
                chk = chk + u.easting + u.northing
""")
add("utm_inverse", 100000, """
                let u: landnav_geo.Utm = UTMS[i % 8u64]
                let ll: landnav_geo.LatLon = try { landnav_geo.utm_inverse(u)? } catch { _ => return 91u8 }
                chk = chk + ll.lat + ll.lon
""")
add("mgrs_square", 100000, """
                let p: landnav_geo.LatLon = PTS[i % 8u64]
                let s: str = try { landnav_geo.mgrs_square(p.lat, p.lon)? } catch { _ => return 92u8 }
                chk = chk + s.len().to_f64()
""")
add("mgrs_at_5", 100000, """
                let p: landnav_geo.LatLon = PTS[i % 8u64]
                let s: str = try { landnav_geo.mgrs_at(p.lat, p.lon, 5u8)? } catch { _ => return 93u8 }
                chk = chk + s.len().to_f64()
""")
add("mgrs_from_utm", 100000, """
                let u: landnav_geo.Utm = UTMS[i % 8u64]
                let s: str = try { landnav_geo.mgrs_from_utm(u, 5u8)? } catch { _ => return 95u8 }
                chk = chk + s.len().to_f64()
""")
add("parse_mgrs", 100000, """
                let s: str = MGRS_FULL_TEXTS[i % 4u64]
                let m: landnav_geo.Mgrs = landnav_geo.parse_mgrs(s) ?? landnav_geo.Mgrs { zone: 0u8, north: false, band: 0u8, col: 0i64, row: 0i64, e_digits: 0i64, n_digits: 0i64, precision: 0u8 }
                chk = chk + m.precision.to_f64()
""")
add("normalize_mgrs", 100000, """
                let s: str = MGRS_NORM_TEXTS[i % 4u64]
                let n: str = landnav_geo.normalize_mgrs(s) ?? ""
                chk = chk + n.len().to_f64()
""")
add("mgrs_to_utm", 100000, """
                let s: str = MGRS_FULL_TEXTS[i % 4u64]
                let u: landnav_geo.Utm = try { landnav_geo.mgrs_to_utm(s)? } catch { _ => return 96u8 }
                chk = chk + u.easting + u.northing
""")
add("mgrs_to_latlon", 100000, """
                let s: str = MGRS_FULL_TEXTS[i % 4u64]
                let ll: landnav_geo.LatLon = try { landnav_geo.mgrs_to_latlon(s)? } catch { _ => return 97u8 }
                chk = chk + ll.lat + ll.lon
""")
add("convergence_mils", 100000, """
                let v: i64 = landnav_geo.convergence_mils(-1.5 - (i % 100u64).to_f64() * 0.01)
                chk = chk + v.to_f64()
""")
add("normalize_mgrs_square", 100000, """
                let s: str = landnav_geo.normalize_mgrs_square(MGRS_TEXTS[i % 4u64])
                chk = chk + s.len().to_f64()
""")
add("grid_convergence", 50000, """
                let c: f64 = try { landnav_geo.grid_convergence_deg(17u8, true, 271500.0, 4193500.0 + (i % 100u64).to_f64())? } catch { _ => return 94u8 }
                chk = chk + c
""")
add("format_dms_pair", 100000, """
                let p: landnav_geo.LatLon = PTS[i % 8u64]
                let s: str = landnav_geo.format_dms_pair(p.lon, p.lat)
                chk = chk + s.len().to_f64()
""")
add("format_dms", 100000, """
                let p: landnav_geo.LatLon = PTS[i % 8u64]
                let s: str = landnav_geo.format_dms(p.lon, .Lon, 1u8)
                chk = chk + s.len().to_f64()
""")
add("format_dms_short", 100000, """
                let p: landnav_geo.LatLon = PTS[i % 8u64]
                let s: str = landnav_geo.format_dms_short(p.lon, true)
                chk = chk + s.len().to_f64()
""")
add("parse_dms", 100000, """
                let x: f64 = landnav_geo.parse_dms(DMS_TEXTS[i % 4u64]) ?? 0.0
                chk = chk + x
""")
add("parse_degrees", 100000, """
                let x: f64 = landnav_geo.parse_degrees(DEG_TEXTS[i % 4u64]) ?? 0.0
                chk = chk + x
""")
add("parse_latlon_dms", 100000, """
                let ll: landnav_geo.LatLon = landnav_geo.parse_latlon_dms(LL_DMS_TEXTS[i % 4u64]) ?? landnav_geo.LatLon { lat: 0.0, lon: 0.0 }
                chk = chk + ll.lat + ll.lon
""")
add("gm_angle", 100000, """
                let decl: f64 = -6.0 - (i % 100u64).to_f64() * 0.01
                let conv: f64 = -1.5 - (i % 50u64).to_f64() * 0.01
                chk = chk + landnav_geo.gm_angle_deg(decl, conv)
""")
add("gm_mils", 100000, """
                let v: i64 = landnav_geo.gm_mils(-5.0 - (i % 100u64).to_f64() * 0.01)
                chk = chk + v.to_f64()
""")
add("format_gm_text", 100000, """
                let gm: f64 = -4.0 - (i % 100u64).to_f64() * 0.01
                let s: str = landnav_geo.format_gm_text(gm, -6.6)
                chk = chk + s.len().to_f64()
""")
add("format_gm_angle", 100000, """
                let v: f64 = -4.0 - (i % 100u64).to_f64() * 0.01
                let s: str = landnav_geo.format_gm_angle(v)
                chk = chk + s.len().to_f64()
""")
add("haversine_m", 100000, """
                let a: landnav_geo.LatLon = PTS[i % 8u64]
                let b: landnav_geo.LatLon = PTS[(i + 1u64) % 8u64]
                chk = chk + landnav_geo.haversine_m(a.lat, a.lon, b.lat, b.lon)
""")
add("initial_bearing_deg", 100000, """
                let a: landnav_geo.LatLon = PTS[i % 8u64]
                let b: landnav_geo.LatLon = PTS[(i + 1u64) % 8u64]
                chk = chk + landnav_geo.initial_bearing_deg(a.lat, a.lon, b.lat, b.lon)
""")
add("polygon_area_m2", 100000, """
                let base: u64 = i % 8u64
                let poly: Vec<landnav_geo.LatLon> = Vec.with_capacity<landnav_geo.LatLon>(4u64)
                poly.push(PTS[base])
                poly.push(PTS[(base + 1u64) % 8u64])
                poly.push(PTS[(base + 2u64) % 8u64])
                poly.push(PTS[(base + 3u64) % 8u64])
                chk = chk + landnav_geo.polygon_area_m2(poly)
""")
add("path_length_m", 100000, """
                let base: u64 = i % 8u64
                let poly: Vec<landnav_geo.LatLon> = Vec.with_capacity<landnav_geo.LatLon>(4u64)
                poly.push(PTS[base])
                poly.push(PTS[(base + 1u64) % 8u64])
                poly.push(PTS[(base + 2u64) % 8u64])
                poly.push(PTS[(base + 3u64) % 8u64])
                chk = chk + landnav_geo.path_length_m(poly)
""")

pts_lit = ",\n    ".join(f"landnav_geo.LatLon {{ lat: {lat}, lon: {lon} }}" for lat, lon in PTS)
blocks = []
for name, n, pre, body in OPS:
    blocks.append(f"""    // ---- {name} ----
    {{
        let N: u64 = {n}u64
        let WARM: u64 = 5000u64
        let chk: f64 = 0.0
        let i: u64 = 0u64
        while i < WARM {{
{body}            i += 1u64
        }}
        chk = std.f64.black_box(chk)
        let trials: Vec<u64> = Vec.with_capacity<u64>(5u64)
        for t in 0..5u64 {{
            let start_ns: u64 = std.perf.now_ns()
            chk = 0.0
            i = 0u64
            while i < N {{
{body}                i += 1u64
            }}
            let elapsed_ns: u64 = std.perf.now_ns() - start_ns
            chk = std.f64.black_box(chk)
            trials.push(elapsed_ns)
        }}
        if !report("{name}", N, trials.view_of(), chk) {{ return 99u8 }}
    }}
""")

src = f"""// Generated by gen_native.py: native Blood benchmark for landnav-geo.
namespace bench_native

const PTS: [landnav_geo.LatLon; 8] = [
    {pts_lit}
]
const DMS_TEXTS: [str; 4] = [{arr(q(x) for x in DMS_TEXTS)}]
const DEG_TEXTS: [str; 4] = [{arr(q(x) for x in DEG_TEXTS)}]
const LL_DMS_TEXTS: [str; 4] = [{arr(q(x) for x in LL_DMS_TEXTS)}]
const MGRS_TEXTS: [str; 4] = [{arr(q(x) for x in MGRS_TEXTS)}]
const MGRS_FULL_TEXTS: [str; 4] = [{arr(q(x) for x in MGRS_FULL_TEXTS)}]
const MGRS_NORM_TEXTS: [str; 4] = [{arr(q(x) for x in MGRS_NORM_TEXTS)}]

priv fn report(name: str, n: u64, trials: [u64], checksum: f64) -> bool needs {{ std.sys.Stdio }} {{
    let line: str = "BENCH\\t$name\\t$n"
    for t in 0..trials.len() {{
        line.push("\\t")
        std.text.push_u64(mut line, trials[t])
    }}
    let tail: str = "\\t$checksum\\n"
    line.push(tail)
    try {{
        std.sys.Stdio.write_out(line)?
    }} catch {{
        _ => return false,
    }}
    true
}}

pub fn main() -> u8 {{
    provide {{ std.sys.Host }} {{
        let args: Vec<str> = std.os.args()
        let want_startup: bool = false
        for a in args {{
            if a == "startup" {{ want_startup = true }}
        }}
        if want_startup {{
            try {{ std.sys.Stdio.write_out("startup-ok\\n")? }} catch {{ _ => return 98u8 }}
            return 0u8
        }}
        let utms: Vec<landnav_geo.Utm> = Vec.with_capacity<landnav_geo.Utm>(8u64)
        let j: u64 = 0u64
        while j < 8u64 {{
            let p: landnav_geo.LatLon = PTS[j]
            let u: landnav_geo.Utm = try {{ landnav_geo.utm_forward(p.lat, p.lon)? }} catch {{ _ => return 97u8 }}
            utms.push(u)
            j += 1u64
        }}
        let UTMS: [landnav_geo.Utm] = utms.view_of()
{chr(10).join(blocks)}
        0u8
    }}
}}
"""
(Path(__file__).resolve().parent / "native" / "main.blood").write_text(src)
print("wrote", len(src), "bytes")
