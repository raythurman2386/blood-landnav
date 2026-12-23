# Architecture and capability boundary

The workspace (`workspace.blood`) is a pure-Blood geospatial kernel with thin hosts. All
geospatial computation lives in `caps: []` packages; only the native CLI host can touch the
filesystem/stdio/environment, and only the two WASM adapters declare FFI exports.

## Package graph

Dependencies are path dependencies declared in each `package.blood`:

```text
landnav-geo (root, caps: [])
├── landnav-raster ── landnav-terrain ── landnav-vector
│                           │                 │
│                           ├── landnav-hydro ├── landnav-vector
│                           └── landnav-analysis
├── landnav-build ── landnav-verify
│        └── landnav-export (also uses build JValue/JSON)
├── landnav-qa (uses build JValue/JSON + raster GeoTIFF metadata)
├── landnav-prep (uses build, raster, vector, osm, hydro, analysis)
├── landnav-osm (standalone)
├── landnav-viewshed (standalone, own DemGrid contract)
└── landnav-kit (host, caps: [.Fs, .Stdio, .Env, .Process]) ── depends on all pure packages
        │
landnav-kit-wasm (caps: [], ffi: lk_*) ── geo, raster, terrain, viewshed
wasm/ (landnav-geo.wasm, caps: [], ffi: lg_*) ── landnav-geo
```

`landnav-analysis` depends on geo, raster, terrain, viewshed, vector and build.
`landnav-hydro` depends on geo, raster, terrain, vector and build. `landnav-export` depends on
build; `landnav-qa` depends on build and raster; `landnav-prep` depends on build, raster,
vector, osm, hydro and analysis. `landnav-osm` carries its own ordered JSON DOM/serializer
because its Python-compatible formatting rules differ from the build package's JSON module.

## Capability and FFI table

| Package/member | Path | Caps | FFI | Tests |
|---|---|---|---:|---:|
| `landnav-geo` | `.` (root) | `[]` | none | 40 |
| `landnav-geo.wasm` | `wasm/` | `[]` | `Ffi { symbols: ["lg_*"] }` | 0 (geo tests exercise it) |
| `landnav-raster` | `packages/landnav-raster` | `[]` | none | 23 |
| `landnav-terrain` | `packages/landnav-terrain` | `[]` | none | 25 |
| `landnav-viewshed` | `packages/landnav-viewshed` | `[]` | none | 12 |
| `landnav-build` | `packages/landnav-build` | `[]` | none | 10 |
| `landnav-vector` | `packages/landnav-vector` | `[]` | none | 21 |
| `landnav-osm` | `packages/landnav-osm` | `[]` | none | 12 |
| `landnav-hydro` | `packages/landnav-hydro` | `[]` | none | 8 |
| `landnav-analysis` | `packages/landnav-analysis` | `[]` | none | 7 |
| `landnav-prep` | `packages/landnav-prep` | `[]` | none | 5 |
| `landnav-export` | `packages/landnav-export` | `[]` | none | 8 |
| `landnav-qa` | `packages/landnav-qa` | `[]` | none | 10 |
| `landnav-verify` | `packages/landnav-verify` | `[]` | none | 12 |
| `landnav-kit` (`landnav_kit`) | `packages/landnav-kit` | `[.Fs, .Stdio, .Env, .Process]` | none | 26 |
| `landnav-kit-wasm` | `packages/landnav-kit-wasm` | `[]` | `Ffi { symbols: ["lk_*"] }` | 4 |
| **Total** | | | | **223** |

All pure packages list `verify` only as a `test_deps` entry (`source: .Blood`); there are no
runtime dependencies. `bench/native` is a workspace member for benchmarking only.

## I/O ownership and boundaries

- **Pure kernel** (`landnav-geo`, `raster`, `terrain`, `viewshed`, `build`, `vector`, `osm`,
  `hydro`, `analysis`, `prep`, `export`, `qa`, `verify`): functions take owned values and/or
  byte slices and return values or byte vectors. No file paths are opened, no network calls
  are made, no process environment is read.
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
    owns cached file reads/writes and refuses implicit `<root>/data` writes or live network
    fetches.
