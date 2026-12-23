//! Native Rust benchmark for comparison with Blood `landnav-geo`.
//!
//! UTM/UPS, inverse, MGRS square/precision-5 and grid convergence use `mgrs-convert 0.1.0`
//! directly. `utm_forward_js`, DMS parse/format, G-M/mils, haversine/bearing/area are
//! hand-written parity mirrors (not part of `mgrs-convert`), included only so the matrix
//! has a native Rust column for every operation.

use mgrs_convert::{LatLon, Mgrs, Precision, UtmUps};
use std::str::FromStr;
use std::f64::consts::PI;
use std::time::Instant;

const PTS: [(f64, f64); 8] = [
    (37.860342945, -83.597444784),
    (-13.163413425, -72.550732725),
    (19.416750963, -155.261765003),
    (64.237628226, -21.123720684),
    (-33.939744173, 18.408708237),
    (27.984582462, 86.883054676),
    (43.178227211, -79.025184647),
    (-25.34275612, 131.061767081),
];
const DMS_TEXTS: [&str; 4] = ["37°51′37.2″N", "83°35′50.8″W", "33°51′46.6″ S", "98°35′03.6″ W"];
const DEG_TEXTS: [&str; 4] = ["37.860342945", "-83.597444784", "33.8629444444", "-98.5843333333"];
const LL_DMS_TEXTS: [&str; 4] = [
    "37°54′47.1″ N  83°39′22.2″ W",
    "33°51′46.6″S  151°12′33.4″E",
    "19°25′00.3″N  155°15′42.4″W",
    "-13°09′48.3″N  72°33′02.6″W",
];
const MGRS_TEXTS: [&str; 4] = ["5Q KB", "05QKB", "17s kb", "18LYL"];
const MGRS_FULL_TEXTS: [&str; 4] = ["17SKB7150093499", "05QKB6249948499", "18LYL6549943500", "32VJM6564066593"];
const MGRS_NORM_TEXTS: [&str; 4] = [" 17skb7150093499 ", "05qkb", "17SKB", "ZAH0000000000"];
const R_EARTH: f64 = 6371008.8;

fn run<F: FnMut(u64) -> f64>(name: &str, n: u64, mut f: F) {
    for i in 0..5000u64 {
        std::hint::black_box(f(i));
    }
    let mut trials = Vec::with_capacity(5);
    let mut last = 0.0;
    for _ in 0..5 {
        let t0 = Instant::now();
        let mut chk = 0.0;
        for i in 0..n {
            chk += f(i);
        }
        let dt = t0.elapsed().as_nanos() as u64;
        last = std::hint::black_box(chk);
        trials.push(dt);
    }
    print!("RUST\t{}\t{}", name, n);
    for t in trials {
        print!("\t{}", t);
    }
    println!("\t{}", last);
}

