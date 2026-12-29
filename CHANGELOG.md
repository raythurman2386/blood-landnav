# Changelog

All notable changes to the Blood LandNav Field Kit workspace are recorded here. The workspace
packages remain at version `0.1.0`; no release has been tagged. Entries below summarize the
current working tree by area.

## Unreleased

### Blood 0.0.26 toolchain and monorepo layout

- Upgraded the pinned Blood toolchain and `verify` lock dependency from 0.0.19 to
  **0.0.26** across CI, workspace `package.lock`/package locks, docs and the vendored
  Studio UI/image/color/gpu/motion subset. Migrated `std.bytes.Writer` to `Vec<u8>`
  (`landnav-raster/tiff_write.blood`), cloned the R-tree node blob under 0.0.26 view
  rules (`landnav-vector/rtree.blood`), and updated Studio to `motion.TAU`. Rebuilt
  committed WASM artifacts (`landnav_geo.wasm` 185,525 B, `demo/landnav_kit.wasm`
  307,097 B); all 294 tests, lints and parity outputs are unchanged.
- Refactored repository layout without changing package names, CLI commands, plugin
  IDs, ABI symbols or algorithms: root `landnav-geo` moved to `packages/landnav-geo`,
  WASM adapters moved to `adapters/landnav-geo-wasm` and `adapters/landnav-kit-wasm`,
  parity tooling moved to `tools/parity`, and plugin/app/benchmark/demo ownership was
  kept explicit. CI, `tools/verify_all.sh`, parity scripts, tests and docs paths updated.

### Buffered hydro prep and optional hydro intermediate rasters

- `landnav-build` accepts optional `relief.transparency` (`0..100`, Blood extension;
  default 100 preserves official no-hillshade streams) and validates its range, allowing
  personal/custom sheets to show the existing `shadedRelief` DEM hillshade; county
  validation accepts the resulting expected `hillshade off` verify failure when configured.
- `landnav-analysis.warp_dem_for_analysis_buffered` expands the map-frame warp by a rounded
  whole-pixel buffer (`WarpedDem.buffer_px`); `landnav-prep.prepare_hydro` supports Blood
  `prep.hydro.buffer_km` (default 0; requires a prepared DEM covering the margin), warps and
  computes on the buffered grid, crops hydro rasters back to the map frame, clips streams and
  basins to the frame, and records `buffer_km`/`frame_cols`/`frame_rows` in
  `hydro_stats.json`. `buffer_km: 0` keeps exact official parity.
- `landnav-hydro` adds optional intermediate raster builders and outputs:
  `hydro_filled.tif` (Float32 conditioned DEM), `hydro_fdir.tif` (UInt8 ESRI D8 codes),
  `hydro_stream_order.tif` (UInt8 Strahler order), and `hydro_basin_label.tif` (Int32
  watershed ids), exposed via `prep.hydro.intermediates: true` and
  `landnav-kit hydro --intermediates`.
- `landnav-build` config validation accepts the Blood `prep.hydro` keys `buffer_km` and
  `intermediates`; docs cover threshold/buffer guidance using `stone_mountain` as the
  parity reference. Workspace remains 249 tests.

### County sheet profile, county planner and full-pipeline benchmark

- Added the Blood-only `county` sheet profile in `landnav-build`
  (`config.blood`, `defaults.blood`): requires positive `frame_size_km`
  `[width_km, height_km]`, derives page/frame/collar/corner positions and
  portrait/landscape orientation from `scale`, and is covered by the county geometry
  test (11 `landnav-build` tests; workspace 249). Canonical `landnav-maps` Python/Rust
  validation still accepts only `detail`/`full`.
- Added `tools/county-map/plan_county.py` + tests + README: pure-Python WGS 84 UTM
  planner/validator with half-km frame alignment, boundary coverage margins, prep bbox,
  corner DMS/MGRS/convergence/G-M checks, safe DPI for the RustGIS 8192-pixel map-frame
  limit, and a rendered-PNG blank-column/row check (requires Pillow; missing Pillow or
  `--dpi` now fails validation instead of skipping). `write-config` pins the BGS WMM
  query with `--date` (default January 1 of the current year) and supports `--zone`/`--south`.
