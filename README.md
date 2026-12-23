# LandNav Field Kit (Blood)

A pure-Blood (`caps: []`) geospatial kernel for [`landnav-maps`](../landnav-maps), built as a
terrio-compatible subset: the portable terrain/geodesy/raster operations the offline Field Kit
needs, with a native CLI and freestanding `wasm32-unknown-unknown` demo.

The core packages have no FFI, no filesystem/network capability and no runtime dependencies.
Hosts (`packages/landnav-kit` CLI and `packages/landnav-kit-wasm` adapter) own all I/O and
exports. All geospatial math is pure Blood and compiles both natively and to WASM.

> `landnav-maps` is not modified by this repository. The additive viewer integration plan lives
> in [`docs/INTEGRATION_PLAN.md`](docs/INTEGRATION_PLAN.md).

## Packages

| Package | Path | What it does |
|---|---|---|
| `landnav-geo` | root `.blood` | WGS 84 ↔ UTM/UPS, MGRS, DMS, WMM2020/2025 declination, declination SVG, grid convergence, G-M/mils, haversine/bearing/area |
| `landnav-raster` | `packages/landnav-raster` | Raster model + classic GeoTIFF reader/writer, PixelIsPoint, clamp-sea/feet/translate, SRTM HGT, offline DEM source planning, GDAL-compatible NAD83/WGS84/UTM warp |
| `landnav-terrain` | `packages/landnav-terrain` | Hillshade, slope, aspect, TRI, TPI, roughness matching terrio 0.15.0 / GDAL semantics; official science pack (Float32 hillshade, curvature, TPI r5, SPI/CTI via priority-flood/D8, fill depth, depression components/stats); DemGrid warp/resample |
| `landnav-viewshed` | `packages/landnav-viewshed` | Single-observer viewshed (NORMAL, DEM, GROUND, cumulative) using GDAL's Wang edge recurrence |
| `landnav-build` | `packages/landnav-build` | Pure port of `landnav-maps` build stream: ordered JSON/Python formatting, config/extends validation, defaults, cartography surround, `emit_project`/`emit_layout` |
| `landnav-vector` | `packages/landnav-vector` | Exact terrio/GDAL contour tracing, 4/8-connected polygonize, compact GeoJSON, pure SQLite/GeoPackage writer |
| `landnav-analysis` | `packages/landnav-analysis` | Prep analysis packs matching `landnav-maps` Rust: terrain slope/aspect/TRI + cliffs, viewshed + visible polygons, full terrain science pack + depression polygons/stats (pure, `caps: []`) |
| `landnav-osm` | `packages/landnav-osm` | Pure OSM XML parser, cache/query planning, military filter, exact GeoJSON vectorization |
| `landnav-hydro` | `packages/landnav-hydro` | Official hydrology prototype: Priority-Flood/D8/accumulation, Strahler stream tracing, watershed sliver merge, TWI/HAND rasters, GeoJSON/stats |
| `landnav-analysis` | `packages/landnav-analysis` | Official terrain/cliff, viewshed (all modes, peak selection), and science pack output writers: rasters, WGS84 GeoJSON, exact stats JSON |
| `landnav-verify` | `packages/landnav-verify` | Pure project audit (`verify.rs` checks + raster overlay paths), structural summary/diff, command fixture gate, `portabilize`/`strip_sources`, direct ordered JSON parser |
| `landnav-kit` | `packages/landnav-kit` | Native CLI host: `dem`, `viewshed`, `contours`, `osm`, `hydro`, `prepare-terrain/viewshed/science`, DEM prep (`feet`, `clamp-sea`, `hgt`, `warp-*`, `plan-dem`), `info`, `dump`, `geo`, `build`, `verify`, `summarize`, `portabilize`, `verify-pipeline`, `fixture`, file I/O with `caps` |
| `landnav-kit-wasm` | `packages/landnav-kit-wasm` | Thin C-ABI/WASM adapter over the pure kernel |
| `landnav-geo.wasm` | `wasm/` | Thin C-ABI/WASM adapter for `landnav-geo`: 28 `lg_*` exports, 186,930 B, 0 imports |

