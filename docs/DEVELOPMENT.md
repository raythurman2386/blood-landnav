# Development workflow and contributing

## Prerequisites

- **Blood 0.0.26** (the pinned toolchain; CI downloads `blood-0.0.26-linux-x86_64.tar.gz`
  from the anomalyco/blood release and checks `SHA256SUMS.txt`).
- **Clang + lld** for `wasm32-unknown-unknown` builds (`BLOOD_CC` points at clang).
- **Python 3 stdlib** for `tools/terrio-parity`, `tools/map-run`, `tools/verify`, and
  `tools/parity/*.py`; no third-party Python packages required.
- **Node.js** for geodetic/demo parity and JS glue; `demo/landnav_kit.wasm` and fixtures are
  committed.
- Optional: **terrio 0.15.0** on PATH (fixture regeneration, fresh map-run references);
  **PROJ `cs2cs` 9.9.1** (accuracy check); a local read-only
  `/mnt/development/landnav-maps` checkout (build/project/contour/OSM/prep/analyses/export/
  QA/declination parity, map-run). `tools/parity/accuracy_proj.js`, `tools/parity/declination_svg.js`,
  `tools/parity/analyses.py` and the new maps parity gates skip cleanly (exit 0 with `SKIP:`) when
  their external requirement is absent.

## Toolchain environment

Generic: put the pinned Blood toolchain and Clang on `PATH` and set `BLOOD_CC` to clang; if
Blood needs a writable home, set `HOME` to a dedicated directory and use absolute paths under
it (do not rely on `~` because `HOME` may be overridden).

Local `/tmp/opencode` layout used in this workspace:

```sh
export PATH=/tmp/opencode/blood-toolchain:/tmp/opencode/clang-root/bin:$PATH
export LD_LIBRARY_PATH=/tmp/opencode/clang-root/usr/lib64
export BLOOD_CC=/tmp/opencode/clang-root/bin/clang
export HOME=/tmp/opencode/blood-home
```

Blood 0.0.26 docs ship with the toolchain (`share/guide/`, or run `blood guide`); source tag is `v0.0.26`.

## Repository layout

- Pure libraries: `packages/landnav-*` and `packages/blood-gis` (each with `package.blood`,
  README, source modules and sibling tests).
- Native CLI host: `packages/landnav-kit` (only package with `[.Fs, .Stdio, .Env, .Process]`).
- WASM adapters: `adapters/landnav-geo-wasm` (`landnav-geo.wasm`, JS glue, committed
  `landnav_geo.wasm`) and `adapters/landnav-kit-wasm` (`landnav-kit-wasm`).
- Plugin adapter: `plugins/rustgis`; standalone desktop workspace: `apps/landnav-studio`.
- Development tooling: `tools/parity`, `tools/scientific-conformance`, `tools/verify`,
  `tools/map-run`, `tools/county-map`, `tools/terrio-parity`, `tools/verify_all.sh`,
  `tools/check_docs_links.py`; shared assets in `bench/`, `demo/`, `docs/`, `assets/`.

## Core commands

```sh
cd /mnt/development/blood-landnav
blood pkg fetch
blood check
blood test .                         # 294/294 workspace tests (some cached)
sh tools/verify_all.sh               # full local validation chain
```

Lints (all 19 package names; run each `blood lint <name>`):

```text
landnav-geo  landnav-geo.wasm  landnav-raster  landnav-terrain  landnav-viewshed
landnav-build  landnav-vector  landnav-osm  landnav-hydro  landnav-analysis
landnav-prep  landnav-export  landnav-qa  landnav-verify  landnav-ingest  blood-gis
landnav_kit  landnav-kit-wasm  blood_rustgis_plugin
```

Both CI and `tools/verify_all.sh` list all 19 lint targets.

Builds:

```sh
blood build landnav_kit.main -o /tmp/opencode/bin/landnav-kit
blood build adapters/landnav-geo-wasm --target wasm32-unknown-unknown --emit cdylib -o adapters/landnav-geo-wasm/landnav_geo.wasm
blood build adapters/landnav-kit-wasm --target wasm32-unknown-unknown --emit cdylib \
  -o demo/landnav_kit.wasm
```

