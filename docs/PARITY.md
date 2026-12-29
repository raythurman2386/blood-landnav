# Parity, testing and benchmarks

This page records how the workspace is validated, the exact evidence currently in the tree,
and the honest differences/limits behind the parity numbers. See
[`tools/terrio-parity/README.md`](../tools/terrio-parity/README.md),
[`tools/verify/README.md`](../tools/verify/README.md),
[`tools/map-run/README.md`](../tools/map-run/README.md),
[`tools/parity/README.md`](../tools/parity/README.md) and [`bench/README.md`](../bench/README.md) for the
harness details.

## Test suite

`blood test .` at the workspace root currently reports **294** tests passed, 0 failed. Breakdown
by workspace member/package:

| Package | Test files | Count |
|---|---|---:|
| `landnav-geo` | `landnav_geo_tests`, `geomag_tests`, `parity_tests`, `property_tests`, `datum_tests` | 51 |
| `landnav-raster` | `landnav_raster_tests`, `prep_tests`, `property_tests`, `mask_tests`, `datum_raster_tests` | 39 |
| `landnav-terrain` | `dem_tests`, `dem_property_tests`, `science_tests`, `warp_tests`, `mask_tests` | 28 |
| `landnav-viewshed` | `viewshed_tests`, `viewshed_parity_tests`, `mask_tests` | 16 |
| `landnav-build` | `landnav_build_tests` | 11 |
| `landnav-vector` | `contour_tests`, `polygonize_tests`, `gpkg_tests` | 24 |
| `landnav-osm` | `landnav_osm_tests` | 12 |
| `landnav-hydro` | `landnav_hydro_tests`, `mask_tests` | 11 |
| `landnav-analysis` | `analysis_tests`, `mask_tests` | 9 |
| `landnav-prep` | `landnav_prep_tests`, `mask_tests` | 7 |
| `landnav-export` | `landnav_export_tests` | 9 |
| `landnav-qa` | `landnav_qa_tests` | 10 |
| `landnav-verify` | `landnav_verify_tests` | 12 |
| `landnav-ingest` | `landnav_ingest_tests` | 7 |
| `blood-gis` | `blood_gis_tests` | 11 |
| `landnav-kit` | `kit_tests`, `prep_tests`, `osm_cli_tests`, `prepare_cli_tests`, `data_cli_tests`, `geo_audit_tests` | 33 |
| `landnav-kit-wasm` | `landnav_kit_wasm_tests` | 4 |
| **Total** | | **294** |

Blood may execute a subset fresh and report the rest cached depending on the store; the
reported pass count is 294/294. Lints for all 19 package names (including `landnav-geo.wasm`,
`landnav-prep`, `landnav-export`, `landnav-qa`, `landnav-ingest` and `blood-gis`) report 0 findings.
`blood check` is clean; both CI and `tools/verify_all.sh` lint all 19 targets.

## Validation gates

