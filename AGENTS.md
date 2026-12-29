# AGENTS.md — Blood LandNav Field Kit

Workspace project (`workspace.blood`) with a pure-Blood geospatial kernel, native CLI host,
C-ABI WASM adapters, parity fixtures, and an offline browser demo. Current tree: **294
workspace tests**, all lints clean, `tools/verify_all.sh` passing.

## First rules

- Preserve the capability boundary:
  - `packages/landnav-geo`, `packages/landnav-raster`, `packages/landnav-terrain`,
    `packages/landnav-viewshed`, `packages/landnav-build`, `packages/landnav-vector`,
    `packages/landnav-osm`, `packages/landnav-hydro`, `packages/landnav-analysis`,
    `packages/landnav-prep`, `packages/landnav-export`, `packages/landnav-qa`,
    `packages/landnav-verify`, `packages/landnav-ingest`, `packages/blood-gis`: `caps: []`, no FFI, no runtime
    dependencies; `verify` is test-only (`test_deps`).
  - `packages/landnav-kit`: the only native host with `[.Fs, .Stdio, .Env, .Process]`; keep
    parsing/conversion helpers pure and tested. `Process` is used only for host tools:
    `rustgis-cli` (non-dry-run `build`, then portabilized via `landnav-verify`), `magick`
    (declination SVG→PNG), and `curl` (live DEM/OSM fetch, `fetch-arcgis`, Census cache
    download).
  - `adapters/landnav-geo-wasm`, `adapters/landnav-kit-wasm` and `plugins/rustgis`: the only
    packages with `ffi: Ffi { symbols: [...] }`; `@export` only there.
- Do not edit `/mnt/development/landnav-maps` from this repo. Viewer integration is plan-only
  in `docs/INTEGRATION_PLAN.md` until reviewed. Read-only parity/map-run flows must never
  write there.
- No commit/tag/publish without review.
- Keep terrio parity fixtures static and reproducible; do not weaken tolerances to hide diffs.
- Preserve SPDX license headers in `.blood` files and keep `NOTICE`, `THIRD_PARTY_NOTICES.md`
  and `LICENSES/` in sync when porting or adapting derived code.
- Do not document unintegrated/planned features as available; check source/CLI/tests.

## Blood environment

Pinned toolchain is Blood 0.0.26; WASM needs Clang/lld (`BLOOD_CC`).

```sh
export PATH=/tmp/opencode/blood-toolchain:/tmp/opencode/clang-root/bin:$PATH
export LD_LIBRARY_PATH=/tmp/opencode/clang-root/usr/lib64
export BLOOD_CC=/tmp/opencode/clang-root/bin/clang
export HOME=/tmp/opencode/blood-home
```

`HOME` is overridden for Blood commands; use absolute paths and do not rely on `~` there.
Blood 0.0.26 docs ship with the toolchain (`share/guide/`, or run `blood guide`); source tag is `v0.0.26`.

## Checks (workspace root)

```sh
blood pkg fetch
blood check
blood test .          # 294 tests across all members (some cached)
blood lint landnav-geo
blood lint landnav-geo.wasm
blood lint landnav-raster
blood lint landnav-terrain
blood lint landnav-viewshed
blood lint landnav-build
blood lint landnav-vector
blood lint landnav-osm
blood lint landnav-hydro
blood lint landnav-analysis
blood lint landnav-export
blood lint landnav-qa
blood lint landnav-prep
blood lint landnav-verify
blood lint landnav-ingest
blood lint blood-gis
blood lint landnav_kit
blood lint landnav-kit-wasm
blood lint blood_rustgis_plugin
```

Both `tools/verify_all.sh` and `.github/workflows/ci.yml` lint all 19 targets above.

Builds:

```sh
blood build landnav_kit.main -o /tmp/opencode/bin/landnav-kit
blood build adapters/landnav-geo-wasm --target wasm32-unknown-unknown --emit cdylib -o adapters/landnav-geo-wasm/landnav_geo.wasm
blood build adapters/landnav-kit-wasm --target wasm32-unknown-unknown --emit cdylib \
  -o demo/landnav_kit.wasm
sh tools/verify_all.sh   # full local validation chain
```