Note: rebuilding the WASM artifacts updates the committed binary sizes; parity scripts and
the demo use the built files, so rebuild both when core code changes. `tools/verify_all.sh`
builds into `${LANDNAV_VERIFY_TMP:-/tmp/opencode/landnav-verify}/bin` to avoid dirtying the
tree, but `demo/smoke.js` and `tools/parity/run_parity.js` default to the committed
`demo/landnav_kit.wasm` and `adapters/landnav-geo-wasm/landnav_geo.wasm` respectively (run
them after rebuilding, or point `tools/parity/run_parity.js` at the fresh file).

## CI vs local verification

`.github/workflows/ci.yml` runs on push to `main`, pull requests and manual dispatch with
Ubuntu, pinned Blood 0.0.26 and Clang/lld: `blood pkg fetch`, `blood check`, `blood test .`,
the 19 lint targets (including `landnav-export`/`landnav-qa`/`landnav-prep`/
`landnav-ingest`/`blood-gis`), the geo + kit WASM builds, the kit CLI build, CLI terrio parity, geodetic
parity (`node tools/parity/run_parity.js`), and strict demo smoke (`node demo/smoke.js --strict`).

`tools/verify_all.sh` locally adds the `landnav-maps`-dependent gates when
`${LANDNAV_MAPS_ROOT:-/mnt/development/landnav-maps}/areas` exists:
`tools/parity/build_commands.py` (36/36 fixtures; run `--all-configs` manually for 40/40 configs),
`tools/verify/parity.py` (audit/summarize/portabilize/fixture), and `tools/parity/contours.py`,
`tools/parity/osm.py`, `tools/parity/prep.py`, `tools/parity/analyses.py`, `tools/parity/exports.py`,
`tools/parity/qa.py`, `tools/parity/geo_declination.py`, `tools/parity/materialize.py`, `tools/parity/arcgis.py`,
`tools/parity/census.py`, `tools/parity/live_prep.py` (read-only on maps; skip cleanly when their
checkout/official oracle is absent except build/verify which report missing inputs). It also
runs `node tools/parity/accuracy_proj.js` and `node tools/parity/declination_svg.js`. Set
`LANDNAV_VERIFY_SKIP_SLOW=1` to skip the QA parity gate and the field-pack export section
(the full default run takes ~4 minutes locally, 231 s measured). Neither CI nor `verify_all.sh` runs
`tools/map-run/run_map.py` or `bench/` drivers; those are manual acceptance/benchmark tools.

## Capability rules (must preserve)

- Pure kernel packages (`landnav-geo`, `landnav-raster`, `landnav-terrain`,
  `landnav-viewshed`, `landnav-build`, `landnav-vector`, `landnav-osm`, `landnav-hydro`,
  `landnav-analysis`, `landnav-prep`, `landnav-export`, `landnav-qa`, `landnav-verify`,
  `landnav-ingest`, `blood-gis`) remain `caps: []`, FFI-free, no runtime deps; `verify` is test-only.
- `packages/landnav-kit` is the only native host with `[.Fs, .Stdio, .Env, .Process]`;
  keep parsers and conversions pure and tested. `.Process` is used only for host tools:
  `rustgis-cli` (non-dry-run `build`), `magick` (batch declination PNGs), and `curl` (live
  DEM/OSM fetch, `fetch-arcgis`, Census cache download).
- `adapters/landnav-geo-wasm`, `adapters/landnav-kit-wasm` and `plugins/rustgis` are the only
  packages with `ffi: Ffi { symbols: [...] }`; `@export` functions only there.
- Never edit `/mnt/development/landnav-maps` from this repository; viewer integration stays
  plan-only in [`INTEGRATION_PLAN.md`](INTEGRATION_PLAN.md) until reviewed.
- Do not weaken parity tolerances to hide differences. Keep terrio fixtures static and
  reproducible; document intentional differences.
