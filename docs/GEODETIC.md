# landnav-geo

Pure-Blood (`caps: []`, no FFI, no runtime dependencies) geodetic and land-navigation math for
`landnav-maps`, compiled both natively and to freestanding `wasm32-unknown-unknown` for the
offline **Field Check** engine. Part of the [LandNav Field Kit documentation](README.md).

Capabilities include:

- WGS 84 latitude/longitude <-> UTM (Karney n^6 series) and UPS (polar stereographic)
- UTM zone rules (Norway/Svalbard exceptions, UPS at high latitudes) and a legacy
  `map-core.js`-compatible forward projection
- 100 km MGRS squares and full MGRS references at precision 0..11, MGRS parsing and
  canonical form, UTM/UPS -> MGRS conversion and MGRS cell centers, mirroring
  `mgrs-convert 0.1.0` / NGA TM 8358.1 AA
- DMS parse/format with 60-second / 60-minute rollover, corner-label parsing and the
  `map-core.js` `formatDMS` pair format
- Grid convergence matching `landnav-maps/src/geo.rs`, G-M angle, mils rounding, collar text
  and the exact FM 3-25.26 declination-diagram SVG generator
- WMM2020/WMM2025 declination at height 0 (calendar/ordinal dates and calendar-year spans)
  matching `world_magnetic_model 1.2025.0`
- Haversine distance, initial bearing, spherical polygon area (Chamberlain-Duquette) and
  polyline length matching `landnav-maps/web/js/map-core.js`
- PROJ-compatible exact Transverse Mercator helpers (`proj_tmerc.blood`) used by
  `landnav-analysis` for UTM ↔ WGS 84 reprojection
- Pure horizontal/vertical datum-grid engine (`datum_grid.blood`, `vertical_datum.blood`,
  `crs_policy.blood`): NTv2 `.gsb` little/big-endian parsing + bilinear subgrid interpolation
  and inverse, GTX geoid grid parsing + bilinear vertical shifts (`h = H + N`), and an
  explicit CRS/datum policy layer requiring supplied grids (`MissingGrid`/`Unsupported`/
  `OutOfBounds`, no silent null transforms). See [`CRS_DATUM.md`](CRS_DATUM.md) for the API,
  sign/unit conventions, citations and scope; wired into `landnav-raster` grid warps,
  GeoTIFF vertical/compound metadata, `vertical-convert` and `prep.dem` config.

The core package (`packages/landnav-geo`) has no I/O and no FFI. A separate adapter package,
`adapters/landnav-geo-wasm` (`landnav-geo.wasm`), owns the `@export` C ABI because Blood 0.0.30
requires `ffi: Ffi { symbols: [...] }` to name exported C symbols; keeping that declaration out
of the core keeps the core strictly `caps: []`.

## Fit in the Blood ecosystem

- Lives in `packages/landnav-geo` with `package.blood` + `.blood` modules, behavior tests,
  `verify.property` shrinking tests and pinned parity tests; the workspace root
  `package.lock` pins the test-only `verify` dependency.
- Blood has no `impl Type { ... }`; methods are `pub fn Utm.hemisphere(u: Utm) -> str`,
  and owned types are returned where Rust would borrow.
- The library package is a workspace member at `packages/landnav-geo`; another checkout can
  depend on it with a path dependency to `packages/landnav-geo`.
- `landnav-maps` stays untouched until review; the additive viewer plan is in
  [`INTEGRATION_PLAN.md`](INTEGRATION_PLAN.md).

## Public API