`tools/verify_all.sh` runs check/test/lints, builds to
`${LANDNAV_VERIFY_TMP:-/tmp/opencode/landnav-verify}/bin`, native CLI terrio parity, strict
demo smoke, then when `${LANDNAV_MAPS_ROOT:-/mnt/development/landnav-maps}/areas` exists
runs `tools/parity/build_commands.py`, `tools/verify/parity.py`, `tools/parity/contours.py`,
`tools/parity/osm.py`, `tools/parity/prep.py`, `tools/parity/analyses.py`, `tools/parity/exports.py`,
`tools/parity/qa.py`, `tools/parity/geo_declination.py`, `tools/parity/materialize.py`, `tools/parity/arcgis.py`,
`tools/parity/census.py` and `tools/parity/live_prep.py` (all read-only on maps), then
`tools/parity/run_parity.js`, `tools/parity/accuracy_proj.js` and `tools/parity/declination_svg.js`.
`LANDNAV_VERIFY_SKIP_SLOW=1` skips QA parity and the field-pack export section. CI
(`.github/workflows/ci.yml`) runs
check/test/19 lints/both WASM + CLI builds, CLI terrio parity, geodetic parity and strict
demo smoke; it has no `landnav-maps` checkout.

## Package notes

- **`packages/landnav-geo`**: public API + conventions in `docs/GEODETIC.md` and
  `docs/CRS_DATUM.md`; files
  `types/constants/utm/mgrs/mgrs_parse/dms/declination/declination_svg/geomag/measure/proj_tmerc/datum_grid/vertical_datum/crs_policy`;
  tests `landnav_geo_tests.blood`, `geomag_tests.blood`, `parity_tests.blood`,
  `property_tests.blood`, `datum_tests.blood` (51 total). Pure NTv2/GTX grid parsers +
  bilinear transforms and horizontal/vertical CRS policy (`MissingGrid`/`Unsupported`/
  `OutOfBounds`, no silent null transforms; wired into `landnav-raster`/`landnav-prep`/
  `landnav-kit` via `docs/CRS_DATUM.md`). WMM2020/2025
  (`geomag.blood`, including location/year
  span 1σ uncertainty), declination SVG and `geo audit`/batch `declination` host wiring;
  `proj_tmerc.blood` provides PROJ-compatible exact TM used by analysis. The separate
  `adapters/landnav-geo-wasm` package is the geo C-ABI adapter (`landnav-geo.wasm`,
  28 `lg_*` exports, 185,525 B, 0 imports; committed module at
  `adapters/landnav-geo-wasm/landnav_geo.wasm`, glue `landnav_geo.js` 12,095 B); parity
  harness in `tools/parity/`, benchmark in `bench/`, JS glue tests/fixtures in
  `tools/parity/fixtures`. Do not add FFI/@export to the core package.
- **`packages/landnav-raster`**: `landnav_raster.blood` (types), `tiff_parse.blood`,
  `tiff_write.blood`, `ops.blood` (clamp-sea/feet/translate/scale), `hgt.blood`,
  `dem_plan.blood` (offline plan + `dem_source.json`), `mosaic.blood` (VRT/in-memory, cap
  500M cells), `warp.blood` (GDAL 3.12 kernels, NAD83/WGS84 Hawaii Helmert, geographic→UTM,
  suggested grid), `datum_ops.blood` (GTX vertical conversion); explicit `mask` + band
  `scale`/`offset` + vertical CRS/grid provenance metadata (GeoTIFF internal mask IFD,
  vertical/compound GeoKeys, `GDAL_METADATA` SCALE/OFFSET and `LANDNAV_*` items, propagated
  through raster ops/warp/vertical conversion); tests 39 (`landnav_raster_tests`,
  `prep_tests`, `property_tests`, `mask_tests`, `datum_raster_tests`).
  Classic single-band TIFF only (Deflate/LZW, predictor 1/2/3, tiled/striped, rotated
  PixelIsPoint round-trip); `Raster.pixel_is_point` tracks GTRasterType point grids;
  writer emits uncompressed single-strip or multi-strip DEFLATE with official `dem.rs`
  (8 KiB) / terrio default (64 KiB) `BLOCKYSIZE` blocking and `GTModelType` + EPSG GeoKeys
  (per-strip compressed stream bytes may differ while block layout/metadata/pixels match);
  mosaic rounds geotransform to 16 decimals like GDAL before snap/crop. Real USGS 3DEP
  historical `n38w084` 10812×10812 tile validated end-to-end (0/4,665,600 diffs on
  `dem_nad83`/`dem_wgs84`/`dem_ft` legacy + `usgs_auto`; `dem_source.json` byte-exact).
