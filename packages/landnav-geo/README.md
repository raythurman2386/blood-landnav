# landnav-geo

Pure-Blood (`caps: []`, no FFI, no runtime dependencies) geodetic and land-navigation math
for the LandNav Field Kit and [`landnav-maps`](../../docs/GEODETIC.md). It is a normal
workspace library package under `packages/`; the thin C-ABI/WebAssembly adapter lives
separately in [`adapters/landnav-geo-wasm`](../../adapters/landnav-geo-wasm/README.md).

## Layout

| File | Contents |
|---|---|
| `types.blood` | `GeoError`, `LatLon`, `Utm`, `Axis`, coordinate validation and UTM labels |
| `constants.blood` | WGS 84 ellipsoid, Earth radius, mils and MGRS constraints |
| `utm.blood`, `proj_tmerc.blood` | Karney WGS 84 UTM/UPS forward/inverse, longitude normalization and PROJ-compatible exact Transverse Mercator helpers used by analysis |
| `mgrs.blood`, `mgrs_parse.blood` | MGRS 100 km squares, formatted references, parse/normalize, cell centers and UTM/lat-lon conversions |
| `dms.blood` | DMS/degrees parse and formatted output (lat/lon pairs, short form, rollover) |
| `declination.blood`, `geomag.blood`, `declination_svg.blood` | Grid convergence, G-M angle/text/mils, WMM2020/WMM2025 declination + uncertainty/year span and official-style declination SVG |
| `measure.blood` | Haversine distance, initial bearing, spherical polygon area (Chamberlain-Duquette) and path length |
| `datum_grid.blood`, `vertical_datum.blood`, `crs_policy.blood` | Pure NTv2/GTX grid parsers + bilinear transforms, explicit horizontal/vertical CRS descriptors and typed `MissingGrid`/`Unsupported`/`OutOfBounds` policy (`docs/CRS_DATUM.md`) |
| Tests | `landnav_geo_tests.blood`, `geomag_tests.blood`, `datum_tests.blood`, `property_tests.blood`, `parity_tests.blood` (51 tests total) |

## Guarantees and parity

- Public API and conventions are documented in [`docs/GEODETIC.md`](../../docs/GEODETIC.md)
  and [`docs/CRS_DATUM.md`](../../docs/CRS_DATUM.md).
- Geodetic parity: 4,050/4,050 judged Rust/JS/`mgrs-convert` checks; PROJ accuracy on 33
  sheet centers; 28/28 declination SVG exact; synthetic 40-comparison NTv2/GTX PROJ gate.
- No filesystem, network, environment or process access; no FFI exports. Hosts pass bytes
  and values in and own all I/O.

## Commands

```sh
blood check
blood test packages/landnav-geo
blood lint landnav-geo
```

The geo WASM adapter is built separately:

```sh
blood build adapters/landnav-geo-wasm --target wasm32-unknown-unknown --emit cdylib \
  -o adapters/landnav-geo-wasm/landnav_geo.wasm
```