| Gate | Command | Current result / evidence |
|---|---|---|
| Workspace check/tests | `blood check`; `blood test .` | clean; 294/294 pass |
| Package lints | `blood lint <19 package names>` | 0 findings; both CI and `tools/verify_all.sh` lint all 19 targets |
| Native/WASM builds | see [`DEVELOPMENT.md`](DEVELOPMENT.md) | CLI builds; `adapters/landnav-geo-wasm/landnav_geo.wasm` 185,525 B, 28 `lg_*` exports, 0 imports; `demo/landnav_kit.wasm` 307,097 B, 10 `lk_*` exports, 0 imports |
| Terrio CLI parity | `python3 tools/terrio-parity/compare.py run --cmd "<kit> {subcommand} {args} {input} {output}" ...` | **45/45** cases pass; 7 inputs; includes 4 viewshed cases (`--md 120` crop), 10 aspect fixtures bit-identical |
| WASM demo smoke/parity | `node demo/smoke.js --strict` | **45/45** cases pass; glue checks (`info`/`parseTiff`, `-1`, `-2`) pass |
| Geodetic parity | `node tools/parity/run_parity.js` | **4,372/4,372** judged checks (0 failures) |
| PROJ accuracy | `node tools/parity/accuracy_proj.js` | on 40 sheet centres vs PROJ 9.9.1 `cs2cs`: convergence max 5.155e-10°, UTM fwd max 4.773e-9 m, inverse max 5.400e-13° (skips if `cs2cs` unavailable) |
| CRS datum-grid cross-check | `python3 tools/parity/crs_datum.py --kit <kit> [--skip-real\|--fetch-real]` | synthetic BE/LE/nested NTv2 + GTX forward/inverse vs PROJ 9.9.1 `cct` (tolerances 2e-9°, 2e-4 m): **40/40**; with `--fetch-real` (or local `--grid-dir`) six pinned published PROJ test grids (ntv2_0, BETA2007, ntf_r93, egm96_15, big/little test HGRID) × 9 interior points × fwd/inv: **148/148** total, real max ~3e-8° / ~2e-9 m; skips if kit or `cct` absent |
| CRS raster/prep integration | `python3 tools/parity/crs_raster.py --kit <kit>` | **17/17**: synthetic NTv2 `warp-nad83`/`warp-utm` frame shift + provenance (PROJ `cct` and GDAL `COMPOUNDCRS` optional), GTX `vertical-convert` forward/inverse values + metadata + missing-grid refusal, `prep --only dem` horizontal grid + NAVD88->ellipsoidal conversion metadata and 8/8 cells matching `100 + N` within 3 mm |
| Declination SVG parity | `node tools/parity/declination_svg.js` | **35/35** SVG files exact (skips if `landnav-maps` checkout absent) |
| Build command fixtures | `python3 tools/parity/build_commands.py --kit <kit> --root <maps>` | **36/36** `*_commands.txt` byte-exact; with `--all-configs` **40/40** configs match official binary |
| Project verify parity | `python3 tools/verify/parity.py --kit <kit>` | audit 36/36 (788 rows equal + extra raster row each), commands 36/36, summarize 36/36, portabilize 36/36, fixture 36/36 |
| Geo audit + declination batch | `python3 tools/parity/geo_declination.py --kit <kit> --landnav-maps <maps>` | **40/40** geo audit byte/exit-exact (240 rows), single-sheet `--json`, unknown-slug error; declination **35/35** SVG committed byte-exact, **35/35** PNG AE=0 vs fresh official (20/35 committed PNGs stale, reported separately), `--area` dedupe/skip/errors |
| Materialize parity | `python3 tools/parity/materialize.py --kit <kit> --landnav-maps <maps>` | 4 areas (`devils_tower`, `devils_tower_sheet`, `rapa_nui`, `stone_mountain`): exit/stdout/file set exact, DEM+GeoJSON bytes exact, contour GPKG schema/rows/geometry blobs exact, R-tree extension/shadow tables/triggers/tree/bounds/bbox queries validated, fixed timestamp ignored, LFS and missing-DEM errors |
| ArcGIS fetch parity | `python3 tools/parity/arcgis.py --kit <kit> --landnav-maps <maps>` | local mock server **11/11**: single page, 2500-feature 3-page alternating pagination, duplicate offset, error object, non-JSON, missing features, HTTP 500, empty, 100-page truncation, URL/zero-bbox; exit/stdout/error/file and request query strings exact |
| Census grid parity | `python3 tools/parity/census.py --kit <kit> --landnav-maps <maps>` | cached `stone_mountain_thematic_prototype`: **145** features/order/properties/key order/geometry structure exact, **1450** coordinates max diff **8.53e-14° <= 1e-12°**, symlink cache reuse byte-identical and download-free; fixture-free synthetic HIMOI regional Albers WKT probe **1** cell at Hilo (7 checks total) |
| Live prep OSM parity | `python3 tools/parity/live_prep.py --kit <kit> --landnav-maps <maps>` | local mock HTTP **8/8**: core API retry/split/cache rerun, Overpass fallback/retry/split/dedupe/offline replay, Overpass+core fallback, hard-failure/remark errors; no live network |
| Live USGS DEM validation (optional) | `LANDNAV_LIVE=1 python3 tools/parity/live_dem.py --kit <kit> --landnav-maps <maps>` | skips by default/offline (`SKIP`, exit 0); `--live` downloads real historical `n38w084` tile (454,604,429 B, MD5 verified), runs `prep --only dem`, and checks `dem_nad83`/`dem_wgs84`/`dem_ft` 0 diffs vs committed `slade`; not wired into `verify_all.sh`/CI |
| Map-run acceptance | `python3 tools/map-run/run_map.py --slug <slug> --kit <kit> ...` | manual harness; preflight results below |
| Three-way map build | `python3 tools/map-run/three_way.py --kit <kit> --slugs ...` (or `--all --render`) | manual harness comparing legacy Python, pure Rust and Blood/RustGIS command streams/projects/timings/PNG output; needs `rustgis-cli`; not in `verify_all.sh`/CI. Latest 29-sheet run: [`bench/three_way_results.md`](../bench/three_way_results.md) — all exact/identical, build totals 207.53 s / 37.49 s / 31.27 s |
| RustGIS plugin smoke (optional) | `python3 plugins/rustgis/scripts/smoke.py --strict` | **15/15** with official `rustgis-cli` 0.11.0: manifest load, World Atlas `field-check`, official `stone_mountain` `.rgis` project field-check (12 layers, MGRS `16SGC6451944487`), GeoTIFF fixture inspect/contours/slope/aspect/hillshade/TPI/TRI/roughness, official `stone_mountain/dem_wgs84.tif` inspect (1546×1458), `.rgplugin` install+run, clean error envelopes; registry `scripts/build.py` manifest/module checks pass. Not in `verify_all.sh`/CI (needs `rustgis-cli` + optional `landnav-maps`) |
| Markdown docs links | see [`DEVELOPMENT.md`](DEVELOPMENT.md#documentation-link-check) | all relative links resolve |

Parity metrics recorded from development validation (not all have standalone `verify_all.sh`
gates because they need read-only `landnav-maps` data or precomputed expectations):

- Contours: 72/72 committed contour GeoPackages match feature/coordinate/geometry blobs
  exactly and validate R-tree extension rows, shadow tables, triggers, packed tree, feature
  bounds and 8 bbox queries each (640 query comparisons).
- OSM: 244/244 `os_*.json` cache files byte-exact; 382/388 committed GeoJSONs byte-exact,
  remaining six differ only by ≤2 ULP in Python-compensated averaged `sites` points.
- Hydrology vs fresh official Rust `stone_mountain`: flow_accum bit-exact, TWI 4 cells/ULP,
  HAND 1 cell/ULP, stats byte-exact, streams/basins properties/counts exact, coordinates
  ≤3e-14°.
- Analysis vs fresh official Rust: `stone_mountain` viewshed raster exact, terrain stats
  byte-exact, viewshed stats within 1e-12 abs / 1e-15 rel (0.0.26 correctly rounded trig vs
  Rust libm 1 ULP on observer coordinates), cliffs 77/77, depressions 257/257, coordinates
  ≤2.8e-14°; science
  `rapa_nui` exact, `stone_mountain` ≤227 cells/ULP.
- Export (`landnav-export`): 9 pure tests cover Python-style formatting/u64 JSON, provenance
  registry resolution, deterministic ZIP structure/member content/reader, science-pack
  README, GeoLibre 0.2.0 build/validation and field-pack path/manifest/checksum/rewrite/
  README; host CLI parser tests. Committed gate: `tools/parity/exports.py` (34/34 each of
  science-pack, geolibre and field-pack; raw DEFLATE container bytes differ by design).
- QA (`landnav-qa`): 10 pure tests cover JSON/Python constants, registry validation,
  provenance/families/optional/derived/gate, check-all semantics, catalog build/invariants/
  fast scanner/LFS/fallback, GeoJSON invalid geometry counts, QA names/fail-vs-warn and
  TIFF/report helpers. Committed gate: `tools/parity/qa.py` (provenance 40/40 byte-exact,
  check-all/summary, catalog repo+temp repos, OSM QA 34/34 fresh and 34/34 committed,
  `--strict`/`--no-gdal` and synthetic invalid reports).
- Prep (`landnav-prep`): 5 pure tests cover prep options/contours/plan mask, stage filters +
  standalone analysis defaults, invalid prep field errors, offline DEM sea/source plan and a
  tiny hydro warp+compute case; host `prep` parser/flag tests in `kit_tests`/`prep_tests`.
  Committed gates: `tools/parity/prep.py`, `tools/parity/osm.py`, `tools/parity/contours.py`,
  `tools/parity/analyses.py` and `tools/parity/live_prep.py`.
- Ingest/data CLI (`landnav-ingest` + `landnav-kit`): 7 pure tests cover materialize/GPKG
  writing with R-tree validation, ArcGIS pagination, Census parsing/reprojection/overlap,
  all six 2026 regional Albers WKT1 definitions (GRS80 parameter/ellipsoid preservation,
  forward/inverse oracle, non-Albers refusal) and a synthetic HIMOI regional GPKG
  reprojection, read-only SQLite GPKG reader and JSON helpers; host parser tests cover
  `materialize`/`fetch-arcgis`/`census-grid` and `geo audit`. Committed gates:
  `tools/parity/materialize.py`, `tools/parity/arcgis.py`, `tools/parity/census.py`,
  `tools/parity/geo_declination.py`.
- Census regional validation (development, scratch root/cache with read-only regional
  GPKG+ACLF downloads; regional fixtures not committed): all six SRS 100000 WKT1 grids
  parse in Blood with GRS80 (`a=6378137`, `1/f=298.257222101`) and region-specific Albers
  parameters; official vs Blood exit/stdout exact, feature count/order/IDs, properties and
  key order, geometry structure exact, all coordinates within **1.14e-13°** (`<= 1e-12°`):
  AS (`EPSG:32702`, bbox `[-170.75,-14.33,-170.65,-14.23]`) 142 features/1420 coords max
  7.11e-14°; GUCNMI (`EPSG:32655`, `[144.70,13.43,144.80,13.53]`) 142/1420 max 6.57e-14°;
  HIMOI (`EPSG:32605`, `[-155.14,19.67,-155.04,19.77]`) 143/1430 max 9.59e-14°; PRUSVI
  (`EPSG:32620`, `[-64.98,18.29,-64.88,18.39]`) 132/1320 max 5.68e-14°; AK (`EPSG:32606`,
  `[-149.95,61.17,-149.85,61.27]`) 91/910 max 1.14e-13°; CONUS
  (`stone_mountain_thematic_prototype`, `EPSG:32616`, `[-84.214,33.74,-84.071,33.875]`)
  145/1450 max 8.53e-14°. Regions cached locally reused without download/extract; zip
  extraction verified from a zip-only AS cache. `tools/parity/census.py` keeps the cached CONUS
  gate and adds a fixture-free synthetic HIMOI regional Albers WKT check.
- DEM prep: feet 0 diff on `slade`/`fort_sill`; clamp-sea 0 diff on
  `monte_capanne`/`rapa_nui`; HGT 0 diff on five areas; `warp-nad83` 19/19 pixel-exact;
  `warp-utm` bilinear bit-identical to terrio/GDAL; offline `plan-dem` 11/11
  `dem_source.json` byte-exact. Output GeoTIFF `RowsPerStrip` matches official `dem.rs`
  (8 KiB budget) and terrio default (64 KiB analysis/terrain/hydro/science/feet budget);
  per-strip compressed stream bytes may differ from zlib/terrio while metadata/pixels and
  block layout match. Real USGS 3DEP historical `n38w084` tile (454,604,429 B,
  10812×10812 Float32 LZW+predictor-3 COG, 43×43 256×256 tiles) legacy prep:
  **0/4,665,600** pixel diffs and exact metadata for `dem_nad83.tif`/`dem_wgs84.tif`/
  `dem_ft.tif` vs committed `slade` and fresh official (5.2 s / 1.38 GiB RSS; live `curl`
  path 5.2 s with MD5-exact raw cache via localhost); `usgs_auto` (`kind="auto"`) offline:
  byte-identical rasters + `dem_source.json` 268 B byte-exact vs official (7.4 s / 3.09 GiB
  RSS), and 0/4,665,600 diffs vs official binary on the same tile; official live current
  tile took 48.5 s with metadata/plan exact but reprocessed elevation differences.
- Declination/audit: `geo audit` matches official human output byte/exit-exact on all 40
  configs (240 rows); `declination` matches all 35 committed SVGs byte-exact and all 35
  fresh official PNGs pixel-identically (AE=0). 20 of 35 committed PNGs are stale vs fresh
  generation and are reported separately. `landnav-maps` raw DEM/OSM live paths are
  exercised by deterministic mock HTTP in `tools/parity/live_prep.py`; raw Copernicus/SRTM/USGS
  tile fixtures are not committed, so they are not in the default gate. Real USGS 3DEP tile
  validation is reproducible on demand with `tools/parity/live_dem.py --live` (skipped by default;
  never runs in CI/`verify_all.sh`).

## Tolerances and expected differences

- Terrio parity (`tools/terrio-parity/compare.py`): metadata exact except `geo_transform`
  abs tol 1e-9; Byte/Int outputs exact (0/0); Float32 abs 1e-3 + rel 1e-5; Float64 abs 1e-6 +
  rel 1e-9. `compare.py run` strict exits 0.
- Map-run: default Byte hillshade tolerance is ±1 LSB (`--byte-abs 1`, used for
  `stone_mountain` where 287/2,254,068 cells differ by 1; pass `--byte-abs 0` for strict
  exactness). Float32 comparison uses the compare.py Float32 tolerance. `rapa_nui` six modes
  are exact (0 mismatches across 173,489 cells); `stone_mountain` aspect/TRI/roughness exact,
  slope/TPI within Float32 tolerance.
- Geodetic: 4,372/4,372 checks pass with explicit per-group tolerances (sheet UTM 1 m,
  printed convergence 1e-4°, mgrs-convert edges 1e-5 m / 1e-8°, JS helpers 1e-4 m / 1e-7° /
  1e-3 m²). Known expected differences: MGRS p11 boundary ±1 µm last digit on ~9/20,051
  20k-stress points due to sub-2 nm pure-math vs libm math; near-antipodal haversine /
  huge polygon relative tolerances; `gobekli`/`gobekli_adventure` config G-M 5.9 vs
  decl−conv 5.85 rounding (audit allows 0.06°); PROJ accuracy above.
- OSM six GeoJSONs: ≤2 ULP in averaged `sites` points (Python float compensation order).
- Census-grid GeoJSON: feature/order/key order/properties/geometry structure exact;
  coordinates abs tolerance **1e-12°** (measured max 8.53e-14° on 1450 CONUS coordinates;
  all six regional validation runs max ≤1.14e-13°).
- Materialize/GeoPackage: feature schema/rows/geometry blobs exact; R-tree extension row,
  shadow tables, triggers, packed-tree validity, feature bounds and spatial bbox queries
  validated against official. The writer's fixed deterministic
  `gpkg_contents.last_change` timestamp (`2026-01-01T00:00:00.000Z`) is ignored because
  official uses the current time; R-tree node clustering/numbering and container bytes
  differ while schema, rows, blobs, feature bounds and bbox query results match.
  Declination PNGs are compared pixel-exact (ImageMagick AE=0); committed stale PNGs are
  informational only because fresh official + Blood outputs agree.
- Output GeoTIFFs: metadata/transform/EPSG/nodata and decoded pixels exact; `RowsPerStrip`
  and strip-array/blocking layout match official GDAL/terrio rules, while per-strip
  compressed stream bytes and total file size can differ due to encoder implementation.
- Build config validation: only valid command streams and typed pure-validation tests are
  parity-pinned. Non-dry-run `landnav-kit build` saves via external `rustgis-cli` and
  portabilizes with `landnav-verify`; that host save path is not part of the default parity
  gates (three-way/manual harnesses cover it).

## CI vs `tools/verify_all.sh`

`.github/workflows/ci.yml` (Ubuntu, pinned Blood 0.0.26, Clang/lld, no `landnav-maps`
checkout) runs:

1. `blood pkg fetch`, `blood check`, `blood test .`
2. lints for all 19 package names (`landnav-geo`, `landnav-geo.wasm`, `landnav-raster`,
   `landnav-terrain`, `landnav-viewshed`, `landnav-build`, `landnav-vector`, `landnav-osm`,
   `landnav-hydro`, `landnav-analysis`, `landnav-verify`, `landnav-export`, `landnav-qa`,
   `landnav-prep`, `landnav-ingest`, `blood-gis`, `landnav_kit`, `landnav-kit-wasm`)
3. builds `adapters/landnav-geo-wasm/landnav_geo.wasm`, `demo/landnav_kit.wasm` (to `demo/`), and `landnav-kit` CLI
4. native CLI terrio parity (`compare.py run`)
5. `node tools/parity/run_parity.js`
6. `python3 tools/parity/crs_datum.py --kit <kit> --skip-real` and
   `python3 tools/parity/crs_raster.py --kit <kit>`
7. `node demo/smoke.js --strict`

`tools/verify_all.sh` adds local-only gates when
`/mnt/development/landnav-maps/areas` exists (override with `LANDNAV_MAPS_ROOT`):
`tools/parity/build_commands.py` (36 fixtures), `tools/verify/parity.py`, and the read-only
`tools/parity/{contours,osm,prep,analyses,geo_declination,materialize,arcgis,census,live_prep,exports,qa}.py`
gates (the last two include the slow QA + field-pack sections skipped by
`LANDNAV_VERIFY_SKIP_SLOW=1`); it also runs `node tools/parity/accuracy_proj.js`,
`node tools/parity/declination_svg.js`, `python3 tools/parity/crs_datum.py --skip-real` and
`python3 tools/parity/crs_raster.py` (external oracles skip cleanly when absent), builds into
`$LANDNAV_VERIFY_TMP` instead of the tree, lints all 19 targets as
above, and does not pass `--all-configs` to build parity. Neither CI nor `verify_all` runs
the manual `tools/map-run` acceptance harness or the `bench/*` drivers.

## Benchmarks

- Geodetic 4-backend matrix (`bench/full.js`, `bench/results.json`, full table in
  [`bench/README.md`](../bench/README.md)): representative numbers are in
  [`GEODETIC.md`](GEODETIC.md#benchmark). The `bench/results.json` artifact sizes (e.g. WASM
  114,620 B) were recorded before WMM/declination-SVG were added; the current
  `adapters/landnav-geo-wasm/landnav_geo.wasm` is 185,525 B (see `GEODETIC.md`).
- Clean full-pipeline comparison (`bench/map_pipeline.py`, `bench/map_pipeline_results.json`):
  `declination -> prep -> build -> 300 DPI render` from raw source caches on `rapa_nui`
  (27 files, 42.1 MB), 1 discarded warm-up + 6 rotated trials, fresh isolated checkout per
  pipeline per trial, no network. Medians: legacy Python 13.910 s, canonical Rust 8.655 s,
  Blood 8.661 s (Python/Rust and Python/Blood 1.61x; Rust/Blood 0.999x). Prep dominates
  (~7.7 s each); build is Python 5.21 s vs Rust 0.258 s / Blood 0.244 s. All 6/6 trials
  passed equivalence checks (declination SVG/PNG pixel content, identical prepared vector
  caches, all 119 normalized commands vs golden fixture, project semantics/bytes, final PNG
  byte-identical to `landnav-maps/maps/rapa_nui_full.png`, and `verify-pipeline` audits).
  Full stage tables, RSS/CPU and caveats are in [`bench/README.md`](../bench/README.md).
- Benchmarks are machine/Node-version dependent; reproduce with the drivers rather than
  treating numbers as guarantees.