- **`packages/landnav-terrain`**: `types.blood` shared `DemGrid`/`TerrainError`;
  `dem.blood` ops incl. `aspect_f32`/`slope_f32`/`tri_f32`; `science.blood` official science
  pack; `warp.blood` DemGrid UTM warp/resample; `DemGrid.mask` + hole-aware gradients/science
  (holes excluded from windows, Priority-Flood drains, D8/accumulation/summaries); tests 28. Do not break option/API names.
  GDAL 3.12 arithmetic only (`--kernel-version 3.13` accepted but 3.12 used).
- **`packages/landnav-viewshed`**: own `DemGrid` contract (independent of terrain);
  `viewshed.blood` NORMAL/DEM/GROUND + `viewshed_cumulative`; tests 16 incl. embedded terrio
  CLI parity and hole/legacy tests. Observer coords top-left-relative projected metres
  (north-positive y); scientific default respects nodata/mask/NaN holes (transparent, not
  visible, outputs masked/invalid); legacy numeric-nodata-as-elevation only via explicit
  `ViewshedOptions.nodata_as_elevation`; pure output never cropped.
- **`packages/landnav-build`**: pure build command-stream port (`json.blood`,
  `config.blood`, `defaults.blood`, `dem.blood`, `cartography.blood`, `stream.blood`,
  `build.blood`, tests 11). Adds the Blood-only `county` sheet profile (`frame_size_km`, `scale`-derived page/frame/collar/page-orientation geometry). `python3 tools/parity/build_commands.py --all-configs` pins 36/36
  fixtures and 40/40 area configs exact against official binary; see
  `docs/BUILD_COMMANDS.md`. Package has no I/O; host non-dry-run `build` invokes
  `rustgis-cli` and portabilizes the saved project. `label_profile` selects the shared
  `classic`/`cartographic` label table, `label_classes` emits class-scoped labels, and
  per-area label specs can opt into placement/style tuning (`removeDuplicates`, `weight`,
  `clearance`, `overrun`, `minSize`, `lineOffset`, `font`/`spacing`/etc.) without changing
  existing fixtures/default streams.
- **`packages/landnav-vector`**: exact contour tracing + 4/8-connected polygonize + compact
  GeoJSON + pure SQLite/GeoPackage writer with R-tree (`rtree.blood`; `contour_layer_gpkg`/
  `contour_gpkg`; 1228-byte packed nodes, max 51 cells, shadow tables, `gpkg_rtree_index`
  row, OGR/R-tree/tile-matrix triggers); tests 24 (`contour_tests`, `polygonize_tests`,
  `gpkg_tests`). Committed `tools/parity/contours.py` gates 72/72 unique current-config committed
  contour GPKGs (schema/features/attributes/geometry blobs exact; R-tree extension/shadow
  tables/triggers/tree/bounds/8 bbox queries validated; 80 config outputs, 3 unreferenced
  legacy maps files ignored). GPKG is write-only, contour LineStrings only, fixed
  `fid/geom/ID/ELEV` columns; deterministic `last_change` timestamp and non-STR node
  clustering differ from official container bytes.
- **`packages/landnav-osm`**: pure ordered JSON DOM (`json.blood`), XML scanner
  (`xml.blood`), cache/Overpass/core-API planning + merge/cache build (`cache.blood`),
  military filter + vectorization (`vectorize.blood`); tests 12 (`landnav_osm_tests`). No
  network I/O. Committed `tools/parity/osm.py` gates 244/244 `os_*.json` caches byte-exact and
  388/388 GeoJSON layers exact (382 byte-exact + 6 `sites.geojson` semantic within 1e-12°,
  max 1.42e-14°; remaining 6 differ only ≤2 ULP in Python-compensated averaged `sites`
  points).
