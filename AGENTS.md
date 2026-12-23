# AGENTS.md — Blood LandNav Field Kit

Workspace project (`workspace.blood`) with a pure-Blood geospatial kernel, native CLI host,
C-ABI WASM adapters, parity fixtures, and an offline browser demo.

## First rules

- Preserve the capability boundary:
  - `landnav-geo` (root), `packages/landnav-raster`, `packages/landnav-terrain`,
    `packages/landnav-viewshed`, `packages/landnav-build`, `packages/landnav-vector`, `packages/landnav-osm`, `packages/landnav-hydro`, `packages/landnav-analysis`, `packages/landnav-verify`: `caps: []`, no FFI, no
    runtime deps; `verify` is test-only.
  - `packages/landnav-kit`: native host with `[.Fs, .Stdio, .Env]`; keep parsing/conversion
    helpers pure and tested.
  - `packages/landnav-kit-wasm` and `wasm/`: only packages with `ffi: Ffi { symbols: ... }`.
- Do not edit `landnav-maps` from this repo. Viewer integration is plan-only in
  `docs/INTEGRATION_PLAN.md` until reviewed.
- No commit/tag/publish without review.
- Keep terrio parity fixtures static and reproducible; do not weaken tolerances to hide diffs.

## Blood environment

```sh
export PATH=/tmp/opencode/blood-toolchain:/tmp/opencode/clang-root/bin:$PATH
export LD_LIBRARY_PATH=/tmp/opencode/clang-root/usr/lib64
export BLOOD_CC=/tmp/opencode/clang-root/bin/clang
export HOME=/tmp/opencode/blood-home
```

`HOME` is overridden for Blood commands; use absolute paths and do not rely on `~` there.
Blood 0.0.19 source/docs: `/tmp/opencode/blood-src` (`docs/guide/`, `blood guide`).

## Checks (workspace root)

```sh
blood pkg fetch
blood check
blood test .          # 196 tests across all members (some cached)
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
blood lint landnav-verify
blood lint landnav_kit
blood lint landnav-kit-wasm
```

Builds:

```sh
blood build landnav_kit.main -o /tmp/opencode/bin/landnav-kit
blood build wasm --target wasm32-unknown-unknown --emit cdylib -o landnav_geo.wasm
blood build packages/landnav-kit-wasm --target wasm32-unknown-unknown --emit cdylib \
  -o demo/landnav_kit.wasm
sh tools/verify_all.sh   # full local validation chain
```

## Package notes

- **`landnav-geo`** (root): public API in `docs/GEODETIC.md`, tests in
  `landnav_geo_tests.blood`, `property_tests.blood`, `parity_tests.blood`; parity harness in
  `parity/`, benchmark in `bench/`. `wasm/` is the geo C-ABI adapter.
- **`packages/landnav-raster`**: `landnav_raster.blood` (types), `tiff_parse.blood`,
  `tiff_write.blood`, `ops.blood` (clamp/feet/translate), `hgt.blood`, `dem_plan.blood`,
  `mosaic.blood`, `warp.blood` (GDAL-compatible NAD83/WGS84/UTM), tests. Classic single-band
  TIFF; `Raster.pixel_is_point` tracks GTRasterType point grids.
- **`packages/landnav-terrain`**: `types.blood` shared `DemGrid`/`TerrainError`; `dem.blood`
  operations; `science.blood` official science pack; `warp.blood` DemGrid UTM warp. Do not
  break existing option/API names.
- **`packages/landnav-viewshed`**: own `DemGrid` contract; `viewshed.blood` + tests/parity.
  Observer coordinates are top-left-relative projected metres (north-positive `y`).
- **`packages/landnav-build`**: pure build command-stream port (`json.blood`,
  `config.blood`, `defaults.blood`, `dem.blood`, `cartography.blood`, `stream.blood`,
  `build.blood`, tests). `python3 parity/build_commands.py --all-configs` pins 29/29
  fixtures and all 33 area configs byte-exact against `landnav-maps`; see
  `docs/BUILD_COMMANDS.md`.