```blood
namespace landnav_geo

pub enum GeoError { BadLatitude, BadLongitude, BadZone, BadPrecision,
                    BadEasting, BadNorthing, OutsideMgrsExtent, BadMgrs, BadDate, NonFinite }
pub struct LatLon { pub lat: f64, pub lon: f64 }
pub struct Utm { pub zone: u8, pub north: bool, pub easting: f64, pub northing: f64 }
pub struct Mgrs { pub zone: u8, pub north: bool, pub band: u8, pub col: i64, pub row: i64,
                  pub e_digits: i64, pub n_digits: i64, pub precision: u8 }
pub enum Axis { Lat, Lon }

pub const WGS84_A: f64                  // 6378137.0 m
pub const WGS84_F: f64                  // 1 / 298.257223563
pub const EARTH_RADIUS_M: f64           // 6371008.8 m (map-core.js mean radius)
pub const MILS_PER_DEGREE: f64          // 17.7777778 (6400/360, printed-sheet constant)
pub const MGRS_PRECISION_MAX: u8        // 11
pub const DEG_TO_RAD: f64
pub const RAD_TO_DEG: f64

pub fn valid_lat(lat: f64) -> bool
pub fn valid_lon(lon: f64) -> bool
pub fn Utm.hemisphere(u: Utm) -> str                 // "N" / "S"
pub fn Utm.zone_label(u: Utm) -> str                 // "17N"; UPS "Y"/"Z"/"A"/"B"

// UTM / UPS (utm.blood)
pub fn normalize_lon(lon: f64) -> f64
pub fn standard_zone(lat: f64, lon: f64) -> u8       // 0 = UPS
pub fn central_meridian(zone: u8) -> f64
pub fn utm_forward(lat: f64, lon: f64) -> Utm fails { GeoError }
pub fn utm_inverse(u: Utm) -> LatLon fails { GeoError }
pub fn utm_forward_zone(lat: f64, lon: f64, zone: u8, north: bool) -> (f64, f64) fails { GeoError }
pub fn utm_inverse_fixed_zone(zone: u8, north: bool, easting: f64, northing: f64) -> LatLon fails { GeoError }
pub fn utm_forward_js(lat: f64, lon: f64) -> Utm    // legacy map-core.js parity

// MGRS (mgrs.blood + mgrs_parse.blood)
pub fn mgrs_at(lat: f64, lon: f64, precision: u8) -> str fails { GeoError }
pub fn mgrs_square(lat: f64, lon: f64) -> str fails { GeoError }
pub fn normalize_mgrs_square(text: str) -> str
pub fn mgrs_from_utm(u: Utm, precision: u8) -> str fails { GeoError }
pub fn parse_mgrs(text: str) -> Option<Mgrs>
pub fn normalize_mgrs(text: str) -> Option<str>
pub fn Mgrs.to_text(m: Mgrs) -> str
pub fn Mgrs.to_utm(m: Mgrs) -> Utm
pub fn Mgrs.to_latlon(m: Mgrs) -> LatLon
pub fn mgrs_to_utm(text: str) -> Utm fails { GeoError }
pub fn mgrs_to_latlon(text: str) -> LatLon fails { GeoError }

// DMS (dms.blood)
pub fn parse_dms(text: str) -> Option<f64>
pub fn parse_degrees(text: str) -> Option<f64>
pub fn parse_latlon_dms(text: str) -> Option<LatLon>
pub fn format_dms(value: f64, axis: Axis, seconds_decimals: u8) -> str
pub fn format_dms_lat(lat: f64) -> str
pub fn format_dms_lon(lon: f64) -> str
pub fn format_dms_pair(lon: f64, lat: f64) -> str
pub fn format_dms_short(value: f64, precise: bool) -> str

// Declination helpers (declination.blood)
pub fn grid_convergence_deg(zone: u8, north: bool, easting: f64, northing: f64)
    -> f64 fails { GeoError }
pub fn grid_convergence(u: Utm) -> f64 fails { GeoError }
pub fn gm_angle_deg(decl_deg: f64, conv_deg: f64) -> f64
pub fn gm_direction(deg: f64) -> str
pub fn gm_mils(gm_deg: f64) -> i64
pub fn convergence_mils(conv_deg: f64) -> i64
pub fn format_gm_angle(deg: f64) -> str
pub fn format_gm_text(gm_deg: f64, decl_deg: f64) -> str
pub fn format_gm_mils(gm_deg: f64) -> str
pub fn format_convergence_mils(conv_deg: f64) -> str
pub fn format_convergence_dms(conv_deg: f64) -> str
pub fn declination_svg(decl: f64, conv: f64, gm: f64, year: str) -> str
pub fn wmm_declination_deg(lat: f64, lon: f64, year: i32, month: u32, day: u32) -> f64 fails { GeoError }
pub fn wmm_declination_ordinal_deg(lat: f64, lon: f64, year: i32, ordinal: u16) -> f64 fails { GeoError }
pub fn wmm_declination_uncertainty_ordinal_deg(lat: f64, lon: f64, year: i32, ordinal: u16)
    -> f64 fails { GeoError }
pub fn declination_year_span(lat: f64, lon: f64, year: i32) -> (f64, f64) fails { GeoError }
pub fn declination_year_span_uncertainty(lat: f64, lon: f64, year: i32)
    -> (f64, f64, f64) fails { GeoError }

// Measure helpers (measure.blood)
pub fn haversine_m(a_lat: f64, a_lon: f64, b_lat: f64, b_lon: f64) -> f64
pub fn initial_bearing_deg(a_lat: f64, a_lon: f64, b_lat: f64, b_lon: f64) -> f64
pub fn polygon_area_m2(points: Vec<LatLon>) -> f64
pub fn path_length_m(points: Vec<LatLon>) -> f64

// Numeric helpers (constants.blood)
pub fn round_tenth_abs(x: f64) -> f64

// PROJ-compatible exact Transverse Mercator (proj_tmerc.blood; used by landnav-analysis)
pub struct ProjTmerc { ... }
pub struct UtmProj { ... }
pub fn proj_tmerc_wgs84() -> ProjTmerc
pub fn proj_tmerc_fwd(t: ProjTmerc, lam: f64, phi: f64) -> (f64, f64)
pub fn proj_tmerc_inv(t: ProjTmerc, x: f64, y: f64) -> (f64, f64)
pub fn proj_utm_forward(t: ProjTmerc, lat: f64, lon: f64, zone: u8, north: bool) -> (f64, f64)
pub fn proj_utm_inverse(t: ProjTmerc, zone: u8, north: bool, easting: f64, northing: f64) -> (f64, f64)
```