- **`packages/landnav-hydro`**: official hydrology prototype on projected DEMs
  (`options.blood`, `core.blood`, `output.blood`; tests 11 incl. mask/hole tests). Priority-Flood/D8/accumulation,
  Strahler/reach tracing, sliver BFS watershed merge, TWI/HAND, GeoJSON/stats; optional
  intermediate rasters (`prep.hydro.intermediates` / `hydro --intermediates`:
  `hydro_filled.tif`, `hydro_fdir.tif` ESRI D8 codes, `hydro_stream_order.tif`,
  `hydro_basin_label.tif`). Validated
  by committed `tools/parity/analyses.py` against fresh official Rust `stone_mountain`: flow_accum
  bit-exact, TWI 8 cells (max 1.14e-5), HAND 2 cells (max 3.05e-5), stats JSON exact/≤1e-12,
  streams/basins properties/counts exact (coords ≤2.84e-14°).
  `compute()` starts from a projected grid; CLI does not auto-warp. Holes
  (nodata/mask/NaN) are excluded from flow and act as open drains; outputs/crops carry masks.
- **`packages/landnav-analysis`**: official prep-output wiring (`analysis.blood`,
  `terrain.blood`, `viewshed.blood`, `science.blood`; tests 9) for terrain/cliffs, viewshed
  (all modes, peak selection), science pack on warped UTM frames; PROJ-compatible TM
  reprojection; polygonize/GeoJSON/stats. Committed `tools/parity/analyses.py` fresh-official
  parity: `stone_mountain` flow_accum exact, TWI 8/HAND 2 cells within Float32 tolerance,
  terrain aspect/slope/TRI within Float32 tolerance (6/6/18 cells), viewshed raster exact,
  terrain stats JSON exact/≤1e-12 and viewshed stats within 1e-12 abs / 1e-15 rel (0.0.26
  correctly rounded trig vs Rust libm 1 ULP on observer coordinates), cliffs 77/77, depressions 257/257 (coords
  ≤2.84e-14°), science `rapa_nui` exact, stone science within Float32 tolerance (TPI 227
  cells). UTM EPSG:326xx/327xx only; physical band scale/offset applied; explicit masks/nodata holes propagate through warp/crop and are marked invalid (conservative window invalidation / open drains).
- **`packages/landnav-prep`**: pure prep-stage planning matching `landnav-maps/src/prep.rs`:
  `prep.blood` parses `prep` options (`bbox`, `units`, contour interval/index levels/layer
  filenames, DEM source sea/legacy/fallback/tiles, `prep.osm`), defines `STAGES` and
  `StageMask`/`parse_only`, resolves `PrepPlan` (`make_plan`: config-gated hydro/terrain/
  viewshed/science/census plus explicit `--only` defaults), offline DEM source plan helpers
  (`sea_mode_for`, `plan_dem_offline`, `dem_source_json_for`, `srtm_cache_names`) and
  `prepare_hydro` (UTM warp + hydro outputs; Blood `prep.hydro.buffer_km` buffered warp
  with frame-cropped rasters/clipped vectors, `prep.hydro.intermediates` rasters); 6 tests.
  `landnav-kit/prep_run.blood` hosts
  `prep <slug>` / `prep --config` cache-first over local files with live host-only fallback
  for missing DEM/OSM sources via `http_host.blood` (`curl`; raw Census grid generation is
  the separate `census-grid` command; never implicitly writes `<root>/data`). Committed
  `tools/parity/prep.py`, `tools/parity/live_prep.py` and `tools/parity/analyses.py` cover orchestration,
  live-fetch mock HTTP and fresh official analysis outputs; USGS legacy/auto paths also write
  the official `dem_nad83.tif` intermediate. See `docs/PREP.md`.