// ---- hand-written mirrors (not mgrs-convert) ----
fn utm_forward_js(lat: f64, lon: f64) -> (f64, f64) {
    let norm_lon = ((((lon + 180.0) % 360.0) + 360.0) % 360.0) - 180.0;
    let clamped_lat = lat.clamp(-89.999999, 89.999999);
    let a = 6378137.0_f64;
    let f = 1.0 / 298.257223563_f64;
    let k0 = 0.9996_f64;
    let e2 = f * (2.0 - f);
    let ep2 = e2 / (1.0 - e2);
    let zone = (((norm_lon + 180.0) / 6.0).floor() + 1.0).clamp(1.0, 60.0);
    let lon0 = ((zone - 1.0) * 6.0 - 180.0 + 3.0) * PI / 180.0;
    let phi = clamped_lat * PI / 180.0;
    let lam = norm_lon * PI / 180.0;
    let sin_phi = phi.sin();
    let cos_phi = phi.cos();
    let tan_phi = phi.tan();
    let n = a / (1.0 - e2 * sin_phi * sin_phi).sqrt();
    let t = tan_phi * tan_phi;
    let c = ep2 * cos_phi * cos_phi;
    let aa = cos_phi * (lam - lon0);
    let m = a * ((1.0 - e2 / 4.0 - 3.0 * e2 * e2 / 64.0 - 5.0 * e2 * e2 * e2 / 256.0) * phi
        - (3.0 * e2 / 8.0 + 3.0 * e2 * e2 / 32.0 + 45.0 * e2 * e2 * e2 / 1024.0) * (2.0 * phi).sin()
        + (15.0 * e2 * e2 / 256.0 + 45.0 * e2 * e2 * e2 / 1024.0) * (4.0 * phi).sin()
        - (35.0 * e2 * e2 * e2 / 3072.0) * (6.0 * phi).sin());
    let easting = k0 * n * (aa + (1.0 - t + c) * aa.powi(3) / 6.0
        + (5.0 - 18.0 * t + t * t + 72.0 * c - 58.0 * ep2) * aa.powi(5) / 120.0) + 500000.0;
    let mut northing = k0 * (m + n * tan_phi * (aa * aa / 2.0
        + (5.0 - t + 9.0 * c + 4.0 * c * c) * aa.powi(4) / 24.0
        + (61.0 - 58.0 * t + t * t + 600.0 * c - 330.0 * ep2) * aa.powi(6) / 720.0));
    if clamped_lat < 0.0 { northing += 10000000.0; }
    (easting, northing)
}

fn haversine_m(a_lat: f64, a_lon: f64, b_lat: f64, b_lon: f64) -> f64 {
    let lat1 = a_lat * PI / 180.0;
    let lat2 = b_lat * PI / 180.0;
    let d_lat = (b_lat - a_lat) * PI / 180.0;
    let d_lon = (b_lon - a_lon) * PI / 180.0;
    let s_lat = (d_lat / 2.0).sin();
    let s_lon = (d_lon / 2.0).sin();
    let h = s_lat * s_lat + lat1.cos() * lat2.cos() * s_lon * s_lon;
    let clamped = if h > 1.0 { 1.0 } else { h };
    2.0 * R_EARTH * clamped.sqrt().asin()
}

fn initial_bearing_deg(a_lat: f64, a_lon: f64, b_lat: f64, b_lon: f64) -> f64 {
    let lat1 = a_lat * PI / 180.0;
    let lat2 = b_lat * PI / 180.0;
    let d_lon = (b_lon - a_lon) * PI / 180.0;
    let y = d_lon.sin() * lat2.cos();
    let x = lat1.cos() * lat2.sin() - lat1.sin() * lat2.cos() * d_lon.cos();
    (y.atan2(x) * 180.0 / PI + 360.0) % 360.0
}

fn polygon_area_m2(points: &[(f64, f64)]) -> f64 {
    if points.len() < 3 { return 0.0; }
    let mut sum = 0.0;
    for i in 0..points.len() {
        let p1 = points[i];
        let p2 = points[(i + 1) % points.len()];
        let lon1 = p1.1 * PI / 180.0;
        let lon2 = p2.1 * PI / 180.0;
        let lat1 = p1.0 * PI / 180.0;
        let lat2 = p2.0 * PI / 180.0;
        sum += (lon2 - lon1) * (2.0 + lat1.sin() + lat2.sin());
    }
    sum.abs() * R_EARTH * R_EARTH / 2.0
}

fn path_length_m(points: &[(f64, f64)]) -> f64 {
    if points.len() < 2 { return 0.0; }
    let mut total = 0.0;
    for i in 1..points.len() {
        let a = points[i - 1];
        let b = points[i];
        total += haversine_m(a.0, a.1, b.0, b.1);
    }
    total
}

fn gm_angle_deg(decl_deg: f64, conv_deg: f64) -> f64 { decl_deg - conv_deg }

fn convergence_mils(conv_deg: f64) -> i64 {
    if !conv_deg.is_finite() { return 0; }
    let v = conv_deg.abs() * 17.7777778;
    if v > 1.0e15 { return 0; }
    v.round_ties_even() as i64
}