- **Native host** (`packages/landnav-kit`): the only package with
  `[.Fs, .Stdio, .Env, .Process]`; `.Process` is used solely by non-dry-run `build` to run
  `rustgis-cli`. `args.blood` parses arguments into typed commands; pure conversion modules
  (`transform.blood`, `report.blood`, `prep.blood`, `osm_cli.blood`, `verify_cli.blood`,
  `prepare_cli.blood`, `export_cli.blood`, `field_cli.blood`, `qa_cli.blood`,
  `prep_run.blood`) plus `main.blood` perform reads/writes and dispatch. It never modifies
  `landnav-maps`; read-only assumptions matter for parity gates and the map-run harness.
- **WASM adapters**: `wasm/` (`landnav_geo.wasm`) exports 28 `lg_*` geodetic functions and
  `packages/landnav-kit-wasm` (`demo/landnav_kit.wasm`) exports 10 `lk_*` terrain/viewshed/info
  functions. Both modules have **0 imports**; strings/bytes cross the ABI via caller-owned
  buffers. JS glue lives in `wasm/landnav_geo.js` and `demo/landnav_kit.js`.
- **Offline demo** (`demo/`): zero-build static page loading `demo/landnav_kit.wasm` and two
  bundled GeoTIFF samples; no network requests, CDN or build step.

## Data and pipeline flow

1. **Geodesy**: lat/lon ↔ UTM/UPS, MGRS, DMS, convergence, G-M/mils, WMM declination and
   declination SVG (`landnav-geo`).
2. **Raster input/prep**: classic GeoTIFF parse/write, HGT decode, clamp/feet/translate,
   offline source planning, VRT/mosaic helpers and GDAL-compatible warp (`landnav-raster`).
3. **Terrain/viewshed**: six terrain metrics and science pack on `DemGrid`
   (`landnav-terrain`); single/cumulative viewshed (`landnav-viewshed`).
4. **Vectorization**: contours, polygonize, GeoJSON and GeoPackage writer
   (`landnav-vector`); OSM cache parsing/planning/vectorization (`landnav-osm`).
5. **Analysis packs**: UTM-frame terrain/cliffs, viewshed and science outputs (`landnav-analysis`);
   hydrology conditioning/routing/streams/watersheds/TWI/HAND (`landnav-hydro`).
6. **Build/verify**: `landnav-build` emits the normalized command stream; `landnav-verify`
   audits, summarizes/diffs, checks command fixtures and portabilizes `.rgis` JSON;
   `landnav-export` builds science packs, GeoLibre 0.2.0 projects and field-packs
   (`landnav-kit export ...`) from prepared inputs; `landnav-qa` provides provenance,
   catalog and QA reporting (`landnav-kit provenance|catalog|qa`); `landnav-prep` plans and
   hosts staged offline prep (`landnav-kit prep`).

## Non-goals and current limits

This is a terrio-compatible vertical slice for the Field Kit, not full terrio/GDAL:

- No network/TLS/S3/cloud I/O, no remote OSM/DEM fetching (planning/offline caches only).
- Classic single-band GeoTIFF only; no BigTIFF, multi-band, overviews or JPEG/PNG/WebP
  codecs; no generic CRS/EPSG catalog or arbitrary map projections.
- No Shapefile/FileGDB; GeoPackage support is write-only for contour line layers (no RTree,
  no reader); no point-cloud support.
- `materialize` is not implemented. `landnav-kit build` supports dry-run command streams
  (parity-pinned) and non-dry-run save via `rustgis-cli` + in-place portabilize (requires
  the external `rustgis-cli` binary; default target writes under `<root>/projects`, so pass
  `--project` to target scratch if `landnav-maps` must remain untouched).
  `landnav-kit export` packages prepared artifacts and does not run Python/QGIS/PDF
  generators or fetch remote data. `landnav-kit prep` is offline-only over cached inputs
  (no live OSM/DEM fetch, no raw Census grid generation).
- `landnav-maps` viewer integration remains plan-only in
  [`INTEGRATION_PLAN.md`](INTEGRATION_PLAN.md); no file under `/mnt/development/landnav-maps`
  is modified by this repository.