- **`packages/landnav-export`**: pure derivative packagers matching `landnav-maps`:
  `format.blood` (Python-style JSON/number formatting, SHA-256, slug/path guards, HTTP URL stripping before local-path fragment checks),
  `zip.blood` (deterministic classic ZIP writer and classic reader/extractor with
  stored/DEFLATE, CRC-32 and size checks; DEFLATE writer stream differs from zlib bytes but
  members inflate identically), `provenance.blood` (registry validation, DEM/layer
  provenance), `science_pack.blood` (catalog, previews, README, ZIP), `geolibre.blood`
  (format 0.2.0 project build/validate, storymap/print/relief/styles, base-URL/path safety),
  `field_pack.blood` (RustGIS raster path rewrite, manifest/checksums/README_FIELD.md);
  `landnav_export_tests.blood` (9 tests). `landnav-kit export science-pack|geolibre|
  field-pack` owns host file orchestration; no Python/QGIS/PDF generation inside the binary.
  Committed `tools/parity/exports.py` gates all 34 science packs, GeoLibre projects and field packs
  against `landnav-maps/dist` (see `docs/EXPORT.md`).
- **`packages/landnav-qa`**: pure delivery/QA stack matching `landnav-maps`: `json.blood`
  (ordered JSON, Python parse/pretty/clip), `registry_data.blood` (embedded registry
  snapshot), `provenance.blood` (registry validation/lock, DEM family, optional/derived
  layers, show/check-all/summary/publish gate), `catalog.blood` (schema-1 sheet/delivery
  catalog, fast `.rgis` scanner, LFS pointer fallback, invariant checker),
  `sqlite_gpkg.blood` (pure SQLite GPKG metadata reader), `qa.blood` (GeoJSON/TIFF
  inspection, nine checks, schema-1 `osm_qa.json` report); `landnav_qa_tests.blood`
  (10 tests). `landnav-kit` `provenance`/`catalog`/`qa` commands wire it. Committed
  `tools/parity/qa.py` gate (official scripts run read-only at runtime): provenance show 40/40
  byte-exact, check-all/summary byte/exit exact, catalog exact on repo and partial/LFS/
  broken-registry temp repos, OSM QA 34/34 fresh official and 34/34 committed reports,
  plus missing-GDAL/strict-empty/synthetic invalid/zero-name paths; see `docs/QA.md`.
- **`packages/landnav-verify`**: pure project audit (`verify.blood`, all `verify.rs::audit`
  checks + Python raster overlay path), `summarize`/structural diff, fixture helpers, and
  `portabilize`/`strip_sources` (`portabilize.blood`); tests 12 (`landnav_verify_tests`).
  `tools/verify/parity.py` gates 36/36 audit (788 official rows + extra raster row),
  fixture, summarize and portabilize parity.
- **`packages/landnav-ingest`**: pure data-ingestion utilities matching `landnav-maps`:
  `materialize.blood` (embedded project layers → compact GeoJSON + contour GeoPackage with
  R-tree extension/shadow tables/triggers), `arcgis.blood` (query URL/parameter order,
  response validation, duplicate/truncation page state machine), `sqlite_reader.blood`
  (read-only SQLite 3 B-trees/overflow/rowid-alias columns + GPKG WKB/R-tree reader),
  `census.blood`/`census_geom.blood` (six regions, housing classes, ACLF parser/join, all
  six regional Albers WKT1 grids with GRS80 parameters + WGS 84 UTM reprojection,
  rotated-cell overlap), `json.blood` (compact serde-style JSON/SHA-256);
  `landnav_ingest_tests.blood` (7 tests). CLI host `data_cli.blood` wires `materialize`,
  `fetch-arcgis` (curl) and `census-grid` (curl/zip extraction/cache reuse); see
  `packages/landnav-ingest/README.md`.
- **`packages/blood-gis`**: pure-Blood BloodGIS core foundation (`blood_gis`; `caps: []`, no
  runtime deps, tests 11). Explicit horizontal/vertical CRS descriptors and no-fallback
  equality checks, ordered strict JSON DOM/serializer, Point/LineString/Polygon(holes)
  validation with self-intersection/hole/bounds checks, planar measures (projected CRS only),
  Vincenty (1975) WGS 84 geodesic length, antimeridian-safe Chamberlain-Duquette spherical
  area (mean/authalic radius), deterministic GeoJSON, project/layer/feature schema with
  provenance/license validation, deterministic save/parse/validate, attribute filters and
  bbox selection. Plan/accuracy charter/licensing audit: `docs/BLOOD_GIS_PLAN.md`.