fn gm_mils(gm_deg: f64) -> i64 {
    if !gm_deg.is_finite() { return 0; }
    let v = gm_deg.abs() * 17.7777778 / 10.0;
    if v > 1.0e15 { return 0; }
    (v.round_ties_even() as i64) * 10
}

fn format_gm_angle(deg: f64) -> String {
    if deg.is_nan() { return "NaN".into(); }
    if deg.is_infinite() { return if deg < 0.0 { "-inf".into() } else { "inf".into() }; }
    format!("{:.1}° {}", deg.abs(), if deg < 0.0 { "W" } else { "E" })
}

fn format_gm_text(gm_deg: f64, decl_deg: f64) -> String {
    format!(
        "G-M ANGLE {:.1}° {}  •  MAGNETIC NORTH {:.1}° {} OF TRUE",
        gm_deg.abs(), if gm_deg < 0.0 { "W" } else { "E" },
        decl_deg.abs(), if decl_deg < 0.0 { "W" } else { "E" })
}

fn format_dms(value: f64, is_lat: bool, dec: u8) -> String {
    if value.is_nan() { return "NaN".into(); }
    if value.is_infinite() { return if value < 0.0 { "-inf".into() } else { "inf".into() }; }
    let d = dec.min(12) as usize;
    let (pos, neg) = if is_lat { ('N', 'S') } else { ('E', 'W') };
    let hemi = if value >= 0.0 { pos } else { neg };
    let abs = value.abs();
    let deg_f = abs.floor();
    let min_f = (abs - deg_f) * 60.0;
    let mut min = min_f.floor();
    let sec = (min_f - min) * 60.0;
    let mut sec_str = format!("{:.*}", d, sec);
    let rolled = sec_str == "60" || sec_str.starts_with("60.");
    let mut deg = deg_f as u64;
    if rolled { min += 1.0; sec_str = format!("{:.*}", d, 0.0); }
    if min >= 60.0 { min = 0.0; deg += 1; }
    let width = 2 + if d > 0 { 1 + d } else { 0 };
    let pad = width.saturating_sub(sec_str.len());
    format!("{}°{:02}′{}{}″{}", deg, min as u64, "0".repeat(pad), sec_str, hemi)
}

fn format_dms_pair(lon: f64, lat: f64) -> String {
    format!("{}  {}", format_dms(lat, true, 1), format_dms(lon, false, 1))
}

fn format_dms_short(value: f64, precise: bool) -> String {
    if value.is_nan() { return "NaN".into(); }
    if value.is_infinite() { return if value < 0.0 { "-inf".into() } else { "inf".into() }; }
    let abs = value.abs();
    let deg0 = abs as i64;
    let minutes = (abs - deg0 as f64) * 60.0;
    let mf = if precise { minutes.round_ties_even() } else { minutes.trunc() };
    let mut deg = deg0;
    let mut min = mf as i64;
    if min == 60 { deg += 1; min = 0; }
    format!("{}°{:02}′{}", deg, min, if value < 0.0 { 'W' } else { 'E' })
}

