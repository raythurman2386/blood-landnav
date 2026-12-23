<p align="center">
  <img src="assets/banner.png" alt="LandNav Field Kit (Blood) banner" width="100%">
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark-128.png">
    <img src="assets/logo-128.png" alt="LandNav Field Kit logo" width="96">
  </picture>
</p>

<h1 align="center">LandNav Field Kit (Blood)</h1>

<p align="center">
  A pure-Blood (<code>caps: []</code>) geospatial kernel for
  <a href="../landnav-maps"><code>landnav-maps</code></a> — a terrio-compatible vertical
  slice with a native CLI and freestanding <code>wasm32-unknown-unknown</code> demo.
</p>

The core packages have no FFI, no filesystem/network capability and no runtime dependencies.
Hosts ([`packages/landnav-kit`](packages/landnav-kit) native CLI and
[`packages/landnav-kit-wasm`](packages/landnav-kit-wasm) / [`wasm/`](wasm) adapters) own all
I/O and exports. Core math is pure Blood; the geo and kit adapters compile to freestanding
WASM.

> `landnav-maps` is not modified by this repository. The additive viewer integration plan
> lives in [`docs/INTEGRATION_PLAN.md`](docs/INTEGRATION_PLAN.md).

**Documentation:** [docs index](docs/README.md) ·
[Architecture](docs/ARCHITECTURE.md) · [CLI reference](docs/CLI.md) ·
[Parity & testing](docs/PARITY.md) · [Development](docs/DEVELOPMENT.md) ·
[Assets](docs/ASSETS.md)

## Packages

Workspace members (`workspace.blood`) and their committed test counts (`blood test .`:
**223 tests** total):