- **`packages/landnav-kit`**: CLI host files `args.blood`, `transform.blood`, `report.blood`,
  `prep.blood`, `osm_cli.blood`, `verify_cli.blood`, `prepare_cli.blood`,
  `export_cli.blood`, `field_cli.blood`, `qa_cli.blood`, `data_cli.blood`, `geo_audit.blood`,
  `declination_cli.blood`, `datum_host.blood`, `http_host.blood`, `prep_run.blood`,
  `main.blood`; tests 33 across `kit_tests`, `prep_tests`, `osm_cli_tests`, `prepare_cli_tests`,
  `data_cli_tests`, `geo_audit_tests`. CLI is the only native host; `--threads`
  parsed/unused, `--kernel-version 3.13` accepted but uses 3.12 kernel.
  `build <slug> --root DIR --dry-run --cmds-out FILE` wires `landnav-build`; without
  `--dry-run` the host runs `rustgis-cli run ... --save <project>` via `.Process` and
  portabilizes the saved project in place with `landnav_verify.portabilize_text` (requires
  `rustgis-cli` on PATH; default project path is under `<root>/projects`, so pass
  `--project` to avoid writing into `landnav-maps`). `viewshed --md` crop/geographic scale
  math live in `transform.blood` and must match terrio fixtures. `export` commands wire
  `landnav-export` with prepared inputs only; `materialize`/`fetch-arcgis`/`census-grid` wire
  `landnav-ingest`; `geo audit` and batch `declination` live in `geo_audit.blood`/
  `declination_cli.blood`; live host HTTP transport is `http_host.blood` (`curl`).
  `docs/CLI.md` is the complete reference.
- **`plugins/rustgis`** (`blood_rustgis_plugin`): pure-Blood RustGIS WASM plugin adapter
  (`ffi` symbols only; core packages stay `caps: []`). `host.blood` implements the RustGIS
  ABI (`rustgis_alloc`/`rustgis_call`, host imports patched deterministically from `env.*` to
  `rustgis.call`/`rustgis.result`); `tools.blood` adds `field-check` plus `terrain-inspect`,
  `terrain-contours` and `terrain-metric` (hillshade/slope/aspect/TRI/TPI/roughness). Build
  with `BLOOD_CPU=-mno-simd128` via `python3 plugins/rustgis/scripts/package.py`; verify with
  `python3 plugins/rustgis/scripts/smoke.py --strict` (Python stdlib + official `rustgis-cli`
  0.11.0). Official LandNav project/DEM smoke checks
  use the read-only `landnav-maps` checkout when present. Hydrological/bloodsheds tools are
  intentionally out of scope for this plugin.
- **`adapters/landnav-geo-wasm`**: `exports.blood` (`lg_*` 28 exports), `landnav_geo.js`
  zero-build JS glue and committed `landnav_geo.wasm` (185,525 B, 0 imports); `caps: []`,
  `ffi: Ffi { symbols: ["lg_*"] }`; depends only on `packages/landnav-geo`.
- **`adapters/landnav-kit-wasm`**: `exports.blood` (`lk_*` exports: `lk_abi_version`,
  `lk_terrain`, `lk_hillshade`, `lk_slope`, `lk_aspect`, `lk_tri`, `lk_tpi`,
  `lk_roughness`, `lk_viewshed`, `lk_info`), `landnav_kit_wasm_tests.blood` (4 tests).
  `demo/landnav_kit.wasm` is 307,097 B, 0 imports. Keep WASM output GeoTIFF uncompressed so
  the browser demo can decode it without inflate. `lk_viewshed` is NORMAL only.
- **`demo/`**: zero-build static page + `landnav_kit.js` glue (TIFF metadata parser and
  uncompressed raster decoder) + `landnav_kit.wasm` + samples; run `node demo/smoke.js`
  (`--strict` fails on compare mismatches). No network/CDN.