### Example

```blood
let lat = 37.860342945
let lon = -83.597444784
let u = landnav_geo.utm_forward(lat, lon)?
assert u.zone == 17u8 && u.north
assert landnav_geo.mgrs_square(lat, lon)? == "17SKB"
assert landnav_geo.mgrs_at(lat, lon, 5u8)? == "17SKB7150093499"
assert landnav_geo.format_dms_pair(lon, lat) == "37°51′37.2″N  83°35′50.8″W"
let conv = landnav_geo.grid_convergence(u)?
let gm = landnav_geo.gm_angle_deg(-6.6, -1.6)
assert landnav_geo.format_gm_text(-5.0, -6.6)
    == "G-M ANGLE 5.0° W  •  MAGNETIC NORTH 6.6° W OF TRUE"
assert landnav_geo.gm_mils(gm) == 90i64
assert landnav_geo.convergence_mils(conv) == 28i64
```

## Conventions and parity notes

- **UTM/UPS (`utm_forward` / `utm_inverse`)** match `mgrs-convert 0.1.0` / GeographicLib:
  Krueger series to n^6 with the printed coefficients from Karney (2011), latitude [-80, 84)
  is UTM and outside is UPS (`zone == 0` plus a polar band letter in `zone_label`), Norway
  [56, 64) x [3, 12) -> zone 32, Svalbard widened zones 31/33/35/37, longitude normalized to
  [-180, 180) (`180` -> `-180`), `-0.0` is northern. `utm_inverse` validates the same wide
  transfer ranges as `mgrs-convert`.
- **Legacy JS projection (`utm_forward_js`)** is a line-for-line replication of
  `web/js/map-core.js latLonToUtm`: Snyder series, latitude clamped to +/-89.999999, base
  zone rule without Norway/Svalbard/UPS. It differs from the canonical result only in those
  exceptional zones or outside UTM latitude; all 40 LandNav sheet centers agree to <= 1.2e-10 m.
- **MGRS (`mgrs_at`)** matches `mgrs-convert` `Mgrs::Display`: UTM zone is two digits
  zero-padded (`05QKB`), UPS has no zone digits, band + two 100 km letters, then `precision`
  easting digits and `precision` northing digits. `mgrs_square` is precision 0. Boundary
  nudging replaces the excluded upper edges by 2^-28 m and 100 km/northing truncation is
  floor-towards-negative-infinity, matching the Rust crate bit-for-bit on edge cases at
  precision 0, 5 and 11. `normalize_mgrs_square` mirrors the audit's comparison form
  (`"5Q KB"` -> `"5QKB"`).
