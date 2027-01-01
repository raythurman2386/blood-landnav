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
  A pure-Blood (<code>caps: []</code>) geospatial kernel ported from
  <a href="https://github.com/raythurman2386/landnav-rs"><code>landnav-rs</code></a> — a terrio-compatible vertical
  slice with a native CLI and freestanding <code>wasm32-unknown-unknown</code> demo.
</p>

The core packages have no FFI, no filesystem/network capability and no runtime dependencies.
Hosts ([`packages/landnav-kit`](packages/landnav-kit) native CLI and
[`adapters/landnav-kit-wasm`](adapters/landnav-kit-wasm) / [`adapters/landnav-geo-wasm`](adapters/landnav-geo-wasm) adapters) own all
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
**295 tests** total):

| Package | Path | Tests | What it does |
|---|---|---:|---|
| `landnav-geo` | [`packages/landnav-geo`](packages/landnav-geo) | 51 | WGS 84 ↔ UTM/UPS (Karney), MGRS squares/references/parse/cell centers, DMS, grid convergence, G-M/mils, WMM2020/WMM2025 declination + 1σ uncertainty + SVG, haversine/bearing/area/path length, pure NTv2/GTX datum-grid engine + explicit horizontal/vertical CRS policy (`docs/CRS_DATUM.md`) |
| `landnav-geo.wasm` | [`adapters/landnav-geo-wasm`](adapters/landnav-geo-wasm) | 0 | Thin C-ABI WASM adapter for `landnav-geo`: 28 `lg_*` exports, 208,488 B, 0 imports |
| `landnav-raster` | [`packages/landnav-raster`](packages/landnav-raster) | 39 | Raster model with explicit valid masks, band scale/offset, vertical CRS + datum-grid provenance metadata + classic single-band GeoTIFF reader/writer (Deflate/LZW, predictor 1/2/3, PixelIsPoint, internal masks, vertical/compound GeoTIFF keys, GDAL metadata, official `BLOCKYSIZE` multi-strip DEFLATE), clamp-sea/feet/translate, SRTM HGT, offline DEM source planning, VRT/mosaic, GDAL-compatible NAD83/WGS84/UTM warp plus NTv2 grid warps and GTX vertical conversion |
| `landnav-terrain` | [`packages/landnav-terrain`](packages/landnav-terrain) | 28 | Hillshade, slope, aspect (+ `aspect_f32`), TRI, TPI, roughness matching terrio 0.15.0 / GDAL 3.12; official science pack (Float32 hillshade/curvature/TPI r5, SPI/CTI, fill depth, depressions/stats); DemGrid warp/resample |
| `landnav-viewshed` | [`packages/landnav-viewshed`](packages/landnav-viewshed) | 16 | Single-observer NORMAL/DEM/GROUND and cumulative viewsheds using GDAL's Wang edge recurrence; own `DemGrid` contract |
| `landnav-build` | [`packages/landnav-build`](packages/landnav-build) | 12 | Pure port of the `landnav-maps` build command stream: ordered JSON/Python formatting, config/extends validation, shared classic/cartographic label profiles and `label_classes`, defaults, cartography surround, detail/full/county sheet geometry, `emit_project`/`emit_layout`, normalization |
| `landnav-vector` | [`packages/landnav-vector`](packages/landnav-vector) | 24 | Exact terrio/GDAL contour tracing, 4/8-connected polygonize, compact GeoJSON, pure SQLite 3 / GeoPackage writer for contour lines with R-tree extension, shadow tables and triggers |
| `landnav-osm` | [`packages/landnav-osm`](packages/landnav-osm) | 12 | Pure OSM XML parser, ordered JSON DOM, cache/Overpass/core-API planning, XML merge/cache building, military filter, exact GeoJSON vectorization |
| `landnav-hydro` | [`packages/landnav-hydro`](packages/landnav-hydro) | 11 | Hydrology prototype on projected DEMs: Priority-Flood/D8/accumulation, Strahler streams, sliver-merge watersheds, TWI/HAND, GeoJSON/stats outputs; optional intermediate rasters and buffered prep warp |
| `landnav-analysis` | [`packages/landnav-analysis`](packages/landnav-analysis) | 9 | Official prep-output wiring on warped UTM frames: terrain slope/aspect/TRI + cliffs, viewshed (all modes, peak selection, crop), science pack + depression polygons/stats, WGS 84 reprojection |
| `landnav-prep` | [`packages/landnav-prep`](packages/landnav-prep) | 7 | Pure prep-stage planning: prep option/contours/stage masks, offline DEM source planning/sea rules, gated stage plan resolution and shared hydro warp/compute preparation (hosted by `landnav-kit prep`) |
| `landnav-export` | [`packages/landnav-export`](packages/landnav-export) | 9 | Pure derivative packagers: science pack README/ZIP, GeoLibre format 0.2.0 project builder/validator, field delivery pack manifest/checksums/README/rewrite, deterministic classic ZIP writer/reader, provenance/license registry and Python-style formatting |
| `landnav-qa` | [`packages/landnav-qa`](packages/landnav-qa) | 10 | Pure delivery/QA stack: sources-registry provenance show/check-all/summary, schema-1 sheet/delivery catalog with `.rgis` scanner/LFS fallback, embedded SQLite GPKG metadata reader and OSM/vector QA reports |
| `landnav-verify` | [`packages/landnav-verify`](packages/landnav-verify) | 12 | Pure project audit (`verify.rs` checks + raster overlay paths), structural summary/diff, command-fixture gate, `.rgis` `portabilize`/`strip_sources` |
| `landnav-ingest` | [`packages/landnav-ingest`](packages/landnav-ingest) | 7 | Pure data-ingestion utilities: project layer materialization to GeoJSON/GeoPackage with R-tree, ArcGIS pagination/validation state machine, all-six-region Census 2026 Albers GPKG/ACLF parsing and WGS 84 UTM reprojection, read-only SQLite/GPKG reader |
| `blood-gis` | [`packages/blood-gis`](packages/blood-gis) | 11 | Pure-Blood GIS core foundation: explicit horizontal/vertical CRS descriptors + no-fallback checks, validated Point/LineString/Polygon(holes), planar measures, Vincenty WGS 84 geodesic length, antimeridian-safe Chamberlain-Duquette area, GeoJSON, deterministic project/layer/feature model with provenance/license, attribute/bbox queries |
| `landnav-kit` | [`packages/landnav-kit`](packages/landnav-kit) | 33 | Native CLI host (`[.Fs, .Stdio, .Env, .Process]`): all commands below, including materialize/fetch-arcgis/census-grid, geo audit, batch declination and live host DEM/OSM fetch; pure parsing/conversion modules with tests |
| `landnav-kit-wasm` | [`adapters/landnav-kit-wasm`](adapters/landnav-kit-wasm) | 4 | Thin C-ABI WASM adapter over raster/terrain/viewshed: 10 `lk_*` exports; committed `demo/landnav_kit.wasm` 334,201 B, 0 imports |
| `blood_rustgis_plugin` | [`plugins/rustgis`](plugins/rustgis) | 0 | Pure-Blood RustGIS WASM plugin adapter (ABI 1, `files` permission): `field-check` command + terrain inspect/contours/metric tools; deterministic `env→rustgis` import post-link; official `rustgis-cli` smoke gate |