- Rewrote `bench/map_pipeline.py` and refreshed `bench/map_pipeline_results.json` +
  `bench/README.md`: clean `declination -> prep -> build -> 300 DPI render` comparison
  of legacy Python, canonical Rust and Blood from raw `rapa_nui` source caches (27 files,
  42.1 MB, no network), 1 warm-up + 6 rotated trials, fresh isolated checkouts, GNU time
  RSS/CPU, deterministic `SOURCE_DATE_EPOCH`, and full output equivalence/audit checks.
  Medians: Python 13.910 s, Rust 8.655 s, Blood 8.661 s (1.61x speedup; build 5.21 s vs
  0.258 s / 0.244 s); all 6/6 trials equivalent, final PNG matches committed map.

### Data ingestion, audit, live prep and parity gates

- Added pure `landnav-ingest` (`caps: []`): `materialize.blood` (embedded project layers →
  compact GeoJSON + contour GeoPackage with exact rows/WKB blobs), `arcgis.blood` (query
  parameter order, response validation, duplicate-offset/truncation pagination state),
  `sqlite_reader.blood` (read-only SQLite 3 B-trees/overflow/rowid-alias columns + GPKG WKB
  and R-tree selection), `census.blood`/`census_geom.blood` (six-region selection, housing
  classes, ACLF parse/join, Albers WKT1 → WGS 84 UTM reprojection, rotated-cell overlap),
  `json.blood` (compact serde-style JSON/SHA-256); 7 tests. `landnav-export/zip.blood` adds
  a classic ZIP reader/extractor (stored/DEFLATE, CRC-32/size checks; 9 export tests).
- Added `landnav-kit materialize`, `fetch-arcgis` (host `curl`) and `census-grid` (cached
  CONUS GPKG/ACLF cache or download/extract via `curl`; output
  `<data-dir>/census_housing.geojson`), plus host parser/cache-reuse tests (`data_cli_tests`).
  Parity: materialize GeoJSON/DEM bytes and contour GPKG rows/blobs exact on 4 sheets;
  ArcGIS 11 mock-server cases exact (exit/stdout/errors/requests/output bytes); Census
  145 features/order/properties/geometry structure exact with coordinates within 8.53e-14°
  (tolerance ≤1e-12°), download-free cache reuse, and a fixture-free synthetic HIMOI
  regional Albers WKT probe. Development validation against official `landnav census-grid`
  covered all six 2026 regional Albers WKT1 grids (AS/GUCNMI/HIMOI/PRUSVI/AK/CONUS;
  max coordinate diff 1.14e-13°, exact structure/properties/stdout).
- Added `landnav-kit geo audit [slugs...] [--root DIR] [--json]` and batch `declination`
  (`[--root DIR] [--area SLUG ...] [--out DIR]`), with WMM location/date-dependent 1σ
  uncertainty (`geomag.blood` API + geomag test). Parity: 33/33 audit reports byte/exit-exact
  (198 rows) against official; 28/28 signed SVGs byte-exact and 28/28 PNGs pixel-identical
  (AE=0) to fresh official `magick` output (20 committed PNGs are stale vs current
  ImageMagick and reported separately).
- Live host-network preparation for `landnav-kit prep`: cache-first DEM acquisition for
  Copernicus GLO-30/90, Skadi SRTM `.hgt.gz`/`.hgt` and USGS 3DEP (fallback, HEAD checks,
  atomic downloads, source metadata), plus OSM Overpass/core-API fetch with retry, endpoint
  fallback, splitting, dedupe and exact cache naming (`http_host.blood`, `prep_run.blood`;
  host `curl` only). `landnav-raster` gains tiled/striped LZW + floating-point predictor-3
  TIFF decoding, GDAL-rounded mosaic geotransform snap/crop and writer `GTModelType`+EPSG
  GeoKeys. Real downloaded Copernicus (Mount Everest, Monte Capanne) and SRTM (Rapa Nui)
  inputs reproduce official `dem_wgs84.tif` pixels with 0 diffs and exact `dem_source.json`.
  Real USGS 3DEP historical `n38w084` tile (454,604,429 B, 10812×10812 Float32 LZW +
  predictor-3 COG) verified end-to-end in scratch: legacy `prep --only dem` writes
  `dem_nad83`/`dem_wgs84`/`dem_ft` with **0/4,665,600 diffs** and exact metadata vs committed
  + fresh official (5.2 s / 1.38 GiB RSS; live `curl` path verified via localhost 5.2 s);
  `usgs_auto` (`kind="auto"`) offline byte-identical rasters + byte-exact `dem_source.json`
  (7.4 s / 3.09 GiB RSS) and 0/4,665,600 diffs vs official same-tile run. Fixed
  `mosaic_rasters` rejecting a full 10812² tile (cap 100M → `MAX_MOSAIC_CELLS = 500M`) and
  added official `dem_nad83.tif` intermediate output for USGS legacy/auto paths. Added
  optional `tools/parity/live_dem.py` (skips unless `--live`/`LANDNAV_LIVE=1`); USGS format stays
  covered offline by GDAL fixtures + synthetic tiled tile; OSM mock-HTTP covers
  retry/split/fallback/cache rerun/offline part replay (`tools/parity/live_prep.py`), and
  cached-XML rehydration stays 7/7 caches + 11/11 GeoJSON byte-exact.