- **MGRS parse and cell centers** (`mgrs_from_utm`, `parse_mgrs`, `normalize_mgrs`,
  `Mgrs.to_text/to_utm/to_latlon`, `mgrs_to_utm`, `mgrs_to_latlon`) match `mgrs-convert`
  `UtmUps::to_mgrs`, `Mgrs::from_str`, `Display`, `to_utmups` and `to_latlon`: outer ASCII
  whitespace is trimmed, letters case-folded, zone 1..60 optional (none = UPS), square letters
  checked against zone/band row windows and exceptions, digit blocks even and <=22 digits,
  and `mgrs_from_utm` rejects coordinates outside strict MGRS coverage (`OutsideMgrsExtent`).
- **Grid convergence** uses the exact `src/geo.rs` recipe: inverse-project the UTM point,
  step 0.05 degrees north along the meridian, forward-project in the same zone/frame, and
  return `-atan2(e1 - e, n1 - n)` in degrees (east-positive).
- **G-M and mils** use `gm = decl - conv`, direction `W` when negative else `E`, and the
  printed-sheet `1 deg = 17.7777778 mils`; G-M mils round ties-to-even to the nearest 10 mils
  (`gm_mils`), convergence mils to the nearest 1 mil (`convergence_mils`). `format_gm_text`
  reproduces the exact collar string with `°`, two spaces around `•`, and the config values,
  using ties-to-even one-decimal rounding to match Rust `{:.1}` / Python formatting.
- **DMS**:
  - `format_dms_pair(lon, lat)` matches `map-core.js formatDMS(lon, lat)` exactly on 241
    cases, including its rollover rule (`seconds >= 59.95` for 1 decimal) and no space before
    the hemisphere (`37°51′37.2″N  83°35′50.8″W`).
  - `format_dms` generalizes rollover to any 0..12 second decimals (round half away from zero)
    so a rounded 60 seconds rolls into minutes and 60 minutes rolls into degrees.
  - `format_dms_short` matches `declination.rs dms(value, precise)` / `make_declination.py`:
    E/W, degrees/minutes only, ties-to-even minute rounding when `precise`.
  - `parse_dms` accepts Unicode `°′″` or ASCII `' "` / `d`, optional spaces and hemisphere,
    optional leading sign; `parse_latlon_dms` finds both labels in a corner string (N/S lat,
    E/W lon, last wins). Non-finite formatting returns `"NaN"`, `"inf"` or `"-inf"`; arbitrary
    UTF-8 parsing never traps.
- **Declination helpers and diagram**: `wmm_declination_deg` / `wmm_declination_ordinal_deg` /
  `declination_year_span` port WMM2020/WMM2025 (height 0, degrees east, valid 2020–2029) from
  `world_magnetic_model 1.2025.0`, matching the crate to <0.001° outside the singular dip pole
  and matching all 40 sheet configs' audit spans. `wmm_declination_uncertainty_ordinal_deg`
  and `declination_year_span_uncertainty` reproduce the crate's location/date-dependent 1σ
  uncertainty (horizontal intensity model used by `geo audit`). `declination_svg(decl, conv,
  gm, year)` is a pure-Blood port of `src/declination.rs` and matches all 35 existing
  `scripts/declination_*.svg` files byte-for-byte (`node tools/parity/declination_svg.js`).
  `landnav-kit geo audit` reproduces all six official checks and the human report byte-exact
  for 40/40 configs (`tools/parity/geo_declination.py`); batch `landnav-kit declination` writes the
  35 unique SVGs and rasterizes PNGs via host ImageMagick `magick`, matching fresh official
  PNGs pixel-identically (AE=0; 20 of 35 committed PNGs are stale relative to current ImageMagick
  and reported separately).
- **Measure helpers** take `(lat, lon)` degrees like the Blood types, while `map-core.js` takes
  `[lon, lat]` arrays. Formulas, operation order and `EARTH_RADIUS_M = 6371008.8` match
  `map-core.js`. Known conventions retained: the polygon area is the naive
  Chamberlain-Duquette sum (an antimeridian-crossing polygon is not unwrapped), initial
  bearing is undefined for coincident/antipodal points (`atan2(0,0)` behavior), and
  `path_length_m` is an open polyline (N points -> N-1 haversine segments). Haversine is
  ill-conditioned near antipodes, so cross-language checks use a 1e-8 relative tolerance
  there.