- Do not commit/tag/publish without review.
- Preserve SPDX headers in `.blood` files and keep `NOTICE`, `THIRD_PARTY_NOTICES.md` and
  `LICENSES/` in sync when updating a ported module (see `THIRD_PARTY_NOTICES.md` §6).

## Fixtures and parity harnesses

- Terrio fixtures: `cd tools/terrio-parity && python3 generate_fixtures.py` requires
  `terrio 0.15.0`; then `python3 compare.py self-check` and
  `python3 compare.py run --cmd "<kit> {subcommand} {args} {input} {output}" --out-dir ...`.
  The committed fixtures are static and need no network/terrio to compare.
- Geodetic fixtures: `sh tools/parity/refresh.sh /mnt/development/landnav-maps` rebuilds the Rust
  oracle, regenerates fixtures + `parity_tests.blood`, rebuilds WASM and runs parity.
  `node tools/parity/run_parity.js`, `node tools/parity/stress.js`, `node tools/parity/accuracy_proj.js`,
  `node tools/parity/declination_svg.js`.
- Build fixtures: `python3 tools/parity/build_commands.py --kit <kit> --root <maps>
  [--all-configs] [--via-env]`.
- Project verify: `python3 tools/verify/parity.py --kit <kit> --root <maps> --work <tmp>`.
- Maps parity gates: `python3 tools/parity/{contours,osm,prep,analyses,exports,qa,geo_declination,
  materialize,arcgis,census,live_prep}.py --kit <kit> --landnav-maps <maps> [--work <tmp>]
  [--keep-work]` (shared options/helpers in `tools/parity/parity_common.py`; see
  `tools/parity/README.md` and `docs/PARITY.md`).
- Optional real DEM validation: `LANDNAV_LIVE=1 python3 tools/parity/live_dem.py --kit <kit>
  --landnav-maps <maps> [--work <tmp> --keep-work | --tile PATH]` downloads/uses the real
  historical `slade` USGS 3DEP `n38w084` tile (454,604,429 B, MD5 checked), runs `prep --only
  dem`, and compares `dem_nad83`/`dem_wgs84`/`dem_ft` against committed `slade`; without
  `--live`/`LANDNAV_LIVE=1` it prints `SKIP` and exits 0 (not in CI/`verify_all.sh`).
- Map acceptance: `python3 tools/map-run/run_map.py --slug <slug> --kit <kit>
  --out <dir>` (read-only on maps; optional `--viewshed` with a projected DEM); three-way
  Python/Rust/Blood build comparison: `python3 tools/map-run/three_way.py --kit <kit>
  --slugs ... [--render]` (needs `rustgis-cli`; manual, not in `verify_all.sh`).
- Benchmarks: see [`bench/README.md`](../bench/README.md) for the full 4-backend and
  map-pipeline commands.

## Documentation link check

A Python-stdlib relative-link check is included as `tools/check_docs_links.py`:

```sh
python3 tools/check_docs_links.py           # scans README.md, AGENTS.md, CHANGELOG.md,
                                            # docs/*.md, package/adapter/plugin/tool READMEs,
                                            # demo/parity/bench READMEs
```

It resolves Markdown links and images relative to each file and verifies target existence
(skipping `http(s):`/`mailto:`/pure-anchor links). Run it after documentation edits.

## Package addition / code conventions

- Add a workspace member to `workspace.blood`, declare `package.blood` with `caps: []`
  (unless it is a host/adapter), `test_deps: [Dep { name: "verify", source: .Blood }]`, and a
  README with purpose, public API/types, CLI (if any), capability boundary, tests, parity
  status and limitations.
- Blood has no `impl Type { ... }`; methods are free functions like
  `pub fn Utm.hemisphere(u: Utm) -> str`; owned values are returned where Rust would borrow.
- Keep parity-related arithmetic order explicit and document Float32/ULP/nodata behavior.
- Update [`CHANGELOG.md`](../CHANGELOG.md), [`AGENTS.md`](../AGENTS.md) and relevant docs when
  adding packages/commands/tests/fixtures.