fn skip_ws(s: &[u8], mut i: usize) -> usize {
    while i < s.len() && (s[i] == 32 || (9..=13).contains(&s[i])) { i += 1; }
    i
}
fn upper_ascii(b: u8) -> u8 { if b.is_ascii_lowercase() { b - 32 } else { b } }
fn parse_uint(s: &[u8], mut i: usize) -> Option<(u64, usize)> {
    let start = i;
    let mut v = 0u64;
    while i < s.len() && s[i].is_ascii_digit() {
        if v <= 1_000_000_000_000_000 { v = v * 10 + (s[i] - 48) as u64; }
        i += 1;
    }
    if i == start { None } else { Some((v, i)) }
}
fn parse_decimal(s: &[u8], mut i: usize) -> Option<(f64, usize)> {
    let start = i;
    let mut v = 0.0f64;
    while i < s.len() && s[i].is_ascii_digit() {
        v = v * 10.0 + (s[i] - 48) as f64;
        i += 1;
    }
    if i < s.len() && s[i] == b'.' {
        i += 1;
        let mut scale = 0.1f64;
        while i < s.len() && s[i].is_ascii_digit() {
            v += (s[i] - 48) as f64 * scale;
            scale *= 0.1;
            i += 1;
        }
    }
    if i == start || s[start..i].iter().all(|&b| b == b'.') { None } else { Some((v, i)) }
}
fn deg_marker(s: &[u8], i: usize) -> Option<usize> {
    if i + 2 <= s.len() && s[i] == 0xc2 && s[i + 1] == 0xb0 { return Some(i + 2); }
    if i < s.len() && (s[i] == b'd' || s[i] == b'D') { return Some(i + 1); }
    None
}
fn min_marker(s: &[u8], i: usize) -> Option<usize> {
    if i + 3 <= s.len() && s[i] == 0xe2 && s[i + 1] == 0x80 && s[i + 2] == 0xb2 { return Some(i + 3); }
    if i < s.len() && s[i] == b'\'' { return Some(i + 1); }
    None
}
fn sec_marker(s: &[u8], i: usize) -> Option<usize> {
    if i + 3 <= s.len() && s[i] == 0xe2 && s[i + 1] == 0x80 && s[i + 2] == 0xb3 { return Some(i + 3); }
    if i < s.len() && s[i] == b'"' { return Some(i + 1); }
    None
}
fn parse_dms_token(s: &[u8], at: usize) -> Option<(f64, u8, usize)> {
    let mut p = skip_ws(s, at);
    let (d, p1) = parse_uint(s, p)?;
    p = skip_ws(s, p1);
    p = deg_marker(s, p)?;
    p = skip_ws(s, p);
    let (m, p2) = parse_uint(s, p)?;
    p = skip_ws(s, p2);
    p = min_marker(s, p)?;
    p = skip_ws(s, p);
    let (sec, p3) = parse_decimal(s, p)?;
    p = skip_ws(s, p3);
    p = sec_marker(s, p)?;
    p = skip_ws(s, p);
    if p >= s.len() { return None; }
    let hemi = upper_ascii(s[p]);
    if !(hemi == b'N' || hemi == b'S' || hemi == b'E' || hemi == b'W') { return None; }
    Some((d as f64 + m as f64 / 60.0 + sec / 3600.0, hemi, p + 1))
}
fn parse_dms(text: &str) -> Option<f64> {
    let s = text.trim().as_bytes();
    if s.is_empty() { return None; }
    let mut p = 0usize;
    let mut neg = false;
    if s[p] == b'+' || s[p] == b'-' { if s[p] == b'-' { neg = true; } p = skip_ws(s, p + 1); }
    let (v, hemi, p2) = parse_dms_token(s, p)?;
    if skip_ws(s, p2) != s.len() { return None; }
    if hemi == b'S' || hemi == b'W' { neg = !neg; }
    Some(if neg { -v } else { v })
}
fn parse_degrees(text: &str) -> Option<f64> {
    let s = text.trim().as_bytes();
    if s.is_empty() { return None; }
    let mut p = 0usize;
    let mut neg = false;
    if s[p] == b'+' || s[p] == b'-' { if s[p] == b'-' { neg = true; } p += 1; }
    let (v, p1) = parse_decimal(s, p)?;
    let mut p2 = skip_ws(s, p1);
    if p2 < s.len() {
        let h = upper_ascii(s[p2]);
        if h == b'N' || h == b'S' || h == b'E' || h == b'W' {
            if h == b'S' || h == b'W' { neg = !neg; }
            p2 = skip_ws(s, p2 + 1);
        }
    }
    if p2 != s.len() { return None; }
    Some(if neg { -v } else { v })
}
fn parse_latlon_dms(text: &str) -> Option<(f64, f64)> {
    let s = text.as_bytes();
    let mut lat: Option<f64> = None;
    let mut lon: Option<f64> = None;
    let mut i = 0usize;
    while i < s.len() {
        if s[i].is_ascii_digit() {
            if let Some((v, h, p)) = parse_dms_token(s, i) {
                match h {
                    b'N' => lat = Some(v),
                    b'S' => lat = Some(-v),
                    b'E' => lon = Some(v),
                    b'W' => lon = Some(-v),
                    _ => {}
                }
                i = if p > i { p } else { i + 1 };
            } else { i += 1; }
        } else { i += 1; }
    }
    match (lat, lon) { (Some(a), Some(b)) => Some((a, b)), _ => None }
}