## WASM build and JS bridge

```sh
export PATH=/tmp/opencode/blood-toolchain:/tmp/opencode/clang-root/bin:$PATH
export LD_LIBRARY_PATH=/tmp/opencode/clang-root/usr/lib64
export BLOOD_CC=/tmp/opencode/clang-root/bin/clang
export HOME=/tmp/opencode/blood-home

blood build adapters/landnav-geo-wasm --target wasm32-unknown-unknown --emit cdylib -o adapters/landnav-geo-wasm/landnav_geo.wasm
```

- Result: freestanding module, **208,488 bytes**, **zero imports**, 28 `lg_*` exported functions
  (including `lg_declination_svg`) plus `memory`, `__wasm_call_ctors`, `blood_alloc`,
  `blood_free`, `__blood_last_trap_ptr`. The JS glue is 12,095 bytes.
- ABI: `f64` values pass/return directly as JS numbers; strings are written into a
  caller-owned `mut [u8]` buffer `(ptr, len)` and return the byte count (`<0` = invalid input
  or buffer too small); `mut [f64]` output buffers return a status code; `[f64]` slice inputs
  pass `(ptr, element_count)`. `i32`/`u32` parameters and returns are JS numbers.
- JS glue: [`../adapters/landnav-geo-wasm/landnav_geo.js`](../adapters/landnav-geo-wasm/landnav_geo.js) (classic script, also CommonJS for
  Node). It checks that the module has no imports, calls `__wasm_call_ctors()`, allocates
  scratch with `blood_alloc` (rebuilding views after calls because memory may grow), and
  exposes:
  ```js
  const LandnavGeoWasm = require('./adapters/landnav-geo-wasm/landnav_geo.js'); // from repo root
  const geo = await LandnavGeoWasm.create(wasmBytesOrUrlOrResponse);
  geo.utmForward(lat, lon);      // {zone, north, hemisphere, easting, northing} | null
  geo.utmInverse(zone, north, easting, northing); // {lat, lon} | null
  geo.utmForwardJs(lat, lon);    // legacy map-core.js projection
  geo.mgrsSquare(lat, lon);      // "17SKB" | null
  geo.mgrsAt(lat, lon, 5);       // "17SKB7150093499" | null
  geo.mgrsFromUtm(zone, north, easting, northing, 5); // "17SKB7150093500" | null
  geo.normalizeMgrsSquare(text);
  geo.normalizeMgrs(text);       // canonical MGRS or null
  geo.mgrsToUtm(text);           // {zone, north, hemisphere, easting, northing} | null
  geo.mgrsToLatLon(text);        // {lat, lon} | null
  geo.parseMgrs(text);           // {canonical, zone, north, ..., lat, lon, precision, band, col, row} | null
  geo.formatDmsPair(lon, lat);
  geo.formatDms(value, 'lat' | 'lon', decimals);
  geo.formatDmsShort(value, precise);
  geo.parseDms(text); geo.parseDegrees(text); geo.parseLatLonDms(text);
  geo.gridConvergence(zone, north, easting, northing);
  geo.gmAngle(decl, conv); geo.gmMils(deg); geo.convergenceMils(deg);
  geo.formatGmText(gm, decl); geo.formatGmAngle(deg);
  geo.declinationSvg(decl, conv, gm, year); // exact declination_svg.blood output
  geo.haversineMeters(aLat, aLon, bLat, bLon);
  geo.initialBearingDeg(aLat, aLon, bLat, bLon);
  geo.polygonAreaM2([[lon, lat], ...]); // accepts [lon,lat] or {lon,lat}
  geo.pathLengthM([[lon, lat], ...]);
  geo.destroy();
  ```
- Spike evidence and the ABI/string-passing decision are documented in
  [`WASM_SPIKE.md`](WASM_SPIKE.md).

## Validation