- Committed reproducible read-only `landnav-maps` parity gates under `tools/parity/`:
  `contours.py`, `osm.py`, `prep.py`, `analyses.py`, `exports.py`, `qa.py`,
  `geo_declination.py`, `materialize.py`, `arcgis.py`, `census.py`, `live_prep.py` with
  shared `parity_common.py`. Wired into `tools/verify_all.sh` (all 17 lint targets inside
  the script); default full run ~4 minutes locally (231 s measured), `LANDNAV_VERIFY_SKIP_SLOW=1` skips QA parity
  and field-pack export. `tools/verify_all.sh` passes end to end with **248/248** tests.

### GeoPackage R-tree, TIFF blocking, Census regions and USGS validation

- Added pure GeoPackage R-tree support (`packages/landnav-vector/rtree.blood`): 1228-byte
  packed node blobs (max 51 cells, root nodeno 1, outward-rounded float32 bounds), `_rowid`/
  `_node`/`_parent` shadow tables, `gpkg_rtree_index` extension row, OGR feature-count
  triggers, seven official R-tree maintenance triggers and ten `gpkg_tile_matrix` constraint
  triggers in both contour and materialized GeoPackages. `sqlite.blood` gained
  `SqlSchemaEntry`/`write_sqlite_with_schema` and multi-page `sqlite_master`; vector tests
  21 → 24. Parity gates validate extension/shadow-table/trigger schema, packed-tree validity,
  feature bounds and 8 spatial bbox queries per layer (contours 528 comparisons, materialize
  64, prep staged 80); deterministic `last_change` timestamp and non-STR node clustering
  still differ from official container bytes.
- `landnav-build` now passes through optional RustGIS line-label placement tuning
  (`removeDuplicates`, `weight`, `clearance`, `overrun`, `minSize`, `lineOffset`) when a
  per-area `labels` spec opts in; default command streams and all 29 golden fixtures are
  unchanged. Used on the dense San Antonio urban sheet to label major roads once per
  corridor (with Local Roads drawn but unlabeled); documented in `docs/BUILD_COMMANDS.md`.
- `landnav-raster` writer now emits official multi-strip Adobe Deflate: `deflate_block_rows`
  (8 KiB `dem.rs::gdal_geotiff_options` budget for DEMs) and `terrio_deflate_block_rows`
  (64 KiB terrio default budget for analysis/terrain/hydro/science/feet outputs), whole-row
  strips with partial last strip and LONG `StripOffsets`/`StripByteCounts` arrays; GDAL
  block layout matches official while per-strip compressed stream bytes may differ. Fixed
  rotated `ModelTransformation` + PixelIsPoint read round-trip; raster tests 25 → 30.
- Census regional validation: all six exact SRS 100000 Albers WKT1 definitions (AS, GUCNMI,
  HIMOI, PRUSVI, AK, CONUS; GRS80 parameters) are pinned in pure tests with PROJ-verified
  forward/inverse values, non-Albers refusal and a synthetic HIMOI GPKG reprojection;
  `tools/parity/census.py` adds a fixture-free synthetic HIMOI regional Albers WKT check.

### Geodesy and declination (`landnav-geo`, `adapters/landnav-geo-wasm`)