Supporting tree:

- `tools/terrio-parity/` — offline terrio 0.15.0 reference fixtures + comparison harness
- `demo/` — no-build offline browser Field Kit (drag/drop GeoTIFF, terrain/viewshed rendering)
- `parity/`, `bench/` — `landnav-geo` parity harness, `parity/build_commands.py` build-stream fixture checks, and benchmark
- `docs/` — [geodetic details](docs/GEODETIC.md), [build command stream](docs/BUILD_COMMANDS.md),
  [viewer integration plan](docs/INTEGRATION_PLAN.md), [WASM spike](docs/WASM_SPIKE.md)

## Quick start

The commands below use the local Blood 0.0.19 toolchain layout in this environment:

```sh
export PATH=/tmp/opencode/blood-toolchain:/tmp/opencode/clang-root/bin:$PATH
export LD_LIBRARY_PATH=/tmp/opencode/clang-root/usr/lib64
export BLOOD_CC=/tmp/opencode/clang-root/bin/clang
export HOME=/tmp/opencode/blood-home

cd /mnt/development/blood-landnav
blood pkg fetch
blood check
blood test .          # 196 tests across all workspace members
sh tools/verify_all.sh  # check + test + lints + both WASM builds + 45/45 CLI/WASM parity
```

Workspace verification is `blood check` + `blood test .`; package lint commands are listed in
[`AGENTS.md`](AGENTS.md). `tools/verify_all.sh` runs the full local validation chain,
including CLI and WASM terrio parity, demo smoke (strict), geodetic parity, and the PROJ
accuracy check.

### Build the CLI

```sh
cd /mnt/development/blood-landnav
blood build landnav_kit.main -o /tmp/opencode/bin/landnav-kit
```

### Build the WASM module

```sh
cd /mnt/development/blood-landnav
blood build packages/landnav-kit-wasm --target wasm32-unknown-unknown --emit cdylib \
  -o demo/landnav_kit.wasm
```

### Run the offline demo

```sh
cd /mnt/development/blood-landnav/demo
python3 -m http.server 8000
# open http://localhost:8000/
```

The demo loads `landnav_kit.wasm` (0 imports) and two bundled offline samples:
Stone Mountain (EPSG:4326 Float32) and a UTM obstacle DEM (EPSG:32617 Int16). It supports
hillshade, slope, aspect, TRI, TPI, roughness and viewshed, renders results on canvas with a
legend, reports timing/size, and downloads the output GeoTIFF. No CDN, no network requests, no
build step. See [`demo/README.md`](demo/README.md).

## CLI examples

```sh
# GeoTIFF metadata or terrio-compatible JSON dump
landnav-kit info tools/terrio-parity/fixtures/inputs/stone_mountain_64x64_float32.tif
landnav-kit dump tools/terrio-parity/fixtures/inputs/utm_obstacle_32x32_int16.tif

# Terrain analysis (terrio/GDAL-compatible output types and nodata)
landnav-kit dem hillshade --az 315 --alt 45 in.tif hillshade.tif
landnav-kit dem slope -p in.tif slope_percent.tif
landnav-kit dem aspect --zero-for-flat in.tif aspect.tif
landnav-kit dem TRI --alg Wilson in.tif tri.tif
landnav-kit dem TPI in.tif tpi.tif
landnav-kit dem roughness in.tif roughness.tif

# Projected viewshed with max-distance crop (matches terrio)
landnav-kit viewshed --ox 500045 --oy 4000155 --oz 2 --tz 0 --md 120 --om NORMAL --ov 0 \
  in.tif viewshed.tif

# Optional analysis prep outputs for an area (terrain, viewshed, science)
landnav-kit prepare-terrain --root /mnt/development/landnav-maps stone_mountain --out-dir /tmp/stone
landnav-kit prepare-viewshed --root /mnt/development/landnav-maps stone_mountain --out-dir /tmp/stone
landnav-kit prepare-science --root /mnt/development/landnav-maps rapa_nui --out-dir /tmp/rapa

# Build command stream for a landnav-maps area (29/29 fixture parity)
landnav-kit build slade --root /mnt/development/landnav-maps --dry-run \
  --cmds-out /tmp/slade_commands.txt
landnav-kit osm vectorize --root /mnt/development/landnav-maps rapa_nui --out /tmp/osm-rapa

# Geodetic helpers
landnav-kit geo utm 37.860342945 -83.597444784
landnav-kit geo mgrs 37.860342945 -83.597444784 5
landnav-kit geo dms -83.597444784 37.860342945
landnav-kit geo measure 37.860342945 -83.597444784 38.0 -83.6
landnav-kit geo convergence 17 N 271500 4193500
landnav-kit geo gm -6.6 -1.6
landnav-kit geo parse-latlon "37°54′47.1″ N  83°39′22.2″ W"
landnav-kit geo wmm 37.860342945 -83.597444784 2026
landnav-kit declination-svg -6.6 -1.6 -5.0 2026 out.svg
```