```sh
blood check
blood test .            # 51 tests: 24 behavior (incl. 10 datum-grid/CRS policy), 7 WMM/declination, 7 shrinking properties, 13 parity suites
blood lint landnav-geo
blood lint landnav-geo.wasm
blood build adapters/landnav-geo-wasm --target wasm32-unknown-unknown --emit cdylib -o adapters/landnav-geo-wasm/landnav_geo.wasm
node tools/parity/run_parity.js
node tools/parity/stress.js                                # deterministic randomized stress
node tools/parity/stress.js --points 20000 --segments 5000 --polygons 1000 \
  --format 50000 --zone-cases 5000                   # larger sweep
node tools/parity/accuracy_proj.js                         # independent PROJ/cs2cs accuracy
node tools/parity/declination_svg.js                       # 35/35 exact SVG parity (skips without landnav-maps)
node bench/full.js --out bench/results.json          # full 4-backend speed matrix
```

Both lints report 0 findings. The property suite covers UTM/UPS round-trips, MGRS shape and
normalization, DMS rollover/round-trip, total formatting over arbitrary `f64` bits,
arbitrary UTF-8 parsing, measure invariants and mils alignment.

### Randomized stress and independent accuracy

`tools/parity/stress.js` uses a fixed seed (`0x5eed1234`) and compares against the Rust
`mgrs-convert` oracle, `map-core.js` in Node `vm`, and reference transcriptions of the
`src/declination.rs` compact-DMS/mils rules. Latest 20k sweep (20,051 points including edge
fixtures):

- UTM/UPS forward: 0 failures, max abs error **1.863e-9 m** (zone/hemisphere exact).
- MGRS p0/p5 reference strings: **40,102/40,102 exact**. MGRS p11 (1 µm cells): 9 strings
  differ by one last digit (`±1 µm` cell boundary) out of 20,051, all due to the sub-2 nm
  numeric difference between pure-Blood math and Rust libm; the coordinate error itself is
  ≤ 1.863e-9 m.
- `mgrs_from_utm`: 5,000 exact; `parse_mgrs` + cell center: 4,280/4,280, max center error
  **5.116e-13 deg**.
- JS `latLonToUtm`: 20,051/20,051 (max **9.313e-10 m**); JS `formatDMS`: **20,051/20,051
  exact**; haversine max 4.470e-8 m; bearing max 1.137e-13 deg; polygon area max 1.129e-3 m².
- Near-antipodal haversine is ill-conditioned (`asin(sqrt(h))`): targeted probes differ by up
  to ~0.19 m at 20,000 km (relative ~9.5e-9) due to pure-math vs libm trig ULPs; stress uses a
  1e-8 relative distance tolerance. Very large random polygons can differ by ~0.04 m²
  (relative ~1e-10); stress uses a 1e-9 relative area tolerance.
- Compact DMS exact strings: 100,040/100,040; G-M/convergence mils: 100,040/100,040;
  grid convergence vs oracle recipe: max 3.280e-11 deg. An independent follow-up audit also
  reported 0 mismatches across 49,000 `formatDmsPair` cases (39,600 targeted exact-tie
  probes), 113,518 `formatDmsShort` cases, and 56,759 each of G-M text/angle and mils ties.
- JS glue edge cases (including two-point `pathLengthM`, degenerate polygons and empty
  inputs) are pinned in `tools/parity/run_parity.js`; two-point path length was fixed there.

`tools/parity/accuracy_proj.js` compares against PROJ 9.9.1 `cs2cs` on all 40 sheet centers:
grid convergence max **5.155e-10 deg**, UTM forward max **4.773e-9 m**, UTM inverse max
**5.400e-13 deg**.

### Parity harness and results

Fixtures in [`../tools/parity/fixtures/`](../tools/parity/fixtures) are generated from (read-only)
`/mnt/development/landnav-maps`: 40 area configs (36 non-prototype including inherited
`extends` configs), `target/release/landnav geo`, `web/js/map-core.js` evaluated in Node, and a
small Rust oracle using `mgrs-convert 0.1.0` plus the `geo.rs` convergence recipe.
Regenerate with:

```sh
sh tools/parity/refresh.sh /mnt/development/landnav-maps
```

Latest run: **4,372 / 4,372 judged parity checks passed, 0 failures**.