- Pure-Blood WGS 84 ↔ UTM/UPS (Karney n^6), MGRS squares/references/parse/cell centers, DMS
  parse/format with rollover, grid convergence, G-M angle/mils, haversine/bearing/area/path
  length; 41 tests (behavior, shrinking properties, WMM/uncertainty, pinned parity suites)
  and 4,050 judged Rust/JS/`mgrs-convert` parity checks.
- Added WMM2020/WMM2025 declination (`geomag.blood`: calendar/ordinal evaluation, year spans,
  height 0, years 2020–2029) matching `world_magnetic_model 1.2025.0`.
- Added exact FM 3-25.26 declination diagram SVG generator (`declination_svg.blood`),
  `landnav-kit declination-svg`, `geo wmm`/`geo wmm-date`, and 28/28 SVG parity against
  `landnav-maps/scripts/declination_*.svg`; `proj_tmerc.blood` adds PROJ-compatible exact
  Transverse Mercator for analysis reprojection.
- `adapters/landnav-geo-wasm` adapter now exports 28 `lg_*` functions (including `lg_declination_svg`) in a
  185,525-byte, 0-import module with updated `adapters/landnav-geo-wasm/landnav_geo.js` glue; PROJ 9.9.1 accuracy
  check on 33 sheet centers passes (conv max 5.155e-10°, UTM fwd 4.773e-9 m, inverse
  5.400e-13°).
- Added `tools/parity/declination_svg.js` and `node tools/parity/accuracy_proj.js` / stress harness
  updates; randomized stress, four-backend benchmark and JS glue parity remain in `tools/parity/`
  and `bench/`.

### Raster and DEM preparation (`landnav-raster`)

- Pure raster model (`Raster`, `RasterData`, `GeoTransform`, `RasterError`, PixelIsPoint) and
  classic single-band GeoTIFF reader/writer: strips/tiles, little/big endian,
  uncompressed/DEFLATE/LZW, predictor 1/2/3 (floating-point byte-plane predictor 3),
  U8/U16/I16/U32/I32/F32/F64, nodata, GeoKeys/EPSG; multi-strip DEFLATE blocking matching
  official `dem.rs` 8 KiB and terrio default 64 KiB budgets; bounds-safe sampling; 30 tests
  including shrinking properties, GDAL-generated LZW/predictor-3 fixtures and multi-strip
  tag/array/round-trip coverage.
- DEM prep operations: `clamp_sea`, `write_feet`/`scale_linear`, `affine_values`,
  `raster_from_values`, `translate_projwin`, SRTM HGT/HGT.GZ reader (`hgt.blood`), offline
  DEM source planning + pretty `dem_source.json` (`dem_plan.blood`), VRT XML/in-memory mosaic
  helpers (`mosaic.blood`).
- GDAL 3.12-compatible warp/resampling (`warp.blood`): nearest/4-tap bilinear/window-scaled
  bilinear, row-chunked approximate transformer, geographic WGS 84/NAD83 → UTM, NAD83→WGS 84
  null/Hawaii Helmert and `GDALSuggestedWarpOutput2` grid selection.
- `landnav-kit` commands: `info`, `dump`, `clamp-sea`, `feet`, `translate-projwin`, `hgt`,
  `warp-utm`, `warp-nad83`, `plan-dem`; validated parity on feet/clamp/HGT/warp/planning.

### Terrain, viewshed, science, hydrology and analysis packs

- **`landnav-terrain`**: terrain metrics matching terrio 0.15.0/GDAL 3.12 `gdaldem`
  (hillshade, slope, aspect, TRI, TPI, roughness; Horn/Zevenbergen–Thorne, Riley/Wilson,
  edge/nodata/flat/percent/trigonometric/combined options; `aspect_f32`/`slope_f32`/`tri_f32`
  Float32 paths); official terrain-science pack (Horn hillshade with extrapolated edges,
  Zevenbergen–Thorne curvature, Weiss TPI r5, zero/epsilon Priority-Flood, D8 accumulation,
  SPI/CTI, fill depth, 8-connected depression components/stats, raster percentiles);
  `DemGrid` warp/resample; 25 tests.
- **`landnav-viewshed`**: NORMAL/DEM/GROUND single-observer and cumulative viewsheds using
  GDAL's Wang edge recurrence; max-distance output crop is host-side in the CLI/analysis;
  12 tests including embedded terrio CLI parity.