- **`tools/terrio-parity/`**: Python stdlib oracle/fixtures/harness (45 cases, 7 inputs,
  ~1.2 MiB); regenerate with `python3 generate_fixtures.py` (needs terrio 0.15.0 on PATH);
  compare with `compare.py run`/`check`/`suite`/`self-check`.
- **`tools/verify/`**: `parity.py` gates `landnav-verify` vs official `landnav-maps`;
  see `tools/verify/README.md`.
- **`tools/map-run/`**: `run_map.py --slug <slug> --kit <path>` runs Blood geodetic helpers +
  six terrain modes vs fresh terrio on one area's DEM (optional projected viewshed), writes
  `report.json`/`report.md`; never writes to `landnav-maps`. Acceptance check for the next
  map run. `three_way.py` compares legacy Python, pure Rust and Blood/RustGIS build command
  streams, saved projects, official verify-pipeline, timings and optional rendered PNGs in
  scratch dirs (requires `rustgis-cli`; manual, not in `verify_all.sh`).
- **`tools/county-map/`**: `plan_county.py` plans and validates county-sized sheets for the Blood
  `county` profile (pure-Python WGS 84/UTM math, half-km frame alignment, coverage margin, prep
  bbox, corner DMS/MGRS/convergence/G-M checks, safe DPI for the RustGIS 8192 px frame limit,
  rendered PNG blank-column/row check; Pillow required for PNG validation). `write-config` queries
  BGS WMM at an explicit `--date`; atlas planning is planning-only. Tests:
  `python3 -m unittest discover -s tools/county-map -p 'test_*.py' -v` (5 tests; the Choctaw
  regression case is skipped when the adjacent personal fixture is absent). Manual, not in
  `verify_all.sh`.
- **`tools/parity/`**: geodetic fixtures/harness (`run_parity.js` 4,372 checks, `stress.js`,
  `accuracy_proj.js` PROJ 9.9.1, `declination_svg.js` 35/35, `build_commands.py`, `refresh.sh`)
  plus `tools/verify_all.sh` maps gates (`contours.py`, `osm.py`, `prep.py`, `analyses.py`,
  `exports.py`, `qa.py`, `geo_declination.py`, `materialize.py`, `arcgis.py`, `census.py`,
  `live_prep.py`, `crs_datum.py`, `crs_raster.py`, shared `parity_common.py`); all read-only on `landnav-maps` and skip
  cleanly when their checkout/official oracle is absent. Optional on-demand
  `live_dem.py` (`--live`/`LANDNAV_LIVE=1`) validates a real USGS 3DEP tile and skips by
  default; it is not wired into `verify_all.sh`/CI.
- **`bench/`**: `full.js` four-backend geodetic matrix (`results.json`; historical artifact
  sizes predate WMM/SVG — current WASM is 185,525 B); `map_pipeline.py` +
  `map_pipeline_results.json` are the clean full-pipeline benchmark (declination -> prep ->
  build -> 300 DPI render) comparing legacy Python, canonical Rust and Blood on
  `rapa_nui` from raw source caches (6 rotated trials; all outputs equivalent).

## Documentation

- Index: `docs/README.md`; architecture: `docs/ARCHITECTURE.md`; CLI: `docs/CLI.md`;
  parity/testing: `docs/PARITY.md`; development: `docs/DEVELOPMENT.md`; assets:
  `docs/ASSETS.md`; subsystem pages `GEODETIC.md`, `RASTER.md`, `TERRAIN.md`,
  `OSM_VECTOR.md`, `EXPORT.md`, `QA.md`, `PREP.md`, `BUILD_COMMANDS.md`, `VERIFY.md`, `BLOOD_GIS_PLAN.md`,
  `WASM_SPIKE.md`, `INTEGRATION_PLAN.md`.
- Every package has a README (purpose, API/types, CLI, boundary, tests, parity, limits).
- Assets in `assets/` (banner/logo/social-preview) are documented in `docs/ASSETS.md` and
  referenced from the root README.
- Relative-link check: `python3 tools/check_docs_links.py`.
- Rebuild/verify docs when changing commands, tests, sizes or parity values.

## Parity status