| Group | Cases | Max abs error | Tolerance |
|---|---:|---:|---:|
| Sheet center UTM easting/northing vs config | 80 | 3.803e-2 m | 1.0 m |
| Sheet center zone / hemisphere | 80 | 0 | exact |
| Sheet center MGRS square vs config and audit | 80 | 0 | exact |
| Sheet grid convergence vs `landnav geo` printed | 40 | 4.746e-5 deg | 1e-4 deg |
| Sheet G-M collar text from config values | 40 | 0 | exact |
| Sheet G-M/mils parity (`gm_mils`, `convergence_mils`) | 80 | 0 | exact |
| Sheet corner DMS label parsing (all 40*4) | 160 | 0 | 1e-12 deg |
| `mgrs-convert` edge + 128 deterministic random points: UTM/UPS | 358 | 1.863e-9 m | 1e-5 m |
| `mgrs-convert` edge + random MGRS p0/p5/p11 | 537 | 0 | exact |
| `mgrs-convert` edge UTM/UPS inverse | 28 | 4.743e-13 deg | 1e-8 deg |
| Edge grid convergence (oracle recipe) | 10 | 9.978e-12 deg | 1e-8 deg |
| Edge `mgrs_from_utm` (15 valid + 7 invalid) | 22 | 0 | exact |
| Edge `parse_mgrs` valid centers/precision + 20 invalid | 220 | 4.756e-13 deg | 1e-8 deg |
| Edge compact DMS + mils tables | 43 | 0 | exact |
| JS glue two-point/polyline length and degenerate polygon edges | 8 | 0 | 1e-9 |
| JS `latLonToUtm` on 379 points (centers, 160 corners, 51 edges, 128 random) | 758 | 1.164e-10 m | 1e-4 m |
| JS `formatDMS` on 379 points + 25 rollover cases | 404 | 0 | exact |
| JS haversine distance on 51 segments | 51 | 9.095e-13 m | 1e-4 m + 1e-12 rel |
| JS initial bearing on 49 defined segments | 49 | 6.764e-12 deg | 1e-7 deg |
| JS polygon area on 48 polygons (40 sheet frames + edges) | 48 | 5.960e-8 m² | 1e-3 m² + 1e-12 rel |

MGRS parse/from-UTM cases cover valid UTM/UPS references at precision 0..11, outer whitespace
and lowercase, one-digit zones, 20 malformed forms (odd/too many digits, bad zone/band/square,
internal whitespace, non-ASCII, trailing text) and out-of-coverage UTM/UPS errors.

Edge coverage includes UTM zone boundaries, equator/hemisphere, band boundaries, antimeridian
and ±180, Norway/Svalbard exceptions, 84/-80 UTM/UPS transitions, both poles, MGRS boundary
nudging, invalid-input failures, DMS 59.999″/60′ rollover, mils rounding, degenerate polygons
and antipodal distance vectors.

Two informational differences are expected and documented: `gobekli` and `gobekli_adventure`
configure `gm = 5.9` while `decl - conv = 5.8 - (-0.05) = 5.85`; their `gm_text` matches
`format_gm_text(gm, decl) = "G-M ANGLE 5.9° E  •  MAGNETIC NORTH 5.8° E OF TRUE"`, while
`format_gm_text(5.85, 5.8)` renders `5.8` with ties-to-even matching Rust/Python, so the
audit's 0.1-degree config rounding is the only source. The audit itself allows 0.06 deg for
G-M.

### Benchmark

Full four-backend comparison (`node bench/full.js --out bench/results.json`; Node v26.15.1,
linux/x64; 5,000 warmup iterations, 5 timed trials, median ns/op). Full table, raw trials,
checksums, sizes and startup/load timings are in [`../bench/README.md`](../bench/README.md) and
[`../bench/results.json`](../bench/results.json). Representative rows:

| Operation | Blood native | Blood WASM + glue | JS map-core | Rust native |
|---|---:|---:|---:|---:|
| `utm_forward` | 186.8 ns (5.35M/s) | 686.6 ns (1.46M/s) | – | 90.9 ns (11.0M/s) |
| `utm_forward_js` / `latLonToUtm` | 52.2 ns (19.2M/s) | 558.8 ns (1.79M/s) | 2106.0 ns (475k/s) | 51.0 ns (19.6M/s) |
| `utm_inverse` | 283.3 ns (3.53M/s) | 795.9 ns (1.26M/s) | – | 163.6 ns (6.11M/s) |
| `mgrs_square` | 240.7 ns (4.16M/s) | 518.6 ns (1.93M/s) | – | 149.5 ns (6.69M/s) |
| `parse_mgrs` | 42.3 ns (23.7M/s) | 2134.8 ns (468k/s) | – | 22.9 ns (43.6M/s) |
| `format_dms_pair` / `formatDMS` | 177.5 ns (5.63M/s) | 519.0 ns (1.93M/s) | 954.3 ns (1.05M/s) | 345.3 ns (2.90M/s) |
| `grid_convergence` | 493.0 ns (2.03M/s) | 966.4 ns (1.03M/s) | – | 295.3 ns (3.39M/s) |
| `haversine_m` | 45.0 ns (22.2M/s) | 63.0 ns (15.9M/s) | 1286.7 ns (777k/s) | 29.1 ns (34.4M/s) |
| `polygon_area_m2` | 63.6 ns (15.7M/s) | 182.3 ns (5.48M/s) | 2447.5 ns (409k/s) | 25.9 ns (38.5M/s) |

Artifacts as recorded in `bench/results.json` (that run predates WMM/declination SVG; the
current `adapters/landnav-geo-wasm/landnav_geo.wasm` is 208,488 B with 28 `lg_*` exports): Blood native executable
297,912 B (spawn median 1.75 ms), Blood WASM 114,620 B
(first compile+instantiate 18.84 ms, cached median 0.24 ms), WASM glue 11,697 B (current
`adapters/landnav-geo-wasm/landnav_geo.js` is 12,095 B), JS `map-core.js` 46,423 B, Rust native 459,928 B (spawn
median 1.69 ms). Native Blood is ~2x
faster than `mgrs-convert` on canonical UTM/MGRS, ~40x faster than JS `latLonToUtm`, and
WASM glue overhead dominates very fast operations (`gm_angle`, `parse_degrees`); WASM is
still 2-20x faster than the JS helpers for the five operations map-core exposes. Numbers are
machine/Node-dependent; see `bench/README.md` for caveats (Rust mirrors, glue overhead,
per-call Vec allocation).

## Known limitations

- This document covers `landnav-geo` (plus host `geo audit`/batch declination) only; the
  wider workspace adds `landnav-raster`, `landnav-terrain`, `landnav-viewshed`,
  `landnav-build`, `landnav-vector`, `landnav-osm`, `landnav-hydro`, `landnav-analysis`,
  `landnav-verify`, `landnav-export`, `landnav-qa`, `landnav-prep`, `landnav-ingest`,
  `landnav-kit`, `landnav-kit-wasm` and the offline `demo/` (see top-level
  [`README.md`](../README.md) and the [documentation index](README.md)).
- MGRS covers lat/lon and UTM/UPS -> reference, parsing, canonical display and cell centers;
  there is no sub-cell offset/rectangle geometry API beyond the cell center. At precision 11
  (1 µm cells), a coordinate within ~2 nm of a cell boundary can differ by one last digit
  from Rust libm-based `mgrs-convert` because Blood's pure math differs by ULPs; p0..p5
  (1 m cells) were 100% exact over 20k stress points.
- `utm_forward`/`utm_inverse` cover WGS 84 only; no other map projections beyond UTM/UPS.
  Pure NTv2/GTX grid transforms and CRS/vertical-datum policy are implemented in
  [`CRS_DATUM.md`](CRS_DATUM.md) and wired into `landnav-raster`/`landnav-prep` grid-backed
  warp, vertical conversion and GeoTIFF metadata; they are not a full EPSG catalog or
  time-dependent datum engine and grids must be supplied explicitly.
  WMM2020/WMM2025 declination is included (`geomag.blood`) and matches
  `world_magnetic_model 1.2025.0` within <0.001° except the physically singular dip pole.
- Polygon area and bearing follow `map-core.js` exactly, including its naive antimeridian
  polygon sum and undefined antipodal bearing.
- `format_dms` caps seconds decimals at 12 and falls back to fixed decimal degrees for
  magnitudes >= 1e15.

## License

MIT. See [`../LICENSE`](../LICENSE).