- **`landnav-analysis`**: pure official prep-output wiring on warped UTM frames: terrain
  slope/aspect/TRI + cliff polygons/stats, viewshed (all modes, configured/peak/center
  observer, crop mask, visible polygons/stats), six-raster science pack + depression polygons
  + stats, UTM↔WGS 84 reprojection; 7 tests.
- **`landnav-hydro`**: official hydrology prototype on projected DEMs: Priority-Flood/D8/
  accumulation, Strahler order, stream tracing, watershed labeling with sliver BFS merge,
  TWI/HAND, GeoJSON/stats outputs; 8 tests including embedded RichDEM reference invariants.
- **`landnav-kit`**: added `dem`, `viewshed` (all modes, `--md` crop, `--cc`, `--ov`),
  `prepare-terrain`, `prepare-viewshed`, `prepare-science`, `hydro` commands and pure modules
  (`transform.blood`, `report.blood`, `prep.blood`, `osm_cli.blood`, `verify_cli.blood`,
  `prepare_cli.blood`, `export_cli.blood`, `field_cli.blood`, `qa_cli.blood`,
  `prep_run.blood`, `args.blood`, `main.blood`); tests expanded to 26 across four host test
  files.
- Verified full-map parity via `tools/map-run/run_map.py` (read-only acceptance harness):
  `rapa_nui` geodetic 6/6 + six terrain modes exact (0/173,489 mismatches); `stone_mountain`
  geodetic 6/6, hillshade within 287/2,254,068 cells ±1 LSB default tolerance; projected
  UTM obstacle viewshed exact. Fresh-official prep/hydro/science parity results are recorded
  in `AGENTS.md`/package docs.

### Vector, OSM and build command stream

- **`landnav-vector`**: terrio/GDAL-compatible marching-squares contours (exact-level
  perturbation, nodata subdivision, saddle connectivity, merge/emission order), 4/8-connected
  polygonize, compact GeoJSON serializers, and a pure SQLite 3 writer/GeoPackage output for
  contour line layers; 21 tests; 58/58 committed contour GPKGs match feature/coordinate/
  geometry blobs exactly.
- **`landnav-osm`**: pure ordered JSON DOM + Python-compatible serializer, OSM XML parser,
  tile/URL/Overpass/core-API/fetch planning, XML merge and seven `os_*.json` cache builders,
  Overpass dedupe, military filter and GeoJSON vectorization; 12 tests; 195/195 caches and
  305/311 committed GeoJSONs byte-exact (remaining 6 ≤2 ULP averaged `sites` points).
- **`landnav-build`**: pure port of the `landnav-maps` build command stream (order-preserving
  JSON/Python `repr`/`json.dumps`, config/extends validation, defaults, cartography
  surround/grid/ticks/corners, `emit_project`/`emit_layout`, placeholder normalization);
  10 tests. `landnav-kit build <slug> --dry-run` emits normalized streams; 29/29 fixtures
  byte-exact and 33/33 area configs match the official binary.
- `landnav-kit` commands added: `contours`, `osm vectorize`, `osm import-cache`, `build`.

### Prep orchestration (`landnav-prep`)

- Added pure-Blood prep-stage planning (`packages/landnav-prep/prep.blood`): prep option
  parsing (bbox, units, contours/layers, DEM source/sea/legacy/tiles/fallback, OSM mode),
  `STAGES`/`StageMask`/`parse_only`, gated `PrepPlan`/`make_plan` resolution, offline DEM
  source plan helpers, and `prepare_hydro` (shared UTM warp + hydro outputs); 5 tests.
- Added `landnav-kit prep` host orchestration (`prep_run.blood`) for cache-first staged
  prep with live host DEM/OSM fallback: `dem` (cached HGT/GZ/NAD83/tiles/prepared DEM or
  live Copernicus/SRTM/USGS download, USGS `dem_nad83.tif` intermediate, sea clamp/keep,
  feet), `contours`, `osm` (cached XML/Overpass replay or live Overpass/core-API fetch +
  vectorize), `census` (cached `census_housing.geojson`; raw grid is separate
  `census-grid`), `hydro`, `terrain`, `viewshed`, `science`; options `--root`/`--config`/
  `--data-dir`/`--out-dir`/`--only`/
  `--science`/`--skip-existing`/`--force`/`--skip-osm`/`--in-place`; refuses implicit writes
  into `<root>/data`. Host tests expanded to 32 (see new data/audit sections above).