`landnav-raster` reads classic little/big-endian single-band GeoTIFFs: strips or tiles,
uncompressed or Adobe Deflate, predictor 1/2, 8/16/32-bit integers and 32/64-bit floats, plus
`GDAL_NODATA`, `ModelPixelScale`/`ModelTiepoint`/`ModelTransformation`, and EPSG GeoKeys. It writes
uncompressed or DEFLATE classic GeoTIFFs. The CLI rejects non-north-up rasters for terrain ops
and non-projected/rotated rasters for viewshed, matching the Field Kit's intended inputs.

## Parity and validation

`tools/terrio-parity/` contains deterministic inputs and **45 terrio 0.15.0 reference cases**
covering real `rapa_nui` and `stone_mountain` crops, synthetic nodata/ridge/valley/flat DEMs,
projected obstacles, option flags (`--compute-edges`, `-p`, `--trigonometric`,
`--zero-for-flat`, `--alg Wilson`, custom azimuth/altitude) and viewshed max-distance crop.

```sh
# Compare Blood kit outputs against terrio 0.15.0 fixtures
python3 tools/terrio-parity/compare.py run \
  --cmd "/tmp/opencode/bin/landnav-kit {subcommand} {args} {input} {output}" \
  --out-dir /tmp/opencode/kit-out

# Regenerate fixtures (needs terrio 0.15.0 on PATH; Python stdlib only)
cd tools/terrio-parity && python3 generate_fixtures.py && python3 compare.py self-check
```

Both the native CLI and the zero-import WASM adapter pass **45/45** terrio cases (strict mode),
including all viewshed crop cases and bit-identical aspect fixtures. Details are recorded in
[`packages/landnav-kit/README.md`](packages/landnav-kit/README.md) and
[`demo/README.md`](demo/README.md).

Workspace tests: **196/196 pass** (including WMM/declination, build command fixtures, exact
contours/GeoPackage, OSM vectorization, terrain/viewshed/science prep outputs, pixel-exact
DEM prep/warp, hydrology, and project verification/audit). The geodetic package has its
own **33 tests** and **4,050 judged parity checks** against `landnav-maps` Rust/JS oracles and
`mgrs-convert 0.1.0`, plus a stress harness, PROJ accuracy check, four-backend benchmark, and
the 186,930-byte/0-import `landnav-geo.wasm` build; see
[`docs/GEODETIC.md`](docs/GEODETIC.md) and [`docs/WASM_SPIKE.md`](docs/WASM_SPIKE.md).

## Verification, summary and portabilize

`packages/landnav-verify` ports the official project audit, structural summary and
portabilize rules in pure Blood, with `landnav-kit` commands:

```sh
landnav-kit verify --root /mnt/development/landnav-maps            # 29/29 sheets
landnav-kit verify projects/rapa_nui_landnav.rgis --config areas/rapa_nui.json \
  --root /mnt/development/landnav-maps --json
landnav-kit summarize projects/rapa_nui_landnav.rgis [--pretty]
landnav-kit portabilize in.rgis out.rgis --area rapa_nui --root /mnt/development/landnav-maps
landnav-kit verify-pipeline --commands --root /mnt/development/landnav-maps
landnav-kit verify-pipeline --area rapa_nui --project out.rgis \
  --reference projects/rapa_nui_landnav.rgis --root /mnt/development/landnav-maps
python3 tools/verify/parity.py --kit /tmp/opencode/landnav-verify/bin/landnav-kit
```