| Package | Path | Tests | What it does |
|---|---|---:|---|
| `landnav-geo` | `.` (root) | 40 | WGS 84 ↔ UTM/UPS (Karney), MGRS squares/references/parse/cell centers, DMS, grid convergence, G-M/mils, WMM2020/WMM2025 declination + SVG, haversine/bearing/area/path length |
| `landnav-geo.wasm` | `wasm/` | 0 | Thin C-ABI WASM adapter for `landnav-geo`: 28 `lg_*` exports, 186,930 B, 0 imports |
| `landnav-raster` | [`packages/landnav-raster`](packages/landnav-raster) | 23 | Raster model + classic single-band GeoTIFF reader/writer (PixelIsPoint), clamp-sea/feet/translate, SRTM HGT, offline DEM source planning, VRT/mosaic, GDAL-compatible NAD83/WGS84/UTM warp |
| `landnav-terrain` | [`packages/landnav-terrain`](packages/landnav-terrain) | 25 | Hillshade, slope, aspect (+ `aspect_f32`), TRI, TPI, roughness matching terrio 0.15.0 / GDAL 3.12; official science pack (Float32 hillshade/curvature/TPI r5, SPI/CTI, fill depth, depressions/stats); DemGrid warp/resample |
| `landnav-viewshed` | [`packages/landnav-viewshed`](packages/landnav-viewshed) | 12 | Single-observer NORMAL/DEM/GROUND and cumulative viewsheds using GDAL's Wang edge recurrence; own `DemGrid` contract |
| `landnav-build` | [`packages/landnav-build`](packages/landnav-build) | 10 | Pure port of the `landnav-maps` build command stream: ordered JSON/Python formatting, config/extends validation, defaults, cartography surround, `emit_project`/`emit_layout`, normalization |
| `landnav-vector` | [`packages/landnav-vector`](packages/landnav-vector) | 21 | Exact terrio/GDAL contour tracing, 4/8-connected polygonize, compact GeoJSON, pure SQLite 3 / GeoPackage writer for contour lines |
| `landnav-osm` | [`packages/landnav-osm`](packages/landnav-osm) | 12 | Pure OSM XML parser, ordered JSON DOM, cache/Overpass/core-API planning, XML merge/cache building, military filter, exact GeoJSON vectorization |
| `landnav-hydro` | [`packages/landnav-hydro`](packages/landnav-hydro) | 8 | Hydrology prototype on projected DEMs: Priority-Flood/D8/accumulation, Strahler streams, sliver-merge watersheds, TWI/HAND, GeoJSON/stats outputs |
| `landnav-analysis` | [`packages/landnav-analysis`](packages/landnav-analysis) | 7 | Official prep-output wiring on warped UTM frames: terrain slope/aspect/TRI + cliffs, viewshed (all modes, peak selection, crop), science pack + depression polygons/stats, WGS 84 reprojection |
| `landnav-prep` | [`packages/landnav-prep`](packages/landnav-prep) | 5 | Pure prep-stage planning: prep option/contours/stage masks, offline DEM source planning/sea rules, gated stage plan resolution and shared hydro warp/compute preparation (hosted by `landnav-kit prep`) |
| `landnav-export` | [`packages/landnav-export`](packages/landnav-export) | 8 | Pure derivative packagers: science pack README/ZIP, GeoLibre format 0.2.0 project builder/validator, field delivery pack manifest/checksums/README/rewrite, deterministic classic ZIP, provenance/license registry and Python-style formatting |
| `landnav-qa` | [`packages/landnav-qa`](packages/landnav-qa) | 10 | Pure delivery/QA stack: sources-registry provenance show/check-all/summary, schema-1 sheet/delivery catalog with `.rgis` scanner/LFS fallback, embedded SQLite GPKG metadata reader and OSM/vector QA reports |
| `landnav-verify` | [`packages/landnav-verify`](packages/landnav-verify) | 12 | Pure project audit (`verify.rs` checks + raster overlay paths), structural summary/diff, command-fixture gate, `.rgis` `portabilize`/`strip_sources` |
| `landnav-kit` | [`packages/landnav-kit`](packages/landnav-kit) | 26 | Native CLI host (`[.Fs, .Stdio, .Env, .Process]`): all commands below; pure parsing/conversion modules with tests |
| `landnav-kit-wasm` | [`packages/landnav-kit-wasm`](packages/landnav-kit-wasm) | 4 | Thin C-ABI WASM adapter over raster/terrain/viewshed: 10 `lk_*` exports; committed `demo/landnav_kit.wasm` 341,599 B, 0 imports |

Supporting tree:

- [`docs/`](docs/README.md) — subsystem guides, CLI reference, parity/testing, development, assets
- [`demo/`](demo/README.md) — no-build fully offline browser Field Kit (drag/drop GeoTIFF, terrain/viewshed rendering, GeoTIFF download)
- [`tools/terrio-parity/`](tools/terrio-parity/README.md) — 45 offline terrio 0.15.0 reference cases + Python-stdlib oracle/comparison harness
- [`tools/map-run/`](tools/map-run/README.md) — read-only map-level acceptance harness (`run_map.py`) and three-way Python/Rust/Blood build comparison (`three_way.py`)
- [`tools/verify/`](tools/verify/README.md) — `landnav-verify` parity gate
- [`parity/`](parity/README.md) — geodetic parity/stress/PROJ/declination-SVG/build-command harnesses
- [`bench/`](bench/README.md) — four-backend geodetic benchmark and map-pipeline speed comparison
- [`assets/`](docs/ASSETS.md) — banner, logo variants and social-preview artwork
- [`.github/workflows/ci.yml`](.github/workflows/ci.yml) — CI workflow (see [`docs/PARITY.md`](docs/PARITY.md#ci-vs-toolsverify_allsh))

## Quick start

### Prerequisites

- **Blood 0.0.19** (pinned; CI installs the release tarball and verifies SHA-256).
- **Clang + lld** for `wasm32-unknown-unknown` builds (`BLOOD_CC` points at clang).
- **Python 3 standard library** for fixtures/parity/harness scripts (no third-party packages).
- **Node.js** for geodetic/demo parity and the JS glue.
- Optional: **terrio 0.15.0** (fixture regeneration and fresh map-run references), PROJ
  `cs2cs` (accuracy check), and a local read-only `/mnt/development/landnav-maps` checkout
  (build/project/declination/map-run parity). Scripts skip cleanly when their external
  requirement is absent where noted in [`docs/PARITY.md`](docs/PARITY.md).

Generic environment: put the pinned Blood toolchain and Clang on `PATH`, set `BLOOD_CC` to
clang, and set `HOME` to a writable directory if Blood needs one (use absolute paths; the
local setup below overrides `HOME`). This workspace uses the local `/tmp/opencode` layout:

```sh
export PATH=/tmp/opencode/blood-toolchain:/tmp/opencode/clang-root/bin:$PATH
export LD_LIBRARY_PATH=/tmp/opencode/clang-root/usr/lib64
export BLOOD_CC=/tmp/opencode/clang-root/bin/clang
export HOME=/tmp/opencode/blood-home

cd /mnt/development/blood-landnav
blood pkg fetch
blood check
blood test .               # 223 tests across all workspace members
sh tools/verify_all.sh     # full local validation chain (see below)
```

`tools/verify_all.sh` runs `blood check`, `blood test .`, lints, native CLI + both WASM
builds, terrio CLI/WASM parity, optional build-command and project-verify parity when
`${LANDNAV_MAPS_ROOT:-/mnt/development/landnav-maps}/areas` exists, geodetic parity, PROJ
accuracy (skips if `cs2cs` absent) and declination-SVG parity (skips if maps absent).

### Build the CLI

```sh
cd /mnt/development/blood-landnav
blood build landnav_kit.main -o /tmp/opencode/bin/landnav-kit
```

### Build the WASM modules

```sh
cd /mnt/development/blood-landnav
blood build wasm --target wasm32-unknown-unknown --emit cdylib -o landnav_geo.wasm
blood build packages/landnav-kit-wasm --target wasm32-unknown-unknown --emit cdylib \
  -o demo/landnav_kit.wasm
```

Rebuilding changes the binary artifacts; current committed sizes/exports are listed in the
table above. Both modules have zero imports.

### Run the offline demo

```sh
cd /mnt/development/blood-landnav/demo
python3 -m http.server 8000
# open http://localhost:8000/
```

The demo loads `landnav_kit.wasm` (0 imports) and two bundled offline samples: Stone Mountain
(EPSG:4326 Float32) and a UTM obstacle DEM (EPSG:32617 Int16). It supports hillshade, slope,
aspect, TRI, TPI, roughness and viewshed, renders results on canvas with a legend, reports
timing/size, and downloads the output GeoTIFF. No CDN, no network requests, no build step.
See [`demo/README.md`](demo/README.md).

## CLI overview

`landnav-kit` groups commands by subsystem; the complete option reference is in
[`docs/CLI.md`](docs/CLI.md), with examples and parity notes in
[`packages/landnav-kit/README.md`](packages/landnav-kit/README.md).

- **Terrain/viewshed**: `dem <hillshade|slope|aspect|TRI|TPI|roughness>`, `viewshed`
- **Raster/DEM prep**: `info`, `dump`, `clamp-sea`, `feet`, `translate-projwin`, `hgt`,
  `warp-utm`, `warp-nad83`, `plan-dem`
- **Vector/OSM**: `contours`, `osm vectorize`, `osm import-cache`
- **Analysis prep**: `prepare-terrain`, `prepare-viewshed`, `prepare-science`, `prep <slug>`,
  `hydro`
- **Geodesy/declination**: `geo utm|mgrs|dms|measure|convergence|gm|parse-latlon|wmm|wmm-date`,
  `declination-svg`
- **Build/verify**: `build`, `verify`, `summarize`, `portabilize`, `verify-pipeline`, `fixture`
- **Derivative export**: `export science-pack`, `export geolibre`, `export field-pack`
- **Provenance/catalog/QA**: `provenance show|check-all|summary`, `catalog [--json|--check]`,
  `qa <slug>`
- **Help/version**: `version`, `--help`

Representative examples:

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

# Vector/OSM and hydrology
landnav-kit contours in.tif --interval 20 --out contours20.gpkg
landnav-kit osm vectorize --root /mnt/development/landnav-maps rapa_nui --out /tmp/osm-rapa
landnav-kit hydro --in projected_dem.tif --out-dir /tmp/hydro --crs EPSG:32616

# Analysis prep outputs (terrain, viewshed, science)
landnav-kit prepare-terrain  --root /mnt/development/landnav-maps stone_mountain --out-dir /tmp/stone
landnav-kit prepare-viewshed --root /mnt/development/landnav-maps stone_mountain --out-dir /tmp/stone
landnav-kit prepare-science  --root /mnt/development/landnav-maps rapa_nui --out-dir /tmp/rapa

# Build command stream for a landnav-maps area (29/29 fixture parity)
landnav-kit build slade --root /mnt/development/landnav-maps --dry-run \
  --cmds-out /tmp/slade_commands.txt
# Save + portabilize a built project (needs rustgis-cli on PATH; use --project outside maps):
# landnav-kit build slade --root /mnt/development/landnav-maps --project /tmp/slade.rgis

# Geodetic helpers and declination diagram
landnav-kit geo utm 37.860342945 -83.597444784
landnav-kit geo mgrs 37.860342945 -83.597444784 5
landnav-kit geo dms -83.597444784 37.860342945
landnav-kit geo measure 37.860342945 -83.597444784 38.0 -83.6
landnav-kit geo convergence 17 N 271500 4193500
landnav-kit geo gm -6.6 -1.6
landnav-kit geo parse-latlon "37°54′47.1″ N  83°39′22.2″ W"
landnav-kit geo wmm 37.860342945 -83.597444784 2026
landnav-kit geo wmm-date 37.860342945 -83.597444784 2026 1 1
landnav-kit declination-svg -6.6 -1.6 -5.0 2026 out.svg
```

`landnav-raster` reads classic little/big-endian single-band GeoTIFFs: strips or tiles,
uncompressed or Adobe Deflate, predictor 1/2, 8/16/32-bit integers and 32/64-bit floats,
plus `GDAL_NODATA`, `ModelPixelScale`/`ModelTiepoint`/`ModelTransformation`, and EPSG
GeoKeys. It writes uncompressed or DEFLATE classic single-band GeoTIFFs (single strip). The
CLI rejects non-north-up rasters for terrain ops and non-projected/rotated rasters for
viewshed, matching the Field Kit's intended inputs.

## Library overview

Every package README documents its public types/functions, CLI where applicable, capability
boundary, tests, parity status and limitations:

- **Core geodetic math**: [`landnav-geo` API and conventions](docs/GEODETIC.md),
  [`wasm/` JS bridge](docs/GEODETIC.md#wasm-build-and-js-bridge)
- **Raster/DEM prep**: [`docs/RASTER.md`](docs/RASTER.md),
  [`packages/landnav-raster/README.md`](packages/landnav-raster/README.md)
- **Terrain/viewshed/science/hydro**: [`docs/TERRAIN.md`](docs/TERRAIN.md) and package
  READMEs for [`terrain`](packages/landnav-terrain/README.md),
  [`viewshed`](packages/landnav-viewshed/README.md),
  [`analysis`](packages/landnav-analysis/README.md),
  [`hydro`](packages/landnav-hydro/README.md)
- **Vector/OSM**: [`docs/OSM_VECTOR.md`](docs/OSM_VECTOR.md),
  [`vector`](packages/landnav-vector/README.md), [`osm`](packages/landnav-osm/README.md)
- **Build command stream**: [`docs/BUILD_COMMANDS.md`](docs/BUILD_COMMANDS.md),
  [`packages/landnav-build/README.md`](packages/landnav-build/README.md)
- **Verification/portabilize**: [`docs/VERIFY.md`](docs/VERIFY.md),
  [`packages/landnav-verify/README.md`](packages/landnav-verify/README.md)
- **Derivative export**: [`docs/EXPORT.md`](docs/EXPORT.md),
  [`packages/landnav-export/README.md`](packages/landnav-export/README.md)
- **Provenance/catalog/QA**: [`docs/QA.md`](docs/QA.md),
  [`packages/landnav-qa/README.md`](packages/landnav-qa/README.md)
- **Prep orchestration**: [`docs/PREP.md`](docs/PREP.md),
  [`packages/landnav-prep/README.md`](packages/landnav-prep/README.md)
- **Hosts/adapters**: [`landnav-kit`](packages/landnav-kit/README.md),
  [`landnav-kit-wasm`](packages/landnav-kit-wasm/README.md), [`demo`](demo/README.md)

## Validation and parity status

### Commands

```sh
# Workspace
blood check
blood test .                                  # 223/223 tests
blood lint landnav-geo                        # and the other package lint targets; see AGENTS.md
sh tools/verify_all.sh                        # full local chain incl. optional maps gates

# Parity harnesses
python3 tools/terrio-parity/compare.py run \
  --cmd "/tmp/opencode/bin/landnav-kit {subcommand} {args} {input} {output}" \
  --out-dir /tmp/opencode/kit-out             # 45/45 terrio cases
node demo/smoke.js --strict                   # WASM 45/45 strict
node parity/run_parity.js                     # 4,050 geodetic parity checks
node parity/accuracy_proj.js                  # PROJ cs2cs check (skips if unavailable)
node parity/declination_svg.js                # 28/28 SVG parity (skips if maps absent)
python3 parity/build_commands.py \
  --kit /tmp/opencode/bin/landnav-kit \
  --root /mnt/development/landnav-maps --all-configs   # 29/29 fixtures, 33/33 configs
python3 tools/verify/parity.py \
  --kit /tmp/opencode/bin/landnav-kit         # 29/29 audit/summary/portabilize/fixture
python3 tools/map-run/run_map.py --slug rapa_nui \
  --kit /tmp/opencode/bin/landnav-kit --out /tmp/opencode/map-runs/rapa_nui
python3 tools/check_docs_links.py             # relative Markdown links
```

### Verified evidence (current tree)

- **Tests**: `blood test .` passes **223/223** (breakdown in
  [`docs/PARITY.md`](docs/PARITY.md#test-suite)); all package lints report 0 findings (see
  [`docs/PARITY.md`](docs/PARITY.md) for the current lint-target/CI script state).
- **Terrio terrain/viewshed parity**: **45/45** deterministic cases pass strict mode through
  both the native CLI and the zero-import WASM demo. Fixtures cover 7 inputs (2 real crops +
  synthetic nodata/ridge/valley/flat/obstacle DEMs), 10 aspect fixtures bit-identical, 4
  viewshed cases including `--md 120` crop, Byte outputs exact, Float32 tolerance abs 1e-3 /
  rel 1e-5. See [`docs/PARITY.md`](docs/PARITY.md#tolerances-and-expected-differences).
- **Geodetic parity**: **4,050/4,050** judged Rust/JS/`mgrs-convert` checks pass. The
  geodetic package has **40 tests** (behavior, shrinking properties, WMM/declination, pinned
  parity suites); PROJ 9.9.1 `cs2cs` on 33 sheet centers gives max grid-convergence error
  **5.155e-10°**, UTM forward **4.773e-9 m**, UTM inverse **5.400e-13°**. Declination SVG
  parity is **28/28** exact. `landnav_geo.wasm` is **186,930 bytes**, **28 `lg_*` exports**,
  **0 imports**; see [`docs/GEODETIC.md`](docs/GEODETIC.md).
- **Map-run acceptance preflight** on official map DEMs (manual harness, read-only):
  `rapa_nui` geodetic checks pass (official audit 6/6), all six terrain modes **exact** (0
  mismatches across 173,489 cells); `stone_mountain` geodetic 6/6, aspect/TRI/roughness
  exact, slope/TPI within Float32 tolerance, hillshade 287/2,254,068 cells ±1 LSB with
  default `--byte-abs 1` (`--byte-abs 0` for strict); projected UTM obstacle viewshed exact.
  Details in [`tools/map-run/README.md`](tools/map-run/README.md).
- **Provenance/catalog/QA** (recorded validation in
  [`packages/landnav-qa/README.md`](packages/landnav-qa/README.md); parity script was a local
  scratch run, not a committed `verify_all.sh` gate): provenance `show` 33/33 byte-exact,
  `check-all`/`summary` byte-exact, catalog JSON/summary/`--check` byte-exact across repo and
  temp partial/LFS/broken-registry repos, OSM QA 27/27 fresh reports and 26/27 committed
  `dist/qa` reports byte-exact (one committed report predates a config layer reduction;
  fresh official matches). 10 package tests cover the pure logic.
- **Build command stream**: 29/29 committed `*_commands.txt` fixtures byte-exact and 33/33
  area configs match the official `landnav-maps` binary (`parity/build_commands.py
  --all-configs`). See [`docs/BUILD_COMMANDS.md`](docs/BUILD_COMMANDS.md).
- **Verification/portabilize parity**: `verify` audit 29/29 PASS with 637 official rows
  identical (plus one passing `raster overlay paths` row per sheet), `verify-pipeline
  --commands` 29/29 stdout-identical, `summarize` 29/29 equal to the Python oracle,
  `portabilize` byte-idempotent on all 29, fixture output 29/29 byte-identical. Largest
  project (`kansas_city_property.rgis`, 131.7 MiB): direct JSON parse ~0.9–1.1 s / ~1.2 GiB
  peak RSS; verify ~1.2 s, summarize ~1.6–1.7 s, portabilize ~1.8–2.0 s. See
  [`packages/landnav-verify/README.md`](packages/landnav-verify/README.md).
- **Vector/OSM/DEM prep/analysis/hydro** (recorded validation in `AGENTS.md`; these use
  read-only `landnav-maps` data and are not standalone `verify_all.sh` gates):
  58/58 contour GeoPackages match feature/coordinate/geometry blobs exactly; 195/195 OSM
  cache JSONs and 305/311 GeoJSONs byte-exact (remaining 6 differ only ≤2 ULP in averaged
  `sites` points); feet/clamp-sea/HGT/warp-nad83/warp-utm/plan-dem prep exact as listed in
  [`docs/RASTER.md`](docs/RASTER.md); hydrology flow_accum bit-exact, TWI 4 cells/ULP, HAND
  1 cell/ULP, stats byte-exact; analysis viewshed raster exact, terrain/viewshed stats
  byte-exact, cliffs 77/77, depressions 257/257, science `rapa_nui` exact / stone
  ≤227 cells/ULP. Details in [`docs/PARITY.md`](docs/PARITY.md).

### Benchmarks

Map-making speed comparison (`bench/map_pipeline.py`, cached inputs, 3 trials): legacy Python
`prep+build+export` is **5.649 s** on `rapa_nui` vs canonical Rust **0.543 s** (10.4x faster),
and **14.953 s** vs **5.394 s** on `stone_mountain` (2.8x faster). Current Blood overlapping
compute (geodetic helpers + six terrain modes, no cartography) is **0.071 s** / **0.992 s**;
full tables and caveats in [`bench/README.md`](bench/README.md) and
[`bench/map_pipeline_results.json`](bench/map_pipeline_results.json).

The four-backend geodetic benchmark (`bench/full.js`, results in `bench/results.json`) is
summarized in [`docs/GEODETIC.md`](docs/GEODETIC.md#benchmark); its recorded artifact sizes
predate WMM/declination SVG while the current WASM artifact is 186,930 B.

### Verification, summary and portabilize CLI

`packages/landnav-verify` ports the official project audit, structural summary and
portabilize rules in pure Blood:

```sh
landnav-kit verify --root /mnt/development/landnav-maps            # 29 audited sheets (4 prototypes skipped)
landnav-kit verify projects/rapa_nui_landnav.rgis --config areas/rapa_nui.json \
  --root /mnt/development/landnav-maps --json
landnav-kit summarize projects/rapa_nui_landnav.rgis [--pretty]
landnav-kit portabilize in.rgis out.rgis --area rapa_nui --root /mnt/development/landnav-maps
landnav-kit verify-pipeline --commands --root /mnt/development/landnav-maps
landnav-kit verify-pipeline --area rapa_nui --project out.rgis \
  --reference projects/rapa_nui_landnav.rgis --root /mnt/development/landnav-maps
python3 tools/verify/parity.py --kit /tmp/opencode/landnav-kit
```

## Capability and safety model

- `landnav-geo` (root), `landnav-raster`, `landnav-terrain`, `landnav-viewshed`,
  `landnav-build`, `landnav-vector`, `landnav-osm`, `landnav-hydro`, `landnav-analysis`,
  `landnav-prep`, `landnav-export`, `landnav-qa`, `landnav-verify`: `caps: []`, no FFI, no
  runtime dependencies; `verify` is a test-only dependency. Pure functions over owned
  values/bytes; `verify.property` shrinking property tests alongside behavior/parity tests.
- `packages/landnav-kit`: the only native host with `[.Fs, .Stdio, .Env, .Process]` (the
  `Process` capability is used only to invoke `rustgis-cli` for non-dry-run `build`); all
  CLI parsing and conversions are pure modules with unit tests. It reads `landnav-maps`
  read-only in parity/acceptance flows; non-dry-run `build` writes the target `.rgis`
  project path (pass `--project` outside `landnav-maps` if it must stay untouched).
- `packages/landnav-kit-wasm` and `wasm/`: thin FFI export packages
  (`Ffi { symbols: [...] }`) with helper JS glue; core packages remain FFI-free. Both
  committed WASM modules have **0 imports**.
- Full boundary/data-flow description: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

This is intentionally **not full terrio/GDAL**. Current limits include: no network/TLS/S3
or remote OSM/DEM fetching (planning and local caches only); no Shapefile/FileGDB; no PNG/
JPEG/WebP image codecs; no point clouds; no full EPSG catalog, arbitrary projections or
geoid models; classic single-band GeoTIFF only (no BigTIFF, multi-band, overviews or general
compression); GeoPackage support is write-only for contour line layers (no reader/RTree/
generic SQLite codec); `materialize` is not implemented (non-dry-run `build` can save and
portabilize a `.rgis` when `rustgis-cli` is on PATH); no full cartography/warp/mosaic CRS
pipeline. It is the terrio-compatible vertical slice the Field Kit needs, with explicit
failure modes for unsupported inputs. Per-subsystem limitations are listed in the package
READMEs and [`docs/`](docs/README.md).

## Project assets

Banner, logo (light/dark/icon) and social-preview assets live in [`assets/`](assets/); see
[`docs/ASSETS.md`](docs/ASSETS.md) for the inventory, dimensions, referenced usages and
provenance notes.

## License

MIT. See [`LICENSE`](LICENSE); third-party notices, copyright lines and license texts are in
[`NOTICE`](NOTICE), [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) and
[`LICENSES/`](LICENSES/).