Core libraries live under `packages/`, WASM adapters under `adapters/`, the plugin adapter
under `plugins/rustgis/`, the standalone desktop app under `apps/landnav-studio/`, and
development tooling/fixtures under `tools/`.

Supporting tree:

- [`plugins/rustgis/`](plugins/rustgis/README.md) — pure-Blood RustGIS plugin adapter (`field-check`, terrain inspect/contours/metric tools) built and smoke-tested against official `rustgis-cli` 0.11.0
- [`docs/`](docs/README.md) — subsystem guides, CLI reference, parity/testing, development, assets
- [`demo/`](demo/README.md) — no-build fully offline browser Field Kit (drag/drop GeoTIFF, terrain/viewshed rendering, GeoTIFF download)
- [`tools/terrio-parity/`](tools/terrio-parity/README.md) — 45 offline terrio 0.15.0 reference cases + Python-stdlib oracle/comparison harness
- [`tools/map-run/`](tools/map-run/README.md) — read-only map-level acceptance harness (`run_map.py`) and three-way Python/Rust/Blood build comparison (`three_way.py`)
- [`tools/county-map/`](tools/county-map/README.md) — county sheet planner/validator for the Blood `county` profile (UTM frame alignment, coverage margin, safe DPI, blank-column render check)
- [`tools/verify/`](tools/verify/README.md) — `landnav-verify` parity gate
- [`tools/scientific-conformance/`](tools/scientific-conformance/README.md) — independent analytic/differential scientific-conformance harness
- [`adapters/landnav-geo-wasm/`](adapters/landnav-geo-wasm/README.md) — thin C-ABI WASM adapter, JS glue and committed `landnav_geo.wasm` for `landnav-geo`
- [`adapters/landnav-kit-wasm/`](adapters/landnav-kit-wasm/README.md) — thin C-ABI WASM adapter for terrain/viewshed/info used by the offline demo
- [`apps/landnav-studio/`](apps/landnav-studio/README.md) — standalone pure-Blood native desktop map atelier (own workspace)
- [`tools/parity/`](tools/parity/README.md) — geodetic parity/stress/PROJ/declination-SVG, build-command and `landnav-maps` contour/OSM/prep/analyses/export/QA/geo-audit/declination/materialize/ArcGIS/census/live-prep parity gates plus optional on-demand `tools/parity/live_dem.py` USGS validation
- [`bench/`](bench/README.md) — four-backend geodetic benchmark and map-pipeline speed comparison
- [`assets/`](docs/ASSETS.md) — banner, logo variants and social-preview artwork
- [`.github/workflows/ci.yml`](.github/workflows/ci.yml) — CI workflow (see [`docs/PARITY.md`](docs/PARITY.md#ci-vs-toolsverify_allsh))

## Quick start

### Prerequisites

- **Blood 0.0.30** (pinned; CI installs the release tarball and verifies SHA-256).
- **Clang + lld** for `wasm32-unknown-unknown` builds (`BLOOD_CC` points at clang).
- **Python 3 standard library** for fixtures/parity/harness scripts (no third-party packages).
- **Node.js** for geodetic/demo parity and the JS glue.
- Optional: **terrio 0.15.0** (fixture regeneration and fresh map-run references), PROJ
  `cs2cs` (accuracy check), `curl`/ImageMagick `magick` (live DEM/OSM/ArcGIS/Census fetch and
  declination PNG rasterization), and a local read-only `/mnt/development/landnav-maps`
  checkout (build/project/contour/OSM/prep/analyses/export/QA/declination/map-run parity).
  Scripts skip cleanly when their external requirement is absent where noted in
  [`docs/PARITY.md`](docs/PARITY.md).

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
blood test .               # 295 tests across all workspace members
sh tools/verify_all.sh     # full local validation chain (see below)
```

`tools/verify_all.sh` runs `blood check`, `blood test .`, all 19 lints, native CLI + both
WASM builds, terrio CLI/WASM parity, then when
`${LANDNAV_MAPS_ROOT:-/mnt/development/landnav-maps}/areas` exists runs build-command,
project-verify, contour/GeoPackage, OSM cache/vector, prep orchestration, analysis-stage,
export-pack, provenance/catalog/OSM-QA, geo-audit/declination, materialize, ArcGIS, Census
grid and live-prep mock-HTTP parity gates (read-only on `landnav-maps`), plus geodetic
parity, PROJ accuracy (skips if `cs2cs` absent) and declination-SVG parity (skips if maps
absent). `LANDNAV_VERIFY_SKIP_SLOW=1` skips the QA parity gate and field-pack export section;
the full default run takes about 4 minutes locally (231 s measured).

### Build the CLI

```sh
cd /mnt/development/blood-landnav
blood build landnav_kit.main -o /tmp/opencode/bin/landnav-kit
```

### Build the WASM modules

```sh
cd /mnt/development/blood-landnav
blood build adapters/landnav-geo-wasm --target wasm32-unknown-unknown --emit cdylib -o adapters/landnav-geo-wasm/landnav_geo.wasm
blood build adapters/landnav-kit-wasm --target wasm32-unknown-unknown --emit cdylib \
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
  `warp-utm`, `warp-nad83` (optional NTv2 `--grid`), `vertical-convert` (GTX), `plan-dem`
- **Vector/OSM**: `contours`, `osm vectorize`, `osm import-cache`
- **Analysis prep**: `prepare-terrain`, `prepare-viewshed`, `prepare-science`, `prep <slug>`,
  `hydro`
- **Data ingestion**: `materialize`, `fetch-arcgis`, `census-grid`
- **Geodesy/declination**: `geo utm|mgrs|dms|measure|convergence|gm|parse-latlon|wmm|wmm-date|datum|vertical`,
  `geo audit`, `declination`, `declination-svg`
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
landnav-kit hydro --in projected_dem.tif --out-dir /tmp/hydro --crs EPSG:32616  # add --intermediates for filled/fdir/stream_order/basin_label

# Analysis prep outputs (terrain, viewshed, science)
landnav-kit prepare-terrain  --root /mnt/development/landnav-maps stone_mountain --out-dir /tmp/stone
landnav-kit prepare-viewshed --root /mnt/development/landnav-maps stone_mountain --out-dir /tmp/stone
landnav-kit prepare-science  --root /mnt/development/landnav-maps rapa_nui --out-dir /tmp/rapa

# Build command stream for a landnav-maps area (36/36 fixture parity)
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

# Batch geodetic audit and declination diagrams for a landnav-maps checkout
landnav-kit geo audit --root /mnt/development/landnav-maps
landnav-kit declination --root /mnt/development/landnav-maps --out /tmp/decl

# Project materialization and data ingestion
landnav-kit materialize rapa_nui projects/rapa_nui_landnav.rgis /tmp/rapa-layers \
  --root /mnt/development/landnav-maps
landnav-kit census-grid stone_mountain_thematic_prototype \
  --root /mnt/development/landnav-maps --data-dir /tmp/census
# landnav-kit fetch-arcgis <url> <W> <S> <E> <N> <out.geojson>
```

`landnav-raster` reads classic little/big-endian single-band GeoTIFFs: strips or tiles,
uncompressed, Adobe Deflate or LZW, predictor 1/2/3 (including floating-point byte-plane
predictor 3), 8/16/32-bit integers and 32/64-bit floats, plus `GDAL_NODATA`,
`ModelPixelScale`/`ModelTiepoint`/`ModelTransformation`, and EPSG GeoKeys. It writes
uncompressed single-strip or multi-strip DEFLATE classic single-band GeoTIFFs with
`GTModelType` + EPSG GeoKeys; DEM outputs use the official 8 KiB `BLOCKYSIZE` formula and
analysis/terrain/hydro/science/feet outputs use terrio's default 64 KiB strip budget, so
GDAL/terrio block layout matches (per-strip compressed stream bytes may differ while
pixels/metadata match). The CLI rejects non-north-up rasters for terrain ops and
non-projected/rotated rasters for viewshed, matching the Field Kit's intended inputs.
`landnav-kit prep` prefers cached inputs and falls back to live DEM (Copernicus GLO-30/90,
SRTM/Skadi, USGS 3DEP) and OSM (Overpass/core API) acquisition through host `curl` when
caches are absent.

## Library overview

Every package README documents its public types/functions, CLI where applicable, capability
boundary, tests, parity status and limitations:

- **Core geodetic math**: [`landnav-geo` API and conventions](docs/GEODETIC.md),
  [CRS/datum-grid engine and policy](docs/CRS_DATUM.md),
  [`adapters/landnav-geo-wasm` JS bridge](docs/GEODETIC.md#wasm-build-and-js-bridge)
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
- **BloodGIS core foundation**: [`docs/BLOOD_GIS_PLAN.md`](docs/BLOOD_GIS_PLAN.md),
  [`packages/blood-gis/README.md`](packages/blood-gis/README.md)
- **Hosts/adapters**: [`landnav-kit`](packages/landnav-kit/README.md),
  [`landnav-geo-wasm`](adapters/landnav-geo-wasm/README.md),
  [`landnav-kit-wasm`](adapters/landnav-kit-wasm/README.md), [`demo`](demo/README.md)

## Validation and parity status

### Commands

```sh
# Workspace
blood check
blood test .                                  # 295/295 tests
blood lint landnav-geo                        # and the other package lint targets; see AGENTS.md
sh tools/verify_all.sh                        # full local chain incl. optional maps gates

# Parity harnesses
python3 tools/terrio-parity/compare.py run \
  --cmd "/tmp/opencode/bin/landnav-kit {subcommand} {args} {input} {output}" \
  --out-dir /tmp/opencode/kit-out             # 45/45 terrio cases
node demo/smoke.js --strict                   # WASM 45/45 strict
node tools/parity/run_parity.js                     # 4,372 geodetic parity checks
node tools/parity/accuracy_proj.js                  # PROJ cs2cs check (skips if unavailable)
node tools/parity/declination_svg.js                # 35/35 SVG parity (skips if maps absent)
python3 tools/parity/build_commands.py \
  --kit /tmp/opencode/bin/landnav-kit \
  --root /mnt/development/landnav-maps --all-configs   # 36/36 fixtures, 40/40 configs
python3 tools/verify/parity.py \
  --kit /tmp/opencode/bin/landnav-kit         # 36/36 audit/summary/portabilize/fixture
python3 tools/parity/contours.py --kit /tmp/opencode/bin/landnav-kit \
  --landnav-maps /mnt/development/landnav-maps # 72/72 current-config contour GPKGs exact
python3 tools/parity/osm.py --kit /tmp/opencode/bin/landnav-kit \
  --landnav-maps /mnt/development/landnav-maps # 244/244 caches, 388/388 layers
python3 tools/parity/prep.py --kit /tmp/opencode/bin/landnav-kit \
  --landnav-maps /mnt/development/landnav-maps # staged prep + all-config DEM planning
python3 tools/parity/analyses.py --kit /tmp/opencode/bin/landnav-kit \
  --landnav-maps /mnt/development/landnav-maps # fresh official Rust hydro/terrain/viewshed/science
python3 tools/parity/exports.py --kit /tmp/opencode/bin/landnav-kit \
  --landnav-maps /mnt/development/landnav-maps # science/geolibre/field packs
python3 tools/parity/qa.py --kit /tmp/opencode/bin/landnav-kit \
  --landnav-maps /mnt/development/landnav-maps # provenance/catalog/OSM QA
python3 tools/parity/geo_declination.py --kit /tmp/opencode/bin/landnav-kit \
  --landnav-maps /mnt/development/landnav-maps # 40/40 audit, 35/35 SVG+PNG
python3 tools/parity/materialize.py --kit /tmp/opencode/bin/landnav-kit \
  --landnav-maps /mnt/development/landnav-maps # GeoJSON/GPKG/DEM materialize parity
python3 tools/parity/arcgis.py --kit /tmp/opencode/bin/landnav-kit \
  --landnav-maps /mnt/development/landnav-maps # mock-server ArcGIS pagination parity
python3 tools/parity/census.py --kit /tmp/opencode/bin/landnav-kit \
  --landnav-maps /mnt/development/landnav-maps # cached CONUS census grid parity
python3 tools/parity/live_prep.py --kit /tmp/opencode/bin/landnav-kit \
  --landnav-maps /mnt/development/landnav-maps # mock-HTTP live OSM prep parity
LANDNAV_LIVE=1 python3 tools/parity/live_dem.py --kit /tmp/opencode/bin/landnav-kit \
  --landnav-maps /mnt/development/landnav-maps # optional real USGS 3DEP tile (skips offline)
python3 tools/map-run/run_map.py --slug rapa_nui \
  --kit /tmp/opencode/bin/landnav-kit --out /tmp/opencode/map-runs/rapa_nui
python3 tools/check_docs_links.py             # relative Markdown links
```

### Verified evidence (current tree)

- **Tests**: `blood test .` passes **295/295** (breakdown in
  [`docs/PARITY.md`](docs/PARITY.md#test-suite)); all package lints report 0 findings (see
  [`docs/PARITY.md`](docs/PARITY.md) for the current lint-target/CI script state).
- **Terrio terrain/viewshed parity**: **45/45** deterministic cases pass strict mode through
  both the native CLI and the zero-import WASM demo. Fixtures cover 7 inputs (2 real crops +
  synthetic nodata/ridge/valley/flat/obstacle DEMs), 10 aspect fixtures bit-identical, 4
  viewshed cases including `--md 120` crop, Byte outputs exact, Float32 tolerance abs 1e-3 /
  rel 1e-5. See [`docs/PARITY.md`](docs/PARITY.md#tolerances-and-expected-differences).
- **Geodetic parity**: **4,372/4,372** judged Rust/JS/`mgrs-convert` checks pass. The
  geodetic package has **51 tests** (behavior, shrinking properties, WMM/declination, pinned
  parity suites); PROJ 9.9.1 `cs2cs` on 40 sheet centers gives max grid-convergence error
  **5.155e-10°**, UTM forward **4.773e-9 m**, UTM inverse **5.400e-13°**. Declination SVG
  parity is **35/35** exact. `adapters/landnav-geo-wasm/landnav_geo.wasm` is **208,488 bytes**, **28 `lg_*` exports**,
  **0 imports**; see [`docs/GEODETIC.md`](docs/GEODETIC.md).
- **Map-run acceptance preflight** on official map DEMs (manual harness, read-only):
  `rapa_nui` geodetic checks pass (official audit 6/6), all six terrain modes **exact** (0
  mismatches across 173,489 cells); `stone_mountain` geodetic 6/6, aspect/TRI/roughness
  exact, slope/TPI within Float32 tolerance, hillshade 287/2,254,068 cells ±1 LSB with
  default `--byte-abs 1` (`--byte-abs 0` for strict); projected UTM obstacle viewshed exact.
  Details in [`tools/map-run/README.md`](tools/map-run/README.md).
- **Provenance/catalog/QA** (committed gate `tools/parity/qa.py`): provenance `show` 40/40
  byte-exact, `check-all`/`summary` byte/exit exact, kansas_city blocked, synthetic maxar
  blocked exact; catalog JSON/summary/`--check` byte/exit exact on the repo and temp
  partial/LFS/broken-registry repos; OSM QA 34/34 fresh official reports byte-exact and
  34/34 committed `dist/qa` reports exact; missing-GDAL, empty-data strict and
  synthetic invalid/zero-name paths exact. 10 package tests cover the pure logic.
- **Build command stream**: 36/36 committed `*_commands.txt` fixtures byte-exact and 40/40
  area configs match the official `landnav-maps` binary (`tools/parity/build_commands.py
  --all-configs`). See [`docs/BUILD_COMMANDS.md`](docs/BUILD_COMMANDS.md).
- **Verification/portabilize parity**: `verify` audit 36/36 PASS with 788 official rows
  identical (plus one passing `raster overlay paths` row per sheet), `verify-pipeline
  --commands` 36/36 stdout-identical, `summarize` 36/36 equal to the Python oracle,
  `portabilize` byte-idempotent on all 36, fixture output 36/36 byte-identical. Largest
  project (`kansas_city_property.rgis`, 131.7 MiB): direct JSON parse ~0.9–1.1 s / ~1.2 GiB
  peak RSS; verify ~1.2 s, summarize ~1.6–1.7 s, portabilize ~1.8–2.0 s. See
  [`packages/landnav-verify/README.md`](packages/landnav-verify/README.md).
- **Contours/OSM/prep/analyses/exports** (committed gates `tools/parity/contours.py`,
  `tools/parity/osm.py`, `tools/parity/prep.py`, `tools/parity/analyses.py`, `tools/parity/exports.py`; read-only on
  `landnav-maps`): 72/72 unique current-config contour GPKGs match
  schema/features/attributes/geometry blobs exactly and validate R-tree extension rows,
  shadow tables, triggers, packed tree, feature bounds and 8 bbox queries each (80 config
  outputs; 3 unreferenced legacy maps files); 244/244 `os_*.json` caches byte-exact and 388/388 vectorized GeoJSON
  layers exact (382 byte-exact + 6 `sites.geojson` semantic within 1e-12°, max 1.42e-14°);
  `dem_source.json` 40/40 configs byte-exact and staged DEM/contours/OSM exact on
  `rapa_nui`/`monte_capanne`/`slade`/`fort_sill`/`stone_mountain` (plus XML-only replay and
  CLI boundaries); fresh official Rust comparison gives `stone_mountain` hydro flow_accum
  exact / TWI 8 cells / HAND 2 cells, terrain within Float32 tolerances (6/6/18 cells),
  viewshed exact, and science `rapa_nui` rasters exact / `stone_mountain` within Float32
  tolerance (TPI 227 cells); science-pack 34/34 trees/README byte-exact + ZIP members/
  structure exact, geolibre 34/34 byte-exact, field-pack 34/34 trees/headers exact + ZIP
  members/structure exact (raw DEFLATE container bytes differ by design). Details and
  tolerances in [`docs/PARITY.md`](docs/PARITY.md).
- **Data ingestion, audit and live prep** (committed gates `tools/parity/geo_declination.py`,
  `tools/parity/materialize.py`, `tools/parity/arcgis.py`, `tools/parity/census.py`, `tools/parity/live_prep.py`):
  `geo audit` matches official human output byte/exit-exact on 40/40 configs (240 rows);
  batch `declination` matches 35/35 committed SVGs byte-exact and 35/35 fresh official PNGs
  pixel-identically (20 of 35 committed PNGs predate the current ImageMagick and are reported
  separately); `materialize` matches exit/stdout/file sets, DEM/GeoJSON bytes, contour
  GPKG schema/rows/geometry blobs and R-tree spatial queries on four sheets; `fetch-arcgis`
  matches local mock-server pagination/duplicate/error/truncation/query behavior (11 checks);
  `census-grid` reproduces cached CONUS `stone_mountain_thematic_prototype` feature count/
  order/properties/geometry structure exactly (145 features, 1450 coordinates within
  8.53e-14° of official) and has a fixture-free HIMOI regional Albers probe; development
  validation covered all six regional Albers WKT1 grids (AS/GUCNMI/HIMOI/PRUSVI/AK/CONUS,
  max coordinate diff 1.14e-13°); live OSM mock-HTTP prep checks retry/split/fallback/dedupe/
  offline replay (8 checks). Real Copernicus/SRTM raw downloads were verified pixel-exact in
  development (Mount Everest, Monte Capanne, Rapa Nui). The real USGS 3DEP historical
  `n38w084` tile (454,604,429 B, 10812×10812 Float32 LZW+predictor-3 COG) was verified
  end-to-end: legacy and `usgs_auto` prep reproduce official `dem_nad83`/`dem_wgs84`/`dem_ft`
  with 0/4,665,600 diffs, exact metadata and byte-exact `dem_source.json` (5.2 s legacy /
  7.4 s auto, 1.38–3.09 GiB peak RSS); raw tiles are not committed, so USGS decode remains
  covered by pure GDAL-generated fixtures, a synthetic tiled tile, and on-demand
  `tools/parity/live_dem.py --live` (skips by default; not in CI/`verify_all.sh`).

### Benchmarks

Clean full-pipeline comparison (`bench/map_pipeline.py`, `rapa_nui`, 1 warm-up + 6
rotated trials, raw source caches only, no network, same process
`declination -> prep -> build -> 300 DPI render`): medians legacy Python **13.910 s**,
canonical Rust **8.655 s**, Blood **8.661 s** (Python/Rust and Python/Blood **1.61×**;
Rust/Blood ~1.0×). Prep dominates (~7.7 s each); build is Python 5.21 s vs Rust 0.258 s /
Blood 0.244 s; all 6/6 trials produced identical 119-command streams, byte-identical final
PNG (`1dc0e97b…` = committed `maps/rapa_nui_full.png`), exact declination artwork, identical
vector caches and passing audits. Full tables, memory/RSS, environment hashes and raw trials
in [`bench/README.md`](bench/README.md) and
[`bench/map_pipeline_results.json`](bench/map_pipeline_results.json).

The four-backend geodetic benchmark (`bench/full.js`, results in `bench/results.json`) is
summarized in [`docs/GEODETIC.md`](docs/GEODETIC.md#benchmark); its recorded artifact sizes
predate WMM/declination SVG while the current WASM artifact is 208,488 B.

### Verification, summary and portabilize CLI

`packages/landnav-verify` ports the official project audit, structural summary and
portabilize rules in pure Blood:

```sh
landnav-kit verify --root /mnt/development/landnav-maps            # 36 audited sheets (4 prototypes skipped)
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

- `landnav-geo` (`packages/landnav-geo`), `landnav-raster`, `landnav-terrain`, `landnav-viewshed`,
  `landnav-build`, `landnav-vector`, `landnav-osm`, `landnav-hydro`, `landnav-analysis`,
  `landnav-prep`, `landnav-export`, `landnav-qa`, `landnav-verify`, `landnav-ingest`,
  `blood-gis`:
  `caps: []`, no FFI, no runtime dependencies; `verify` is a test-only dependency. Pure
  functions over owned values/bytes; `verify.property` shrinking property tests alongside
  behavior/parity tests.
- `packages/landnav-kit`: the only native host with `[.Fs, .Stdio, .Env, .Process]`
  (`Process` invokes `rustgis-cli` for non-dry-run `build`, `magick` for batch declination
  PNGs, and `curl` for live DEM/OSM fetch, `fetch-arcgis`, and Census cache downloads); all
  CLI parsing and conversions are pure modules with unit tests. It reads `landnav-maps`
  read-only in parity/acceptance flows; non-dry-run `build` writes the target `.rgis`
  project path (pass `--project` outside `landnav-maps` if it must stay untouched).
- `adapters/landnav-geo-wasm`, `adapters/landnav-kit-wasm` and `plugins/rustgis`: thin FFI
  export adapters (`Ffi { symbols: [...] }`) with helper JS glue; core packages remain
  FFI-free. Both committed WASM modules have **0 imports**.
- Full boundary/data-flow description: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

This is intentionally **not full terrio/GDAL**. Current limits include: no arbitrary
network/TLS/S3/cloud I/O beyond the host CLI's `curl`-based live DEM/OSM fetch fallback,
`fetch-arcgis` and `census-grid` downloads (Blood's `pkg/http` TLS stack is explicitly
pre-alpha/unaudited, so `curl` remains the safe host transport); no Shapefile/FileGDB; no
PNG/JPEG/WebP image codecs; no point clouds; no full EPSG catalog, arbitrary projections, auto-downloaded geoid models
or time-dependent/datum-epoch pipelines (the pure NTv2/GTX grid engine and CRS policy are
wired into grid-backed raster warps, `vertical-convert`, GeoTIFF vertical/compound keys and
`prep.dem` config, but grids must be supplied explicitly; pipeline paths otherwise remain
WGS 84/NAD83 geographic, WGS 84 UTM/UPS or the six Census regional Albers WKT1 grids);
classic single-band GeoTIFF only (no BigTIFF,
multi-band, overviews or PackBits/JPEG/WebP compression; LZW/Deflate/predictor 1/2/3
decode and official multi-strip DEFLATE blocking are supported, while per-strip compressed
stream bytes may differ from zlib/terrio); GeoPackage output covers contour/materialized
line layers with the R-tree extension/shadow tables/triggers (valid packed tree; node
clustering and container bytes differ, fixed deterministic `last_change` timestamp); the
Census reader is a read-only SQLite/GPKG subset (no general write codec); `fetch-arcgis`/
live-fetch transport errors come from `curl`; raw DEM/OSM/Census fixtures are uncommitted
(on-demand `tools/parity/live_dem.py` validates USGS; `dem_tiles.vrt` is not written); non-dry-run
`build` can save and portabilize a `.rgis` when `rustgis-cli` is on PATH; no full
cartography/warp/mosaic CRS pipeline. It is the terrio-compatible vertical slice the Field
Kit needs, with explicit failure modes for unsupported inputs. Per-subsystem limitations
are listed in the package READMEs and [`docs/`](docs/README.md).

## Project assets

Banner, logo (light/dark/icon) and social-preview assets live in [`assets/`](assets/); see
[`docs/ASSETS.md`](docs/ASSETS.md) for the inventory, dimensions, referenced usages and
provenance notes.

## License

MIT. See [`LICENSE`](LICENSE); third-party notices, copyright lines and license texts are in
[`NOTICE`](NOTICE), [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) and
[`LICENSES/`](LICENSES/).