### Derivative export (`landnav-export`)

- Added pure-Blood ports of the `landnav-maps` derivative packagers: Python-compatible
  compact/pretty JSON and number/HTML/SHA-256/path helpers (`format.blood`), deterministic
  classic ZIP writer with fixed timestamps and DEFLATE (`zip.blood`), license-registry
  validation and DEM/layer provenance (`provenance.blood`), science-pack output catalog,
  preview selection and README/ZIP builder (`science_pack.blood`), GeoLibre format 0.2.0
  project builder/validator with inline GeoJSON, relief COG, styles, storymap, print layout
  and base-URL/path safety (`geolibre.blood`), and field-pack raster path rewriting,
  manifest/checksums/`README_FIELD.md` (`field_pack.blood`); 9 tests including ZIP
  reader/extractor roundtrip/CRC.
- `landnav-kit` commands: `export science-pack`, `export geolibre`, `export field-pack`
  (host orchestration in `export_cli.blood`/`field_cli.blood`; no Python/QGIS/PDF generation
  inside the binary; prepared inputs required); host tests expanded to 23.

### Provenance, catalog and QA (`landnav-qa`)

- Added pure-Blood ports of the `landnav-maps` delivery/QA stack: ordered JSON helpers
  (`json.blood`), embedded sources-registry snapshot (`registry_data.blood`), registry
  validation/provenance show/check-all/summary/publish gate (`provenance.blood`), schema-1
  sheet/delivery catalog with fast `.rgis` layer scanner, LFS pointer fallback and invariant
  checker (`catalog.blood`), pure SQLite GeoPackage metadata reader (`sqlite_gpkg.blood`) and
  GeoJSON/TIFF QA inspection with nine checks and schema-1 `osm_qa.json` reports
  (`qa.blood`); 10 tests.
- `landnav-kit` commands: `provenance show|check-all|summary`, `catalog [--json|--check]`,
  `qa <slug> [--out DIR] [--data-dir DIR] [--json] [--strict] [--root DIR] [--no-gdal]`
  (host wiring in `qa_cli.blood`); host tests expanded to 24.
- Parity (committed `tools/parity/qa.py`, official scripts read-only at runtime): provenance
  `show` 33/33 byte-exact, `check-all`/`summary` byte/exit exact, catalog JSON/summary/
  `--check` byte/exit exact on repo and partial/LFS/broken-registry temp repos, OSM QA 27/27
  fresh and 26/27 committed reports (committed `mount_everest` predates a config layer
  reduction; fresh official matches), plus missing-GDAL/empty-strict/synthetic paths.
  `blood-lint.json` allows the clone-heavy JValue DOM lint advice.

### Verification, summary and portabilize (`landnav-verify`)

- Host `landnav-kit build` without `--dry-run` now invokes `rustgis-cli run --cmd ... --save
  <project>` via the new `.Process` host capability and portabilizes the saved project in
  place through `landnav-verify`; `--dry-run` normalized command streams remain the parity
  path. `landnav-kit` caps are `[.Fs, .Stdio, .Env, .Process]`.

- Pure `.rgis` project audit (`verify.rs::audit` checks plus Python `raster overlay paths`),
  structural summary with image SHA-256, JSON equality/structural diff/truncation, unified
  fixture diff, path helpers, and `portabilize`/`strip_sources`; direct ordered JSON parser
  in `landnav-build/json.blood` (no `std.json.Value` intermediate copy).
- `landnav-kit` commands: `verify`, `summarize`, `portabilize`, `verify-pipeline`, `fixture`
  (batch/single audit, JSON output, command fixture gate/regeneration, structure diff).
- `tools/verify/parity.py` gates 29/29 audit (637 official rows identical + extra raster
  row), `verify-pipeline --commands` stdout parity, summarize equality, byte-idempotent
  portabilize, and byte-identical fixture writes. Largest project (131.7 MiB) parses in
  ~0.9–1.1 s; verify ~1.2 s, summarize ~1.6–1.7 s, portabilize ~1.8–2.0 s.
