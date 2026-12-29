# Architecture and capability boundary

The workspace (`workspace.blood`) is a pure-Blood geospatial kernel with thin hosts. All
geospatial computation lives in `caps: []` packages; only the native CLI host can touch the
filesystem/stdio/environment/process capabilities, and only the explicit WASM adapter
packages and RustGIS plugin declare FFI exports.

## Package graph

Dependencies are path dependencies declared in each `package.blood`
(shown with `package-name (package-path)` for workspace layout):

```text
landnav-geo (packages/landnav-geo, caps: [])
├── landnav-raster ── landnav-terrain ── landnav-vector
│                           │                 │
│                           ├── landnav-hydro ├── landnav-vector
│                           └── landnav-analysis
├── landnav-build ── landnav-verify
│        ├── landnav-export (also uses build JValue/JSON + ZIP writer/reader)
│        └── landnav-ingest (also uses geo, vector GPKG writer, export ZIP reader)
├── landnav-qa (uses build JValue/JSON + raster GeoTIFF metadata)
├── landnav-prep (uses build, raster, vector, osm, hydro, analysis)
├── landnav-osm (standalone)
├── landnav-viewshed (standalone, own DemGrid contract)
└── landnav-kit (host, caps: [.Fs, .Stdio, .Env, .Process]) ── depends on all pure packages
        │
adapters/landnav-kit-wasm (landnav-kit-wasm, caps: [], ffi: lk_*) ── geo, raster, terrain, viewshed
adapters/landnav-geo-wasm (landnav-geo.wasm, caps: [], ffi: lg_*) ── landnav-geo
```

`landnav-analysis` depends on geo, raster, terrain, viewshed, vector and build.
`landnav-hydro` depends on geo, raster, terrain, vector and build. `landnav-export` depends on
build; `landnav-ingest` depends on geo, build, vector and export (for the pure ZIP reader);
`landnav-qa` depends on build and raster; `landnav-prep` depends on build, raster, vector,
osm, hydro and analysis. `landnav-osm` carries its own ordered JSON DOM/serializer because
its Python-compatible formatting rules differ from the build package's JSON module.

## Capability and FFI table

| Package/member | Path | Caps | FFI | Tests |
|---|---|---|---:|---:|
| `landnav-geo` | `packages/landnav-geo` | `[]` | none | 51 |
| `landnav-geo.wasm` | `adapters/landnav-geo-wasm` | `[]` | `Ffi { symbols: ["lg_*"] }` | 0 (geo tests exercise it) |
| `landnav-raster` | `packages/landnav-raster` | `[]` | none | 39 |
| `landnav-terrain` | `packages/landnav-terrain` | `[]` | none | 28 |
| `landnav-viewshed` | `packages/landnav-viewshed` | `[]` | none | 16 |
| `landnav-build` | `packages/landnav-build` | `[]` | none | 11 |
| `landnav-vector` | `packages/landnav-vector` | `[]` | none | 24 |
| `landnav-osm` | `packages/landnav-osm` | `[]` | none | 12 |
| `landnav-hydro` | `packages/landnav-hydro` | `[]` | none | 11 |
| `landnav-analysis` | `packages/landnav-analysis` | `[]` | none | 9 |
| `landnav-prep` | `packages/landnav-prep` | `[]` | none | 7 |
| `landnav-export` | `packages/landnav-export` | `[]` | none | 9 |
| `landnav-qa` | `packages/landnav-qa` | `[]` | none | 10 |
| `landnav-verify` | `packages/landnav-verify` | `[]` | none | 12 |
| `landnav-ingest` | `packages/landnav-ingest` | `[]` | none | 7 |
| `blood-gis` | `packages/blood-gis` | `[]` | none | 11 |
| `landnav-kit` (`landnav_kit`) | `packages/landnav-kit` | `[.Fs, .Stdio, .Env, .Process]` | none | 33 |
| `landnav-kit-wasm` | `adapters/landnav-kit-wasm` | `[]` | `Ffi { symbols: ["lk_*"] }` | 4 |
| `blood_rustgis_plugin` | `plugins/rustgis` | `[]` | `Ffi { symbols: ["host_call", "host_result", "blood_alloc", "rustgis_*"] }` | 0 |
| **Total** | | | | **294** |

All pure packages list `verify` only as a `test_deps` entry (`source: .Blood`); there are no
runtime dependencies. `bench/native` is a workspace member for benchmarking only.

## Repository layout