Results on the committed `landnav-maps` projects: audit 29/29 PASS with identical official
rows (plus Python's `raster overlay paths` row), fixture gate 29/29 stdout-identical,
`summarize` 29/29 equal to `scripts/verify_pipeline.py`, `portabilize` byte-idempotent on all
29, fixture regeneration 29/29 byte-identical. The direct JSON parser maps the 131.7 MiB
`kansas_city_property.rgis` to DOM in ~0.9–1.1 s / ~1.2 GiB peak RSS; `verify` ~1.2 s,
`summarize` ~1.6 s, `portabilize` ~1.8 s. See [`packages/landnav-verify/README.md`].

## Map-run acceptance harness

[`tools/map-run/run_map.py`](tools/map-run/README.md) runs the pure-Blood Field Kit against one
`landnav-maps` area, read-only, and is the repeatable acceptance check for the next map run:

```sh
python3 tools/map-run/run_map.py --slug <slug> \
  --kit /tmp/opencode/bin/landnav-kit --out /tmp/opencode/map-runs/<slug>
```

It reads `areas/<slug>.json` (resolving `extends`) + `data/<data_area>/dem_wgs84.tif`, runs
Blood `landnav-kit geo` for center UTM, MGRS square, convergence, G-M, center/corner DMS and
cross-checks the official `landnav geo` audit, then runs all six terrain modes on the full DEM
and compares each output against a fresh `terrio` 0.15.0 reference with the shared parity
tolerances. It writes `report.json`, `report.md`, and the generated Blood/terrio GeoTIFFs. A
projected DEM + `--viewshed --ox ... --oy ...` adds NORMAL viewshed parity.

Preflight results on real official map DEMs:

- `rapa_nui` — geodetic checks pass (official audit 6/6); all six terrain modes **exact**
  (`0` mismatches across 173,489 cells); Blood 8-12 ms per mode.
- `stone_mountain` — geodetic checks pass (official audit 6/6); all six terrain modes pass
  tolerances (aspect/TRI/roughness exact; slope/TPI within Float32 tolerance; hillshade
  **287/2,254,068 cells ±1 LSB** rounding with default `--byte-abs 1`; `--byte-abs 0` for strict).

Map-making speed comparison (`bench/map_pipeline.py`, cached inputs, 3 trials): legacy Python
`prep+build+export` is **5.649 s** on `rapa_nui` vs canonical Rust **0.543 s** (10.4x faster),
and **14.953 s** vs **5.394 s** on `stone_mountain` (2.8x faster). Current Blood overlapping
compute (geodetic helpers + six terrain modes, no cartography yet) is **0.071 s** / **0.992 s**;
full tables and caveats in [`bench/README.md`](bench/README.md) and
[`bench/map_pipeline_results.json`](bench/map_pipeline_results.json).

## Capability and safety model

- `landnav-geo`, `landnav-raster`, `landnav-terrain`, `landnav-viewshed`: `caps: []`, pure
  functions over owned values/bytes, `verify.property` shrinking property tests alongside
  behavior/parity tests.
- `landnav-kit`: the only native host with `[.Fs, .Stdio, .Env]`; all CLI parsing and conversions
  are pure modules with unit tests.
- `packages/landnav-kit-wasm` and `wasm/`: thin FFI export packages (`Ffi { symbols: [...] }`);
  the core packages remain FFI-free. The demo WASM module has **0 imports**.

This is intentionally **not full terrio**: no Shapefile/GeoPackage/FileGDB, no JPEG/PNG/GeoPackage
SQLite codecs, no point clouds, no remote/S3/TLS, no full EPSG catalog or arbitrary projection
support, no BigTIFF/multi-band/overviews, and no full warp/mosaic/CRS pipeline. It is the
terrio-compatible vertical slice the Field Kit needs, with clear failure modes for unsupported
inputs.

## License

MIT. See [`LICENSE`](LICENSE).