- Terrain CLI + WASM parity: **45/45** `tools/terrio-parity` cases pass (strict mode exits
  0); `aspect_f32` makes all 10 aspect fixtures bit-identical; 4 viewshed cases incl.
  `--md 120` crop; Byte exact, Float32 abs 1e-3/rel 1e-5.
- `landnav-geo`: **51 tests** and **4,372/4,372** judged Rust/JS/`mgrs-convert` parity checks
  pass; stress harness, PROJ accuracy (40 centers: conv 5.155e-10°, fwd 4.773e-9 m, inv
  5.400e-13°) and 35/35 declination SVG parity pass; `adapters/landnav-geo-wasm/landnav_geo.wasm`
  is 185,525 bytes,
  28 `lg_*` exports, 0 imports.
- Build parity: 36/36 fixtures byte-exact; 40/40 configs match official.
- Verify parity: audit 36/36 (788 rows equal), commands/summarize/portabilize/fixture 36/36.
- Contours/OSM/prep/analyses/exports: committed `tools/parity/contours.py` (72/72 current-config
  GPKGs with R-tree extension/shadow tables/triggers/tree/bounds/bbox validation),
  `tools/parity/osm.py` (244/244 caches, 388/388 layers: 382 byte-exact + 6 semantic
  ≤1e-12°/max 1.42e-14°), `tools/parity/prep.py` (dem_source 40/40 + staged prep incl. USGS
  `dem_nad83.tif` + XML replay + CLI boundaries), `tools/parity/analyses.py` (fresh official Rust
  stone hydro/terrain/viewshed and rapa/stone science), `tools/parity/exports.py` (34/34 science,
  geolibre, field packs) and `tools/parity/qa.py` (40/40 provenance, catalog repo/temp repos,
  34/34 fresh QA and 34/34 committed QA) all pass.
- Audit/data/live gates: `tools/parity/geo_declination.py` (40/40 audit byte-exact, 35/35 SVG
  byte-exact + 35/35 PNG pixel-identical to fresh official, 20 of 35 committed PNGs stale),
  `tools/parity/materialize.py` (4 areas exact GeoJSON/DEM bytes + contour GPKG rows/blobs/R-tree),
  `tools/parity/arcgis.py` (11 local mock-server checks), `tools/parity/census.py` (145 CONUS
  features/order/properties exact, coordinates max 8.53e-14° ≤ 1e-12°, download-free cache
  reuse, synthetic HIMOI regional Albers probe) and `tools/parity/live_prep.py` (8 deterministic
  mock-HTTP OSM checks) all pass. Development validation covered all six Census regional
  Albers WKT1 grids with official vs Blood max coordinate diff ≤1.14e-13°. Real
  Copernicus/SRTM raw downloads were verified pixel-exact for Mount Everest, Monte Capanne
  and Rapa Nui; the real USGS 3DEP historical `n38w084` tile (454,604,429 B, 10812×10812
  Float32 LZW+predictor-3 COG) was verified end-to-end (0/4,665,600 diffs on
  `dem_nad83`/`dem_wgs84`/`dem_ft` vs committed + fresh official; `dem_source.json`
  byte-exact for `usgs_auto`; legacy 5.2 s / 1.38 GiB RSS, auto 7.4 s / 3.09 GiB RSS; live
  host-`curl` path validated through localhost). Output GeoTIFF blocking matches official
  `dem.rs` (8 KiB) and terrio default (64 KiB) budgets; direct 455 MB single-stream fetch hit
  the 300 s curl timeout at ~1.3 MB/s; raw tiles remain uncommitted and `tools/parity/live_dem.py`
  validates on demand (skips by default).
- Workspace: `blood check`, `blood test .` (**294/294**), all package lints, native CLI +
  both WASM builds, strict demo smoke, CLI/WASM terrio parity and
  `tools/verify_all.sh` pass end to end on this environment (including optional maps gates;
  full default run ~4 minutes local (231 s measured); `LANDNAV_VERIFY_SKIP_SLOW=1` skips QA parity and the
  field-pack export section).
- `landnav-maps` integration remains unapplied and approval-gated; it is the canonical
  oracle for parity work.