- `packages/` — every pure `caps: []` library package, each self-contained with its
  `package.blood`, README, tests and fixtures owned by its package/tool.
- `packages/landnav-kit/` — the only native CLI host.
- `adapters/` — WASM-only adapter packages (`landnav-geo-wasm`, `landnav-kit-wasm`).
- `plugins/rustgis/` — RustGIS plugin adapter workspace member.
- `apps/landnav-studio/` — standalone desktop app workspace (not a root member).
- `tools/` — development tooling grouped as `parity/`, `scientific-conformance/`,
  `verify/`, `map-run/`, `county-map/`, `terrio-parity/`, plus `verify_all.sh` and
  `check_docs_links.py`.
- `bench/`, `demo/`, `docs/`, `assets/` — benchmarks, offline demo, documentation and artwork.

## I/O ownership and boundaries

- **Pure kernel** (`landnav-geo`, `raster`, `terrain`, `viewshed`, `build`, `vector`, `osm`,
  `hydro`, `analysis`, `prep`, `export`, `qa`, `verify`, `ingest`, `blood-gis`): functions take owned
  values and/or byte slices and return values or byte vectors. No file paths are opened, no
  network calls are made, no process environment is read.
  - The `landnav-osm` URL/tile/Overpass planners return strings/plans; they never fetch.
  - The `landnav-raster` DEM source planner returns tile names/URLs/`dem_source.json` text;
    it never downloads.
  - `landnav-build` receives directory listings and config text from `landnav-kit` in a
    `BuildContext`; it does not read the `landnav-maps` tree itself.
  - `landnav-export` builds pack/project/manifest content in memory; `landnav-kit`'s
    `export_cli.blood`/`field_cli.blood` own file staging, ZIP writes and output paths, and
    never invoke Python/QGIS/PDF generators.
  - `landnav-qa` reads no files; `qa_cli.blood` gathers repo files/registry text and calls
    the pure provenance/catalog/QA model. `landnav-verify` receives project/config JSON text
    and path-existence flags from the host.
  - `landnav-prep` parses/plans stages and builds hydro products in memory; `prep_run.blood`
    owns cached file reads/writes and refuses implicit `<root>/data` writes. Missing raw
    DEM/OSM inputs are acquired over host-owned HTTP (`http_host.blood`, `curl`).
  - `landnav-ingest` converts embedded project layers to GeoJSON/GeoPackage, parses/validates
    ArcGIS pages into pure state, and reads SQLite/GeoPackage pages/ACLF text for the Census
    grid; all file/transport I/O and `curl` calls stay in `landnav-kit/data_cli.blood`.
- **Native host** (`packages/landnav-kit`): the only package with
  `[.Fs, .Stdio, .Env, .Process]`; `.Process` invokes `rustgis-cli` (non-dry-run `build`),
  `magick` (batch declination PNGs), and `curl` (live DEM/OSM fetch, `fetch-arcgis`, Census
  download). `args.blood` parses arguments into typed commands; pure conversion modules
  (`transform.blood`, `report.blood`, `prep.blood`, `geo_audit.blood`,
  `declination_cli.blood`, `osm_cli.blood`, `verify_cli.blood`, `prepare_cli.blood`,
  `export_cli.blood`, `field_cli.blood`, `qa_cli.blood`, `data_cli.blood`,
  `prep_run.blood`) plus `main.blood` perform reads/writes and dispatch. It never modifies
  `landnav-maps`; read-only assumptions matter for parity gates and the map-run harness.
- **WASM adapters**: `adapters/landnav-geo-wasm` (`adapters/landnav-geo-wasm/landnav_geo.wasm`)
  exports 28 `lg_*` geodetic functions and `adapters/landnav-kit-wasm`
  (`demo/landnav_kit.wasm`) exports 10 `lk_*` terrain/viewshed/info functions. Both modules
  have **0 imports**; strings/bytes cross the ABI via caller-owned buffers. JS glue lives in
  `adapters/landnav-geo-wasm/landnav_geo.js` and `demo/landnav_kit.js`.
- **Offline demo** (`demo/`): zero-build static page loading `demo/landnav_kit.wasm` and two
  bundled GeoTIFF samples; no network requests, CDN or build step.

## Data and pipeline flow

1. **Geodesy**: lat/lon ↔ UTM/UPS, MGRS, DMS, convergence, G-M/mils, WMM declination and
   declination SVG (`landnav-geo`).