fn normalize_mgrs_square(text: &str) -> String {
    let compact: String = text.trim().chars().filter(|c| !c.is_whitespace()).collect();
    let digits_len = compact.bytes().take_while(|b| b.is_ascii_digit()).count();
    let mut rest = String::new();
    for ch in compact[digits_len..].chars() {
        if ch.is_ascii() { rest.push(ch.to_ascii_uppercase()); } else { rest.push(ch); }
    }
    let digits = &compact[..digits_len];
    let stripped = digits.trim_start_matches('0');
    let zone = if stripped.is_empty() { "0" } else { stripped };
    format!("{}{}", zone, rest)
}

fn main() {
    if std::env::args().any(|a| a == "startup") {
        println!("startup-ok");
        return;
    }
    let utms: Vec<UtmUps> = (0..8).map(|j| {
        let (lat, lon) = PTS[j];
        LatLon::new(lat, lon).unwrap().to_utmups()
    }).collect();
    let p0 = Precision::new(0).unwrap();
    let p5 = Precision::new(5).unwrap();

    // ---- mgrs-convert 0.1.0 backed operations ----
    run("utm_forward", 100_000, |i| {
        let (lat, lon) = PTS[(i % 8) as usize];
        let u = LatLon::new(lat, lon).unwrap().to_utmups();
        u.easting() + u.northing()
    });
    run("utm_inverse", 100_000, |i| {
        let u = utms[(i % 8) as usize];
        let ll = u.to_latlon();
        ll.lat() + ll.lon()
    });
    run("mgrs_square", 100_000, |i| {
        let (lat, lon) = PTS[(i % 8) as usize];
        let s = LatLon::new(lat, lon).unwrap().to_mgrs(p0).to_string();
        s.len() as f64
    });
    run("mgrs_at_5", 100_000, |i| {
        let (lat, lon) = PTS[(i % 8) as usize];
        let s = LatLon::new(lat, lon).unwrap().to_mgrs(p5).to_string();
        s.len() as f64
    });
    run("mgrs_from_utm", 100_000, |i| {
        let u = utms[(i % 8) as usize];
        u.to_mgrs(p5).unwrap().to_string().len() as f64
    });
    run("parse_mgrs", 100_000, |i| {
        Mgrs::from_str(MGRS_FULL_TEXTS[(i % 4) as usize]).unwrap().precision().get() as f64
    });
    run("normalize_mgrs", 100_000, |i| {
        Mgrs::from_str(MGRS_NORM_TEXTS[(i % 4) as usize]).map(|m| m.to_string().len()).unwrap_or(0) as f64
    });
    run("mgrs_to_utm", 100_000, |i| {
        let m = Mgrs::from_str(MGRS_FULL_TEXTS[(i % 4) as usize]).unwrap();
        let u = m.to_utmups();
        u.easting() + u.northing()
    });
    run("mgrs_to_latlon", 100_000, |i| {
        let m = Mgrs::from_str(MGRS_FULL_TEXTS[(i % 4) as usize]).unwrap();
        let ll = m.to_latlon();
        ll.lat() + ll.lon()
    });
    run("grid_convergence", 50_000, |i| {
        let e = 271_500.0;
        let n = 4_193_500.0 + (i % 100) as f64;
        let u = UtmUps::utm(17, true, e, n).unwrap();
        let ll = u.to_latlon();
        let ub = LatLon::new(ll.lat() + 0.05, ll.lon()).unwrap().to_utmups();
        -(ub.easting() - e).atan2(ub.northing() - n) * 180.0 / PI
    });

    // ---- hand-written native Rust parity mirrors ----
    run("utm_forward_js", 100_000, |i| {
        let (lat, lon) = PTS[(i % 8) as usize];
        let (e, n) = utm_forward_js(lat, lon);
        e + n
    });
    run("normalize_mgrs_square", 100_000, |i| {
        normalize_mgrs_square(MGRS_TEXTS[(i % 4) as usize]).len() as f64
    });
    run("format_dms_pair", 100_000, |i| {
        let (lat, lon) = PTS[(i % 8) as usize];
        format_dms_pair(lon, lat).len() as f64
    });
    run("format_dms", 100_000, |i| {
        let (_, lon) = PTS[(i % 8) as usize];
        format_dms(lon, false, 1).len() as f64
    });
    run("format_dms_short", 100_000, |i| {
        let (_, lon) = PTS[(i % 8) as usize];
        format_dms_short(lon, true).len() as f64
    });
    run("parse_dms", 100_000, |i| parse_dms(DMS_TEXTS[(i % 4) as usize]).unwrap_or(0.0));
    run("parse_degrees", 100_000, |i| parse_degrees(DEG_TEXTS[(i % 4) as usize]).unwrap_or(0.0));
    run("parse_latlon_dms", 100_000, |i| {
        let (lat, lon) = parse_latlon_dms(LL_DMS_TEXTS[(i % 4) as usize]).unwrap_or((0.0, 0.0));
        lat + lon
    });
    run("gm_angle", 100_000, |i| {
        gm_angle_deg(-6.0 - (i % 100) as f64 * 0.01, -1.5 - (i % 50) as f64 * 0.01)
    });
    run("gm_mils", 100_000, |i| gm_mils(-5.0 - (i % 100) as f64 * 0.01) as f64);
    run("convergence_mils", 100_000, |i| convergence_mils(-1.5 - (i % 100) as f64 * 0.01) as f64);
    run("format_gm_text", 100_000, |i| {
        format_gm_text(-4.0 - (i % 100) as f64 * 0.01, -6.6).len() as f64
    });
    run("format_gm_angle", 100_000, |i| {
        format_gm_angle(-4.0 - (i % 100) as f64 * 0.01).len() as f64
    });
    run("haversine_m", 100_000, |i| {
        let a = PTS[(i % 8) as usize];
        let b = PTS[((i + 1) % 8) as usize];
        haversine_m(a.0, a.1, b.0, b.1)
    });
    run("initial_bearing_deg", 100_000, |i| {
        let a = PTS[(i % 8) as usize];
        let b = PTS[((i + 1) % 8) as usize];
        initial_bearing_deg(a.0, a.1, b.0, b.1)
    });
    run("polygon_area_m2", 100_000, |i| {
        let base = (i % 8) as usize;
        let mut poly: Vec<(f64, f64)> = Vec::with_capacity(4);
        poly.push(PTS[base]);
        poly.push(PTS[(base + 1) % 8]);
        poly.push(PTS[(base + 2) % 8]);
        poly.push(PTS[(base + 3) % 8]);
        polygon_area_m2(&poly)
    });
    run("path_length_m", 100_000, |i| {
        let base = (i % 8) as usize;
        let mut poly: Vec<(f64, f64)> = Vec::with_capacity(4);
        poly.push(PTS[base]);
        poly.push(PTS[(base + 1) % 8]);
        poly.push(PTS[(base + 2) % 8]);
        poly.push(PTS[(base + 3) % 8]);
        path_length_m(&poly)
    });
}
