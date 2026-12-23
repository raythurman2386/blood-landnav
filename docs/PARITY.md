# Parity, testing and benchmarks

This page records how the workspace is validated, the exact evidence currently in the tree,
and the honest differences/limits behind the parity numbers. See
[`tools/terrio-parity/README.md`](../tools/terrio-parity/README.md),
[`tools/verify/README.md`](../tools/verify/README.md),
[`tools/map-run/README.md`](../tools/map-run/README.md),
[`parity/README.md`](../parity/README.md) and [`bench/README.md`](../bench/README.md) for the
harness details.

## Test suite

`blood test .` at the workspace root currently reports **223** tests passed, 0 failed. Breakdown
by workspace member/package:

| Package | Test files | Count |
|---|---|---:|
| `landnav-geo` (root) | `landnav_geo_tests`, `geomag_tests`, `parity_tests`, `property_tests` | 40 |
| `landnav-raster` | `landnav_raster_tests`, `prep_tests`, `property_tests` | 23 |
| `landnav-terrain` | `dem_tests`, `dem_property_tests`, `science_tests`, `warp_tests` | 25 |
| `landnav-viewshed` | `viewshed_tests`, `viewshed_parity_tests` | 12 |
| `landnav-build` | `landnav_build_tests` | 10 |
| `landnav-vector` | `contour_tests`, `polygonize_tests`, `gpkg_tests` | 21 |
| `landnav-osm` | `landnav_osm_tests` | 12 |
| `landnav-hydro` | `landnav_hydro_tests` | 8 |
| `landnav-analysis` | `analysis_tests` | 7 |
| `landnav-prep` | `landnav_prep_tests` | 5 |
| `landnav-export` | `landnav_export_tests` | 8 |
| `landnav-qa` | `landnav_qa_tests` | 10 |
| `landnav-verify` | `landnav_verify_tests` | 12 |
| `landnav-kit` | `kit_tests`, `prep_tests`, `osm_cli_tests`, `prepare_cli_tests` | 26 |
| `landnav-kit-wasm` | `landnav_kit_wasm_tests` | 4 |
| **Total** | | **223** |

Blood may execute a subset fresh and report the rest cached depending on the store; the
reported pass count is 223/223. Lints for all 16 package names (including `landnav-geo.wasm`,
`landnav-prep`, `landnav-export` and `landnav-qa`) report 0 findings. `blood check` is
clean; both CI and `tools/verify_all.sh` lint all 16 targets.

## Validation gates

