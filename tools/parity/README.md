# Parity harness

Part of the [LandNav Field Kit documentation](../../docs/README.md); overall gates and
tolerances in [`docs/PARITY.md`](../../docs/PARITY.md), geodetic conventions in
[`docs/GEODETIC.md`](../../docs/GEODETIC.md).

## Geodetic / build fixtures

- `extract_fixtures.py` — reads `/mnt/development/landnav-maps` (areas, `landnav geo`,
  `map-core.js`) and the Rust `oracle-rs` crate; writes `fixtures/{sheets,edge_cases,js_cases}.json`.
  `fixtures/` also holds the committed `sheets.json`, `edge_cases.json` and `js_cases.json`
  snapshots used by tests/parity without external checkouts.
- `oracle-rs/` — tiny Rust oracle using `mgrs-convert 0.1.0` and the `src/geo.rs` convergence
  recipe (`Cargo.lock` pinned).
- `extract_js_oracle.js` — evaluates `web/js/map-core.js` in a Node `vm` sandbox.
- `generate_blood_parity.py` — writes `packages/landnav-geo/parity_tests.blood` from the fixtures.
- `run_parity.js` — loads `adapters/landnav-geo-wasm/landnav_geo.wasm` through `adapters/landnav-geo-wasm/landnav_geo.js` and checks every
  fixture group with explicit tolerances; exits 1 on failure. Current result: **4,372/4,372**
  judged checks passed (0 failed).
- `stress.js` — deterministic randomized stress against the Rust oracle, map-core.js and
  compact-DMS/mils references; `--points/--segments/--polygons/--format/--zone-cases` scale it.
- `accuracy_proj.js` — optional independent PROJ `cs2cs` check of convergence, UTM forward
  and UTM inverse on all sheet centers; skips cleanly if `cs2cs` is unavailable.
- `crs_datum.py` — optional PROJ `cct` interoperability check for the pure NTv2/GTX engine
  (`landnav-kit geo datum`/`geo vertical`): synthetic big/little-endian NTv2, nested
  subgrids, GTX forward/inverse, plus any real `.gsb`/`.gtx` grids found under PROJ data
  dirs or `--grid-dir` (checked at 3×3 interior points). `--fetch-real` downloads six pinned
  published PROJ test-data grids (SHA-256 verified) and runs the full 148-comparison gate;
  `--skip-real` keeps the 40 synthetic comparisons. Skips cleanly if the kit binary or
  `cct` is absent (see [`docs/CRS_DATUM.md`](../../docs/CRS_DATUM.md)).
- `crs_raster.py` — host raster/prep integration gate: synthetic NTv2/GTX grids and
  GeoTIFF fixtures test `warp-nad83 --grid`/`warp-utm --grid` frame shift + provenance,
  `vertical-convert` forward/inverse values + metadata + missing-grid refusal, optional
  GDAL `COMPOUNDCRS` parsing, and `prep --only dem` horizontal grid + vertical conversion
  config/metadata (17 checks, stdlib Python, optional `cct`/`gdalinfo` oracles).
- `declination_svg.js` — compares the WASM `declinationSvg` output against
  `landnav-maps/scripts/declination_*.svg`; current result **35/35 exact**; skips cleanly if
  the `landnav-maps` checkout is absent (`--wasm`/`--landnav-maps` override paths).
- `build_commands.py` — `landnav-kit build` command-stream parity gate: 36/36 committed
  `*_commands.txt` fixtures byte-exact; `--all-configs` also compares 40/40 area configs
  against the official `landnav` binary (`--kit`, `--root`, `--via-env` options).
- `refresh.sh` — rebuild oracle, regenerate fixtures + `parity_tests.blood`, rebuild WASM,
  run parity.

The fixtures are committed snapshots so `node tools/parity/run_parity.js` and `blood test .` work
without a `landnav-maps` checkout or Rust toolchain.

## `landnav-maps` parity gates

