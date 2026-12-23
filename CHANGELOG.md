# Changelog

## 0.1.0

Initial Blood LandNav Field Kit workspace (terrio-compatible field subset).

### Packages

- **`landnav-geo`** (root): WGS 84 ↔ UTM/UPS (Karney), MGRS squares/references/parse/cell
  centers, DMS parse/format with rollover, grid convergence, G-M/mils, haversine/bearing/
  area/path length; 33 tests including shrinking properties and 4,050 judged Rust/JS/`mgrs-convert`
  parity checks; `wasm/` adapter (114,620 bytes, 27 `lg_*` exports, 0 imports) and no-build JS
  glue; randomized stress, PROJ accuracy check, and four-backend benchmark in `parity/` and
  `bench/`.
- **`landnav-raster`**: pure raster model and classic GeoTIFF reader/writer (strips/tiles,
  uncompressed/DEFLATE, predictor 1/2, Int16/UInt16/Float32/Float64, nodata, geotransform,
  EPSG GeoKeys), with 12 tests/properties.
- **`landnav-terrain`**: hillshade, slope, aspect (including terrio `aspect_f32`), TRI, TPI and
  roughness matching terrio 0.15.0/GDAL semantics, defaults and nodata/edge handling; 14
  tests/properties.
- **`landnav-viewshed`**: NORMAL/DEM/GROUND/cumulative viewshed using GDAL's Wang edge
  recurrence, with exact terrio parity cases; 12 tests.
- **`landnav-kit`**: native CLI host (`dem`, `viewshed`, `info`, `dump`, `geo`) with terrain
  output conversions, geographic scale derivation, viewshed crop semantics and 10 unit tests.
- **`landnav-kit-wasm`**: C-ABI WASM adapter (`lk_*`, 9 functional exports plus `lk_abi_version`),
  339,202-byte zero-import module, 4 tests; offline zero-build browser demo under `demo/` with
  bundled samples, canvas rendering, timing and GeoTIFF download.

### Verification and portabilize

- **`landnav-verify`**: pure project audit (`verify.rs::audit` + Python raster overlay paths),
  structural summary/diff, golden command-fixture helpers and `.rgis` `portabilize`/`strip_sources`;
  12 synthetic broken-project tests.
- **`landnav-build/json.blood`**: direct ordered JSON parser (`JValue` incl. `uint`) replacing
  the two-pass `std.json.Value` path; 138 MB project parses in ~1 s and round-trips byte-exact.
- **`landnav-kit`**: `verify`, `summarize`, `portabilize`, `verify-pipeline` and `fixture`
  commands; `tools/verify/parity.py` gates 29/29 audit (identical official rows), command
  fixtures (stdout-identical), summary JSON and byte-idempotent portabilize.
- Workspace tests: `blood test .` passes **178/178** after this addition (165 existing preserved).

### Verification infrastructure

- **`tools/terrio-parity/`**: 7 deterministic GeoTIFF inputs (including real `rapa_nui` and
  `stone_mountain` crops) and 45 terrio 0.15.0 reference cases with metadata, canonical JSON
  dumps, tolerances, manifest, stdlib TIFF reader/writer and offline comparison harness.
- **Geodetic parity/bench**: `parity/` (4,050 judged checks vs landnav-maps Rust/JS and
  `mgrs-convert`, randomized stress and PROJ accuracy check), `bench/` full native/WASM/JS/Rust
  speed matrix; JS glue two-point `pathLengthM` bug fixed.
- Workspace tests: `blood test .` passes all 86 tests across all workspace members.
- `tools/map-run/run_map.py`: map-level acceptance harness for a real `landnav-maps` area
  (geodetic audit + six terrain modes against fresh terrio references; optional projected
  viewshed), preflighted on `rapa_nui` (6/6 exact) and `stone_mountain` (6/6 within tolerance).
- `tools/verify_all.sh`: one-command full local validation chain.
- `landnav-kit geo` adds `convergence`, `gm` and `parse-latlon` JSON helpers.
- Map-making speed comparison (`bench/map_pipeline.py`, `bench/map_pipeline_results.json`):
  legacy Python vs canonical Rust full prep+build+export vs current Blood geodetic/terrain
  overlap on `rapa_nui` and `stone_mountain`.

### Documentation

- New top-level README and AGENTS guide.
- `docs/GEODETIC.md`, `docs/INTEGRATION_PLAN.md`, `docs/WASM_SPIKE.md`, `demo/README.md`,
  `tools/terrio-parity/README.md`, package READMEs.
- Terrio parity 45/45 cases pass in both the CLI and WASM demo for all seven fixture inputs,
  including viewshed max-distance crop and bit-identical Float32 aspect fixtures.