- 12 synthetic verify tests; host tests cover new CLI parsing.

### WASM adapter, demo and tools

- **`landnav-kit-wasm`**: `lk_*` C-ABI exports (`abi_version`, `terrain`, `hillshade`,
  `slope`, `aspect`, `tri`, `tpi`, `roughness`, `viewshed`, `info`; status codes -1..-5;
  flags/modes, geographic scale derivation, uncompressed GeoTIFF outputs); 4 tests;
  committed `demo/landnav_kit.wasm` 307,097 bytes, 0 imports.
- `demo/` offline browser Field Kit with two bundled samples, canvas rendering/legend,
  timing/size reporting, GeoTIFF download and `smoke.js` strict parity runner; 45/45 WASM
  terrio cases pass.
- `tools/terrio-parity/`: 7 deterministic inputs and 45 terrio 0.15.0 reference cases
  (metadata/JSON dumps/TIFFs, manifest/tolerances, stdlib TIFF reader/writer, comparison
  harness/self-check/regeneration).
- `tools/map-run/` acceptance harness and `tools/verify/` parity gate added;
  `tools/verify_all.sh` chains local validation (including optional maps-dependent build/
  project parity).

### Documentation and assets

- Rewrote top-level `README.md` with centered banner/logo, single package table (248
  tests), quick start (generic + local `/tmp/opencode` env), CLI overview, validation/parity
  evidence, capability limits and asset/license links.
- Added documentation index (`docs/README.md`) and subsystem pages: `ARCHITECTURE.md`,
  `RASTER.md`, `TERRAIN.md`, `OSM_VECTOR.md`, `EXPORT.md`, `QA.md`, `PREP.md`, `VERIFY.md`,
  `CLI.md`, `PARITY.md`, `DEVELOPMENT.md`, `ASSETS.md`; updated `GEODETIC.md`,
  `WASM_SPIKE.md`, `BUILD_COMMANDS.md`, `INTEGRATION_PLAN.md` for current
  sizes/commands/links.
- Added package READMEs for `landnav-raster`, `landnav-terrain`, `landnav-viewshed`,
  `landnav-vector`, `landnav-osm`, `landnav-analysis`, `landnav-prep`, `landnav-export`,
  `landnav-qa`, `landnav-kit-wasm`; updated existing `landnav-build`, `landnav-hydro`,
  `landnav-kit`, `landnav-verify`, `demo`, `parity`, `bench` and tool READMEs; added
  `tools/verify/README.md`.
- Added `tools/check_docs_links.py` (Python stdlib relative-link checker) and documented
  asset inventory/provenance in `docs/ASSETS.md`.
- Added banner, light/dark/icon logo PNG/SVG variants and social-preview SVG/PNG under
  `assets/` (commit `da9bd5e`; referenced from README/docs).
- Updated `AGENTS.md` (capability rules, exact checks, current 248-test counts, parity
  status, docs map) and this changelog.

### Verification summary (current tree)

- `blood check`, `blood test .` (**248/248**), all 17 package lints, native CLI + both WASM
  builds, 45/45 terrio CLI and WASM parity (strict), 4,050/4,050 geodetic checks, PROJ
  accuracy, 28/28 declination SVGs, 29/29 build fixtures (33/33 configs), 29/29 verify audit/
  summarize/portabilize/fixture parity, plus the committed `landnav-maps` gates
  (`tools/parity/contours.py`, `tools/parity/osm.py`, `tools/parity/prep.py`, `tools/parity/analyses.py`,
  `tools/parity/exports.py`, `tools/parity/qa.py`, `tools/parity/geo_declination.py`, `tools/parity/materialize.py`,
  `tools/parity/arcgis.py`, `tools/parity/census.py`, `tools/parity/live_prep.py`); `tools/verify_all.sh`
  passes end to end on this environment (~4 minutes, 231 s measured).

## 0.1.0

Initial Blood LandNav Field Kit workspace (terrio-compatible field subset): foundational
`landnav-geo`, `landnav-raster`, `landnav-terrain`, `landnav-viewshed`, native `landnav-kit`
host, `landnav-kit-wasm` adapter and offline `demo/`, plus the terrio parity fixtures,
geodetic parity and benchmark harnesses and map-run acceptance harness. Later capabilities above
are currently unreleased in the working tree.