These gates are Python 3 standard-library only, **read-only** on the
`--landnav-maps` checkout (default `LANDNAV_MAPS_ROOT` or
`/mnt/development/landnav-maps`) and write only under `--work` (freshly created and removed
at exit unless `--keep-work`). Each accepts `--kit` (built `landnav-kit`) and
`--landnav-maps` (alias `--root`) and prints `PASS`/`FAIL` check rows, exiting non-zero on a
real mismatch; a missing checkout or required official script/binary prints `SKIP:` and
exits 0.

- `parity_common.py` — shared argument/workdir/check/TIFF/GPKG/GeoJSON helpers, including
  `gpkg_rtree_compare` for R-tree schema/feature rows/geometry blobs,
  `gpkg_extensions`, trigger SQL, shadow tables, packed tree structure, feature bounds and
  8 bbox queries against official GeoPackages.
- `contours.py` — all configured contour GeoPackages via `landnav-kit contours`:
  **72/72** unique current-config committed GPKGs match schema/features/attributes/geometry
  blobs exactly and validate R-tree extension/shadow tables/triggers/tree/bounds/bbox
  queries (80 config outputs; 3 unreferenced legacy maps files reported).
- `osm.py` — all area caches/layers via `prep --only osm`: **244/244** `os_*.json` caches
  byte-exact; **388/388** GeoJSON layers exact (**382** byte-exact + **6** `sites.geojson`
  semantic within 1e-12°, max 1.42e-14°).
- `prep.py` — offline orchestration: `dem_source.json` for all 40 configs (**40/40** exact;
  14 generated, 26 legacy/absent); staged DEM/contours/OSM outputs exact for `rapa_nui`
  (21/21), `monte_capanne` (22/22), `slade` (21/21, incl. USGS `dem_nad83.tif`),
  `fort_sill` (21/21), and `stone_mountain` non-analysis stages (23/23); XML-only OSM replay for `rapa_nui`,
  `yosemite`, `table_mountain`, `niagara_escarpment` (`18/18` files each; yosemite emits two
  known sites files absent from committed data); missing cached DEM/OSM errors,
  `--skip-existing` preservation and `--skip-existing`+`--force` rejection.
- `analyses.py` — compares `prep --only hydro,terrain,viewshed` (`stone_mountain`) and
  `--only science` (`rapa_nui`/`stone_mountain`) against fresh outputs from the official
  `target/release/landnav` binary generated in temp dirs (skips cleanly if absent):
  `stone_mountain` hydro flow_accum exact / TWI 8 cells / HAND 2 cells, terrain
  aspect/slope/TRI 6/6/18 cells within Float32 tolerance, viewshed exact; `rapa_nui` science
  rasters exact; `stone_mountain` science within Float32 tolerance (TPI 227 cells); stats
  JSON keys exact with numeric tolerance 1e-12 abs / 1e-15 rel (viewshed observer coords
  differ by 1 ULP between Blood 0.0.26 correctly-rounded trig and Rust libm); GeoJSON
  properties/coords within 1e-12°.
- `exports.py` — `export science-pack` (**34/34** file trees/READMs byte-exact and ZIP
  members/content/structure exact); `export geolibre` (**34/34** byte-exact); `export
  field-pack` (**34/34** trees/manifest/checksums/README/rgis/geolibre byte-exact and ZIP
  member order/content/structure exact; raw DEFLATE container bytes differ by design).
  `--sections science,geolibre,field` selects a subset.
- `qa.py` — provenance `show` 40/40 byte-exact, `check-all`/`summary` byte/exit exact,
  kansas_city blocked, synthetic maxar show/check-all exact; catalog JSON/summary/`--check`
  byte/exit exact on the repo plus temp partial/LFS/broken-registry repos; OSM QA 34/34
  fresh official reports byte-exact, 34/34 committed reports exact, missing-GDAL path exact,
  `--strict` empty-data exit 1 without path leak,
  and synthetic invalid-geometry/zero-name reports exact.