2. **Raster input/prep**: classic GeoTIFF parse/write (multi-strip DEFLATE with official
   `dem.rs` 8 KiB / terrio default 64 KiB block budgets), HGT decode, clamp/feet/translate,
   offline source planning, VRT/mosaic helpers (500M-cell cap) and GDAL-compatible warp
   (`landnav-raster`).
3. **Terrain/viewshed**: six terrain metrics and science pack on `DemGrid`
   (`landnav-terrain`); single/cumulative viewshed (`landnav-viewshed`).
4. **Vectorization**: contours, polygonize, GeoJSON and GeoPackage writer with R-tree
   extension/shadow tables/triggers (`landnav-vector`); OSM cache
   parsing/planning/vectorization (`landnav-osm`).
5. **Analysis packs**: UTM-frame terrain/cliffs, viewshed and science outputs (`landnav-analysis`);
   hydrology conditioning/routing/streams/watersheds/TWI/HAND (`landnav-hydro`).
6. **Build/verify**: `landnav-build` emits the normalized command stream; `landnav-verify`
   audits, summarizes/diffs, checks command fixtures and portabilizes `.rgis` JSON;
   `landnav-export` builds science packs, GeoLibre 0.2.0 projects and field-packs
   (`landnav-kit export ...`) from prepared inputs; `landnav-qa` provides provenance,
   catalog and QA reporting (`landnav-kit provenance|catalog|qa`); `landnav-prep` plans and
   hosts cache-first staged prep with host live DEM/OSM fallback (`landnav-kit prep`).
7. **Data ingestion**: `landnav-ingest` materializes project-embedded vector layers to
   GeoJSON/GeoPackage with R-tree and contour GPKGs (`landnav-kit materialize`), pages
   ArcGIS FeatureServer queries (`landnav-kit fetch-arcgis`), and joins Census 2026 grid
   cells/ACLF data across all six regional Albers WKT1 grids with WGS 84 UTM reprojection
   (`landnav-kit census-grid`).

## Non-goals and current limits

This is a terrio-compatible vertical slice for the Field Kit, not full terrio/GDAL:

- No arbitrary network/TLS/S3/cloud I/O beyond the host CLI's `curl`-based live DEM/OSM
  fetch fallback, `fetch-arcgis` and `census-grid` downloads (Blood's `pkg/http` TLS is
  explicitly pre-alpha/unaudited, so `curl` remains the host transport).
- Classic single-band GeoTIFF only (Deflate/LZW, predictor 1/2/3 decode; uncompressed
  single-strip or official multi-strip DEFLATE writer matching DEM/terrio block budgets, with
  per-strip compressed stream bytes possibly differing from zlib/terrio); no BigTIFF,
  multi-band, overviews or JPEG/PNG/WebP codecs; no generic CRS/EPSG catalog or arbitrary
  map projections (Census supports all six regional Albers WKT1 grids → WGS 84 UTM,
  refusing non-Albers source WKT and non-UTM targets; other pipeline paths are WGS 84/NAD83
  → UTM).
- No Shapefile/FileGDB; GeoPackage output writes contour/materialized line layers including
  the R-tree extension/shadow tables/triggers (valid packed tree, fixed deterministic
  `last_change` timestamp and non-STR node clustering differ from official container bytes);
  the Census reader is a read-only SQLite/GPKG subset (no generic write SQLite codec); no
  point-cloud support.
- `landnav-kit build` supports dry-run command streams (parity-pinned) and non-dry-run save
  via `rustgis-cli` + in-place portabilize (requires the external `rustgis-cli` binary;
  default target writes under `<root>/projects`, so pass `--project` to target scratch if
  `landnav-maps` must remain untouched). `landnav-kit export` packages prepared artifacts
  and does not run Python/QGIS/PDF generators or fetch remote data. `landnav-kit prep`
  prefers local caches and falls back to live host DEM/OSM fetch when caches are absent
  (`--skip-osm` forces cached OSM only); its census stage copies cached
  `census_housing.geojson` (raw generation is `landnav-kit census-grid`). Real USGS 3DEP
  legacy/auto prep writes the official `dem_nad83.tif` intermediate; large raw DEM/OSM
  fixtures are uncommitted and `tools/parity/live_dem.py` is an optional on-demand validation.
- `landnav-maps` viewer integration remains plan-only in
  [`INTEGRATION_PLAN.md`](INTEGRATION_PLAN.md); no file under `/mnt/development/landnav-maps`
  is modified by this repository.