| Gate | Command | Current result / evidence |
|---|---|---|
| Workspace check/tests | `blood check`; `blood test .` | clean; 223/223 pass |
| Package lints | `blood lint <16 package names>` | 0 findings; both CI and `tools/verify_all.sh` lint all 16 targets |
| Native/WASM builds | see [`DEVELOPMENT.md`](DEVELOPMENT.md) | CLI builds; `landnav_geo.wasm` 186,930 B, 28 `lg_*` exports, 0 imports; `demo/landnav_kit.wasm` 341,599 B, 10 `lk_*` exports, 0 imports |
| Terrio CLI parity | `python3 tools/terrio-parity/compare.py run --cmd "<kit> {subcommand} {args} {input} {output}" ...` | **45/45** cases pass; 7 inputs; includes 4 viewshed cases (`--md 120` crop), 10 aspect fixtures bit-identical |
| WASM demo smoke/parity | `node demo/smoke.js --strict` | **45/45** cases pass; glue checks (`info`/`parseTiff`, `-1`, `-2`) pass |
| Geodetic parity | `node parity/run_parity.js` | **4,050/4,050** judged checks (0 failures) |
| PROJ accuracy | `node parity/accuracy_proj.js` | on 33 sheet centres vs PROJ 9.9.1 `cs2cs`: convergence max 5.155e-10°, UTM fwd max 4.773e-9 m, inverse max 5.400e-13° (skips if `cs2cs` unavailable) |
| Declination SVG parity | `node parity/declination_svg.js` | **28/28** SVG files exact (skips if `landnav-maps` checkout absent) |
| Build command fixtures | `python3 parity/build_commands.py --kit <kit> --root <maps>` | **29/29** `*_commands.txt` byte-exact; with `--all-configs` **33/33** configs match official binary |
| Project verify parity | `python3 tools/verify/parity.py --kit <kit>` | audit 29/29 (637 rows equal + extra raster row each), commands 29/29, summarize 29/29, portabilize 29/29, fixture 29/29 |
| Map-run acceptance | `python3 tools/map-run/run_map.py --slug <slug> --kit <kit> ...` | manual harness; preflight results below |
| Three-way map build | `python3 tools/map-run/three_way.py --kit <kit> --slugs ...` (or `--all --render`) | manual harness comparing legacy Python, pure Rust and Blood/RustGIS command streams/projects/timings/PNG output; needs `rustgis-cli`; not in `verify_all.sh`/CI. Latest 29-sheet run: [`bench/three_way_results.md`](../bench/three_way_results.md) — all exact/identical, build totals 207.53 s / 37.49 s / 31.27 s |
| Markdown docs links | see [`DEVELOPMENT.md`](DEVELOPMENT.md#documentation-link-check) | all relative links resolve |

Parity metrics recorded from development validation (not all have standalone `verify_all.sh`
gates because they need read-only `landnav-maps` data or precomputed expectations):

- Contours: 58/58 committed contour GeoPackages match feature/coordinate/geometry blobs
  exactly.
- OSM: 195/195 `os_*.json` cache files byte-exact; 305/311 committed GeoJSONs byte-exact,
  remaining six differ only by ≤2 ULP in Python-compensated averaged `sites` points.
- Hydrology vs fresh official Rust `stone_mountain`: flow_accum bit-exact, TWI 4 cells/ULP,
  HAND 1 cell/ULP, stats byte-exact, streams/basins properties/counts exact, coordinates
  ≤3e-14°.
- Analysis vs fresh official Rust: `stone_mountain` viewshed raster exact, viewshed/terrain
  stats byte-exact, cliffs 77/77, depressions 257/257, coordinates ≤2.8e-14°; science
  `rapa_nui` exact, `stone_mountain` ≤227 cells/ULP.
- Export (`landnav-export`): 8 pure tests cover Python-style formatting/u64 JSON, provenance
  registry resolution, deterministic ZIP structure/member content, science-pack README,
  GeoLibre 0.2.0 build/validation and field-pack path/manifest/checksum/rewrite/README; host
  CLI parser test `parse export commands and defaults`. No external parity gate script yet.
- QA (`landnav-qa`): 10 pure tests cover JSON/Python constants, registry validation,
  provenance/families/optional/derived/gate, check-all semantics, catalog build/invariants/
  fast scanner/LFS/fallback, GeoJSON invalid geometry counts, QA names/fail-vs-warn and
  TIFF/report helpers. Recorded scratch parity: provenance show 33/33 byte-exact,
  check-all/summary byte-exact, catalog JSON/summary/`--check` byte-exact on repo and temp
  partial/LFS/broken-registry repos, OSM QA 27/27 fresh and 26/27 committed `dist/qa`
  reports byte-exact (committed `mount_everest` predates a layer reduction; fresh matches).
  No committed gate script yet; see `docs/QA.md`.
- Prep (`landnav-prep`): 5 pure tests cover prep options/contours/plan mask, stage filters +
  standalone analysis defaults, invalid prep field errors, offline DEM sea/source plan and a
  tiny hydro warp+compute case; host `prep` parser/flag tests in `kit_tests`/`prep_tests`.
  No committed external parity gate yet.
- DEM prep: feet 0 diff on `slade`/`fort_sill`; clamp-sea 0 diff on
  `monte_capanne`/`rapa_nui`; HGT 0 diff on five areas; `warp-nad83` 19/19 pixel-exact;
  `warp-utm` bilinear bit-identical to terrio/GDAL; offline `plan-dem` 11/11
  `dem_source.json` byte-exact.

## Tolerances and expected differences

- Terrio parity (`tools/terrio-parity/compare.py`): metadata exact except `geo_transform`
  abs tol 1e-9; Byte/Int outputs exact (0/0); Float32 abs 1e-3 + rel 1e-5; Float64 abs 1e-6 +
  rel 1e-9. `compare.py run` strict exits 0.
- Map-run: default Byte hillshade tolerance is ±1 LSB (`--byte-abs 1`, used for
  `stone_mountain` where 287/2,254,068 cells differ by 1; pass `--byte-abs 0` for strict
  exactness). Float32 comparison uses the compare.py Float32 tolerance. `rapa_nui` six modes
  are exact (0 mismatches across 173,489 cells); `stone_mountain` aspect/TRI/roughness exact,
  slope/TPI within Float32 tolerance.
- Geodetic: 4,050/4,050 checks pass with explicit per-group tolerances (sheet UTM 1 m,
  printed convergence 1e-4°, mgrs-convert edges 1e-5 m / 1e-8°, JS helpers 1e-4 m / 1e-7° /
  1e-3 m²). Known expected differences: MGRS p11 boundary ±1 µm last digit on ~9/20,051
  20k-stress points due to sub-2 nm pure-math vs libm math; near-antipodal haversine /
  huge polygon relative tolerances; `gobekli`/`gobekli_adventure` config G-M 5.9 vs
  decl−conv 5.85 rounding (audit allows 0.06°); PROJ accuracy above.
- OSM six GeoJSONs: ≤2 ULP in averaged `sites` points (Python float compensation order).
- Build config validation: only valid command streams and typed pure-validation tests are
  parity-pinned; `.rgis` save/portabilize is a host step not implemented by this port.

## CI vs `tools/verify_all.sh`

`.github/workflows/ci.yml` (Ubuntu, pinned Blood 0.0.19, Clang/lld, no `landnav-maps`
checkout) runs:

1. `blood pkg fetch`, `blood check`, `blood test .`
2. lints for all 16 package names (`landnav-geo`, `landnav-geo.wasm`, `landnav-raster`,
   `landnav-terrain`, `landnav-viewshed`, `landnav-build`, `landnav-vector`, `landnav-osm`,
   `landnav-hydro`, `landnav-analysis`, `landnav-verify`, `landnav-export`, `landnav-qa`,
   `landnav-prep`, `landnav_kit`, `landnav-kit-wasm`)
3. builds `landnav_geo.wasm`, `demo/landnav_kit.wasm` (to `demo/`), and `landnav-kit` CLI
4. native CLI terrio parity (`compare.py run`)
5. `node parity/run_parity.js`
6. `node demo/smoke.js --strict`

`tools/verify_all.sh` adds local-only gates when
`/mnt/development/landnav-maps/areas` exists (override with `LANDNAV_MAPS_ROOT`):
`parity/build_commands.py` (29 fixtures) and `tools/verify/parity.py`; it also runs
`node parity/accuracy_proj.js` and `node parity/declination_svg.js` (both skip cleanly when
their external requirements are absent), builds into `$LANDNAV_VERIFY_TMP` instead of the
tree, lints all 16 targets as above, and does not pass `--all-configs` to build parity.
Neither CI nor `verify_all` runs the manual `tools/map-run` acceptance harness or the
`bench/*` drivers.

## Benchmarks

- Geodetic 4-backend matrix (`bench/full.js`, `bench/results.json`, full table in
  [`bench/README.md`](../bench/README.md)): representative numbers are in
  [`GEODETIC.md`](GEODETIC.md#benchmark). The `bench/results.json` artifact sizes (e.g. WASM
  114,620 B) were recorded before WMM/declination-SVG were added; the current
  `landnav_geo.wasm` is 186,930 B (see `GEODETIC.md`).
- Map-pipeline comparison (`bench/map_pipeline.py`,
  `bench/map_pipeline_results.json`): legacy Python prep+build+export 5.649 s vs canonical
  Rust 0.543 s on `rapa_nui` (10.4x), and 14.953 s vs 5.394 s on `stone_mountain` (2.8x).
  Current Blood overlapping compute (geodetic helpers + six terrain modes, no cartography):
  0.071 s / 0.992 s. Full stage tables and caveats are in
  [`bench/README.md`](../bench/README.md).
- Benchmarks are machine/Node-version dependent; reproduce with the drivers rather than
  treating numbers as guarantees.