- **`packages/landnav-vector`**: exact contour tracing + polygonize + GeoJSON + pure SQLite/GeoPackage writer; `contour_tests.blood`, `gpkg_tests.blood`, `polygonize_tests.blood`. 58/58 committed contour GPKGs match feature/coordinate/geometry blobs exactly.
- **`packages/landnav-osm`**: pure XML parser + OSM cache/Overpass/core-API planning + military filter + vectorization; 195/195 `os_*.json` cache files and 305/311 committed GeoJSONs byte-exact (remaining 6 differ only ≤2 ULP in Python-compensated averaged `sites` points).
- **`packages/landnav-hydro`**: official hydrology prototype on projected DEMs (priority flood/D8/accumulation, Strahler/reach tracing, sliver BFS watershed merge, TWI/HAND, GeoJSON/stats). Validated against fresh official Rust stone_mountain: flow_accum bit-exact, TWI 4 cells/ULP, HAND 1 cell/ULP, stats byte-exact, streams/basins properties & counts exact (coords ≤3e-14°).
- **`packages/landnav-analysis`**: official prep-output wiring for terrain/cliffs, viewshed, science pack on warped UTM frames, WGS84 reprojection via PROJ-compatible TM (`proj_tmerc.blood`), polygonize/GeoJSON/stats. Fresh-official parity on stone_mountain: viewshed raster exact, viewshed/terrain stats byte-exact, science rapa exact, stone science ≤227 cells/ULP; cliffs 77/77 and depressions 257/257 features with coords ≤2.8e-14°.
- **`packages/landnav-verify`**: pure project audit (`verify.blood`, all `verify.rs::audit` checks + Python raster overlay path), `summarize`/structural diff, fixture helpers, and `portabilize`/`strip_sources` (`portabilize.blood`); 12 synthetic audit/summary/diff/portabilize tests. `tools/verify/parity.py` gates 29/29 audit, fixture, summarize and portabilize parity.
- **`packages/landnav-kit`**: `args.blood`, `transform.blood`, `report.blood`, `main.blood`,
  `kit_tests.blood`. CLI host only. `build <slug> --root DIR --dry-run --cmds-out FILE`
  wires `landnav-build` (no `.rgis` save). `viewshed --md` crop and geographic scale
  derivation live in `transform.blood` and must match terrio fixtures.
- **`packages/landnav-kit-wasm`**: `exports.blood` (`lk_*` exports), `landnav_kit_wasm_tests.blood`.
  Keep WASM output GeoTIFF uncompressed so the browser demo can decode it without inflate.
- **`demo/`**: zero-build static page + `landnav_kit.js` glue + `landnav_kit.wasm` + samples;
  run `node demo/smoke.js` (add `--strict` to fail on compare mismatches).
- **`tools/terrio-parity/`**: Python stdlib oracle/fixtures/harness; regenerate with
  `python3 generate_fixtures.py` (needs `terrio 0.15.0` on PATH); compare with `compare.py`.
- **`tools/map-run/`**: `run_map.py --slug <slug> --kit <path>` runs the Blood kit on one
  `landnav-maps` area (geodetic checks + six terrain modes vs terrio on the full DEM; optional
  projected viewshed) and writes a report. This is the acceptance check for the next map run;
  never writes to `landnav-maps`.
- **`bench/map_pipeline.py`**: times legacy Python, canonical Rust, and current Blood overlap
  on real map prep/build/export vs terrain/geodetic work; results in
  `bench/map_pipeline_results.json` (see `bench/README.md`).

## Parity status

- Terrain CLI + WASM parity: **45/45** `tools/terrio-parity` cases pass (strict mode exits 0).
  `aspect_f32` supplies terrio-compatible Float32 accumulation for aspect; all aspect fixtures
  are bit-identical.
- `landnav-geo`: **33 tests** and **4,050** judged Rust/JS/`mgrs-convert` parity checks pass;
  stress harness, PROJ accuracy check, and four-backend benchmark pass; `landnav_geo.wasm` is
  186,930 bytes with 28 `lg_*` exports and 0 imports.
- Workspace: `blood check`, `blood test .` (**86/86**), all package lints, native CLI, both WASM
  builds, strict demo smoke, and CLI/WASM terrio parity are clean; `tools/verify_all.sh`
  passes end to end.
- `landnav-maps` integration remains unapplied and approval-gated; it is the canonical oracle
  for parity work.
