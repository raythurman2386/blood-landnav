//! Rust oracle for `landnav-geo` parity fixtures.
//!
//! Uses the same `mgrs-convert 0.1.0` crate and the same grid-convergence recipe as
//! `landnav-maps/src/geo.rs`. Reads tab/space-separated commands on stdin and writes
//! tab-separated results:
//!   ll <lat> <lon>                  -> ok zone north easting northing mgrs0 mgrs5 mgrs11
//!   inv <zone> <north0|1> <e> <n>   -> ok lat lon mgrs0 mgrs5
//!   conv <zone> <north0|1> <e> <n>  -> ok convergence_deg (or skip when zone changes)
use mgrs_convert::{LatLon, Mgrs, Precision, UtmUps};
use std::str::FromStr;
use std::f64::consts::PI;
use std::io::{self, Read};

fn mgrs_string(lat: f64, lon: f64, p: u8) -> Result<String, String> {
    let ll = LatLon::new(lat, lon).map_err(|e| e.to_string())?;
    let prec = Precision::new(p).map_err(|e| e.to_string())?;
    Ok(ll.to_mgrs(prec).to_string())
}

fn main() {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).unwrap();
    for line in input.lines() {
        if let Some(rest) = line.strip_prefix("parse\t") {
            match Mgrs::from_str(rest) {
                Ok(m) => {
                    let u = m.to_utmups();
                    let ll = m.to_latlon();
                    println!("ok\t{}\t{}\t{}\t{:.12}\t{:.12}\t{:.12}\t{:.12}\t{}", m, u.zone(), if u.is_north() { 1 } else { 0 }, u.easting(), u.northing(), ll.lat(), ll.lon(), m.precision().get());
                }
                Err(e) => println!("err\t{}", e),
            }
            continue;
        }
        let p: Vec<&str> = line.split_whitespace().collect();
        if p.is_empty() { continue; }
        match p[0] {
            "ll" => {
                let lat: f64 = p[1].parse().unwrap();
                let lon: f64 = p[2].parse().unwrap();
                match LatLon::new(lat, lon) {
                    Ok(ll) => {
                        let u = ll.to_utmups();
                        let sq0 = mgrs_string(lat, lon, 0).unwrap();
                        let sq5 = mgrs_string(lat, lon, 5).unwrap();
                        let sq11 = mgrs_string(lat, lon, 11).unwrap();
                        println!("ok\t{}\t{}\t{:.12}\t{:.12}\t{}\t{}\t{}", u.zone(), if u.is_north() { 1 } else { 0 }, u.easting(), u.northing(), sq0, sq5, sq11);
                    }
                    Err(e) => println!("err\t{}", e),
                }
            }
            "inv" => {
                let zone: u8 = p[1].parse().unwrap();
                let north: bool = p[2] == "1";
                let e: f64 = p[3].parse().unwrap();
                let n: f64 = p[4].parse().unwrap();
                let r = if zone == 0 { UtmUps::ups(north, e, n) } else { UtmUps::utm(zone, north, e, n) };
                match r {
                    Ok(u) => match u.to_latlon().to_mgrs_str(0) {
                        Ok(sq0) => {
                            let ll = u.to_latlon();
                            let sq5 = u.to_mgrs(Precision::new(5).unwrap()).map(|m| m.to_string()).unwrap_or_default();
                            println!("ok\t{:.12}\t{:.12}\t{}\t{}", ll.lat(), ll.lon(), sq0, sq5);
                        }
                        Err(e) => println!("err\t{}", e),
                    },
                    Err(e) => println!("err\t{}", e),
                }
            }
            "conv" => {
                let zone: u8 = p[1].parse().unwrap();
                let north: bool = p[2] == "1";
                let e: f64 = p[3].parse().unwrap();
                let n: f64 = p[4].parse().unwrap();
                match UtmUps::utm(zone, north, e, n) {
                    Ok(u) => {
                        let ll = u.to_latlon();
                        let lat2 = ll.lat() + 0.05;
                        let lat_f = LatLon::new(ll.lat(), ll.lon());
                        let lat2_f = LatLon::new(lat2, ll.lon());
                        match (lat_f, lat2_f) {
                            (Ok(a), Ok(b)) => {
                                let ua = a.to_utmups();
                                let ub = b.to_utmups();
                                let za = if ua.zone() == 0 { ua.zone() } else { ua.zone() };
                                if za != zone || ub.zone() != zone || ua.is_north() != north || ub.is_north() != north {
                                    println!("skip\tframe-or-zone-changed");
                                } else {
                                    let conv = -(ub.easting() - e).atan2(ub.northing() - n) * 180.0 / PI;
                                    println!("ok\t{:.12}", conv);
                                }
                            }
                            _ => println!("skip\tlat-step-out-of-range"),
                        }
                    }
                    Err(e) => println!("err\t{}", e),
                }
            }
            "fromutmups" => {
                let zone: u8 = p[1].parse().unwrap();
                let north: bool = p[2] == "1";
                let e: f64 = p[3].parse().unwrap();
                let n: f64 = p[4].parse().unwrap();
                let prec: u8 = p[5].parse().unwrap();
                let r = if zone == 0 { UtmUps::ups(north, e, n) } else { UtmUps::utm(zone, north, e, n) };
                match r {
                    Ok(u) => match (Precision::new(prec), u.to_mgrs(Precision::new(prec).unwrap_or(Precision::ONE_METER))) {
                        (Ok(_), Ok(m)) => println!("ok\t{}", m),
                        (Err(e), _) => println!("err\t{}", e),
                        (_, Err(e)) => println!("err\t{}", e),
                    },
                    Err(e) => println!("err\t{}", e),
                }
            }
            other => println!("err\tunknown command {}", other),
        }
    }
}

trait MgrsAtPrecision {
    fn to_mgrs_str(self, p: u8) -> Result<String, String>;
}
impl MgrsAtPrecision for LatLon {
    fn to_mgrs_str(self, p: u8) -> Result<String, String> {
        let prec = Precision::new(p).map_err(|e| e.to_string())?;
        Ok(self.to_mgrs(prec).to_string())
    }
}