- `geo_declination.py` — `geo audit --root MAPS` human report byte/exit-exact vs official
  `landnav geo` for all **40/40** configs (240 check rows), plus single-sheet `--json` and
  unknown-slug errors; batch `declination` **35/35** SVGs byte-exact vs committed
  `scripts/declination_*.svg`, **35/35** PNGs pixel-identical (ImageMagick AE=0) vs a fresh
  official run (20/35 committed PNGs are stale and reported separately as informational),
  and synthetic `--area` dedupe/skip/error edges.
- `materialize.py` — Blood vs official `landnav materialize` on `devils_tower`,
  `devils_tower_sheet`, `rapa_nui` and `stone_mountain`: exit/stdout/file set exact, DEM and
  GeoJSON bytes exact, contour GeoPackage schema/rows/geometry blobs exact and R-tree
  extension/shadow tables/triggers/tree/bounds/bbox queries validated (fixed deterministic
  `gpkg_contents.last_change` timestamp ignored; official uses current time), plus
  LFS-pointer and missing-DEM error paths.
- `arcgis.py` — local 127.0.0.1 mock ArcGIS server (Python stdlib; no external network):
  single-page, 2500-feature 3-page pagination with alternating `exceededTransferLimit`,
  duplicate-offset refusal, error object, non-JSON, missing `features`, HTTP 500, empty
  page, 100-page truncation, trailing-slash/zero-bbox query formatting; compares exit,
  stdout, normalized stderr, output bytes and every request path/query string.
- `census.py` — cached `stone_mountain_thematic_prototype` census grid (reads the 2.6 GB
  CONUS GeoPackage/ACLF cache in place, outputs to scratch `--data-dir`): fresh official vs
  Blood exit/stdout exact, **145** features/order, property and key order exact, geometry
  structure exact, **1450** coordinates max abs diff 8.53e-14° (**<= 1e-12° documented
  tolerance**); symlink-only cache reuse rerun is download-free and byte-identical. Also
  runs a fixture-free synthetic HIMOI GPKG/ACLF probe with the exact Hawaii regional Albers
  WKT1 definition, verifying non-CONUS regional reprojection offline (7 checks total).
- `live_prep.py` — deterministic mock-HTTP tests for `prep --only osm` using
  `LANDNAV_OSM_API_BASE`/`LANDNAV_OVERPASS_ENDPOINTS`/`LANDNAV_FETCH_SLEEP_MS=0`:
  `core_api` retry/split/cache rerun, Overpass endpoint fallback/retry/split/dedupe and
  offline part-cache replay, `overpass+core_api` fallback, hard-failure and `remark` errors
  (8 checks, no live network).
- `live_dem.py` — optional on-demand real USGS 3DEP validation. Skips by default/offline
  (`SKIP`, exit 0); with `--live` or `LANDNAV_LIVE=1` it downloads the historical `slade`
  tile (454,604,429 B, MD5 verified), runs `prep --only dem` with the raw tile cached, and
  compares `dem_nad83.tif`/`dem_wgs84.tif`/`dem_ft.tif` against committed `slade`
  (metadata/pixels 0 diffs). Not wired into `tools/verify_all.sh` or CI.

`tools/verify_all.sh` runs all of these when `${LANDNAV_MAPS_ROOT:-/mnt/development/landnav-maps}/areas`
exists (in addition to `tools/verify/parity.py`). Set `LANDNAV_VERIFY_SKIP_SLOW=1` to skip
the two slowest optional gates (`qa.py` and the field-pack section of `exports.py`); the new
geo/declination, materialize, ArcGIS, census and live-prep gates are fast (~5 s, ~7 s,
~1 s, ~4 s, ~1 s) and run by default. `accuracy_proj.js` needs PROJ `cs2cs`; the optional
gates skip cleanly when their external inputs or official binary are absent.
