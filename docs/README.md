# LandNav Field Kit documentation

This directory complements the top-level [`README.md`](../README.md) and the per-package
READMEs. All pages describe the current working tree of `/mnt/development/blood-landnav`
only; features not present in the source are not documented as available.

## Start here

| Page | What it covers |
|---|---|
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | Repository layout, package graph, `caps: []` / FFI boundary, I/O ownership, data flow |
| [`CLI.md`](CLI.md) | Complete `landnav-kit` command/option reference |
| [`PARITY.md`](PARITY.md) | Tests, parity fixtures, tolerances, validation gates, CI vs `verify_all.sh` |
| [`SCIENTIFIC_CONFORMANCE.md`](SCIENTIFIC_CONFORMANCE.md) | Independent analytic/differential scientific harness, measured errors/tolerances, fuzzing, known differences |
| [`DEVELOPMENT.md`](DEVELOPMENT.md) | Repository layout, toolchain setup, local `/tmp/opencode` environment, build/lint/test workflow, fixture regeneration |
| [`ASSETS.md`](ASSETS.md) | Banner, logo variants and social-preview inventory/provenance |

## Subsystem guides

| Page | What it covers |
|---|---|
| [`GEODETIC.md`](GEODETIC.md) | `landnav-geo`: UTM/UPS, MGRS, DMS, convergence, G-M/mils, WMM declination + uncertainty, declination SVG/batch host commands, `geo audit`, measure helpers, geodetic parity/benchmarks, `landnav_geo.wasm` |
| [`CRS_DATUM.md`](CRS_DATUM.md) | `landnav-geo`: pure NTv2 (`.gsb`) and GTX grid parsers/bilinear transforms, explicit horizontal/vertical CRS policy, typed `MissingGrid`/`Unsupported`/`OutOfBounds` errors, sub-metre claim rules, `geo datum`/`geo vertical` CLI, citations and scope/limitations; raster/GeoTIFF/`prep` wiring, `warp-* --grid`/`vertical-convert`, real-grid validation |
| [`RASTER.md`](RASTER.md) | `landnav-raster`: raster model, classic GeoTIFF reader/writer, DEM prep (clamp/feet/translate/HGT), source planning, VRT/mosaic, warps |
| [`TERRAIN.md`](TERRAIN.md) | `landnav-terrain`, `landnav-viewshed`, `landnav-analysis`, `landnav-hydro`: terrain metrics, science pack, viewshed, prep outputs, hydrology |
| [`OSM_VECTOR.md`](OSM_VECTOR.md) | `landnav-vector` and `landnav-osm`: contours, polygonize, GeoJSON, GeoPackage writers, OSM XML/cache planning/vectorization, host live fetch |
| [`EXPORT.md`](EXPORT.md) | `landnav-export`: science pack, GeoLibre project format 0.2.0, field delivery pack, deterministic ZIP, provenance/formatting helpers |
| [`QA.md`](QA.md) | `landnav-qa`: provenance registry/show/check-all/summary, sheet/delivery catalog, OSM/vector QA reports, embedded SQLite/GPKG metadata reader |
| [`PREP.md`](PREP.md) | `landnav-prep` + `landnav-kit prep`: staged prep planning/orchestration with cache-first live DEM/OSM host fetchers (DEM, contours, OSM, census, hydro, terrain, viewshed, science) |
| [`BUILD_COMMANDS.md`](BUILD_COMMANDS.md) | `landnav-build`: pure build command-stream port and `landnav-kit build` |
| [`VERIFY.md`](VERIFY.md) | `landnav-verify`: project audit, summary/diff, fixture gate, portabilize, JSON parser |
| [`WASM_SPIKE.md`](WASM_SPIKE.md) | WASM feasibility findings and ABI decisions (historical spike notes; current sizes in README/package docs) |
| [`INTEGRATION_PLAN.md`](INTEGRATION_PLAN.md) | Proposed, unapplied additive viewer integration into `landnav-maps` |
| [`OPENGEOS_COMPARISON.md`](OPENGEOS_COMPARISON.md) | OpenGeos ecosystem comparison, scientific-accuracy gaps, prioritized must-haves, licensing cautions and sources |
| [`BLOOD_GIS_PLAN.md`](BLOOD_GIS_PLAN.md) | BloodGIS architecture, accuracy charter, licensing audit and phased roadmap for the pure-Blood GIS core |

## Package READMEs

- [`packages/landnav-geo`](../packages/landnav-geo/README.md) and [`GEODETIC.md`](GEODETIC.md)
- [`packages/landnav-raster`](../packages/landnav-raster/README.md)
- [`packages/landnav-terrain`](../packages/landnav-terrain/README.md)
- [`packages/landnav-viewshed`](../packages/landnav-viewshed/README.md)
- [`packages/landnav-build`](../packages/landnav-build/README.md)
- [`packages/landnav-vector`](../packages/landnav-vector/README.md)
- [`packages/landnav-osm`](../packages/landnav-osm/README.md)
- [`packages/landnav-hydro`](../packages/landnav-hydro/README.md)
- [`packages/landnav-analysis`](../packages/landnav-analysis/README.md)
- [`packages/landnav-prep`](../packages/landnav-prep/README.md)
- [`packages/landnav-export`](../packages/landnav-export/README.md)
- [`packages/landnav-qa`](../packages/landnav-qa/README.md)
- [`packages/landnav-verify`](../packages/landnav-verify/README.md)
- [`packages/landnav-ingest`](../packages/landnav-ingest/README.md)
- [`packages/blood-gis`](../packages/blood-gis/README.md)
- [`packages/landnav-kit`](../packages/landnav-kit/README.md)
- [`adapters/landnav-geo-wasm`](../adapters/landnav-geo-wasm/README.md)
- [`adapters/landnav-kit-wasm`](../adapters/landnav-kit-wasm/README.md)

## Supporting tools

- [`demo/README.md`](../demo/README.md) — offline browser Field Kit and JS glue/API
- [`tools/terrio-parity/README.md`](../tools/terrio-parity/README.md) — 45 terrio 0.15.0 reference cases, tolerances and harness
- [`tools/scientific-conformance/README.md`](../tools/scientific-conformance/README.md) — independent analytic/differential conformance, property and fuzz harness
- [`tools/verify/README.md`](../tools/verify/README.md) — `landnav-verify` parity gate
- [`tools/map-run/README.md`](../tools/map-run/README.md) — repeatable map-level acceptance harness
- [`tools/county-map/README.md`](../tools/county-map/README.md) — county sheet planner/validator for the Blood `county` profile
- [`tools/parity/README.md`](../tools/parity/README.md) — geodetic parity/stress/PROJ/declination-SVG/build-command harness and read-only `landnav-maps` parity gates
- [`bench/README.md`](../bench/README.md) — geodetic matrix and map-pipeline speed comparisons
- [`AGENTS.md`](../AGENTS.md) — concise operating rules for future agents
- [`CHANGELOG.md`](../CHANGELOG.md) — capability summary by package/area
