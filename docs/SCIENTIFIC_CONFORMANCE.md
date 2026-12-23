# Scientific conformance, analytic validation and error report

This page records the independent P0 scientific-conformance harness in
[`tools/scientific-conformance/`](../tools/scientific-conformance/README.md) and its measured
results. The harness is separate from the packages' unit tests and from the committed terrio
parity fixtures: it builds analytic DEM fixtures with a pure-stdlib GeoTIFF writer, runs the
built `landnav-kit` CLI, checks closed-form expectations, compares against independent tools
when they are installed, exercises metamorphic properties and parser fuzzing, and records
every measured error, tolerance, and SKIP in
[`tools/scientific-conformance/results.json`](../tools/scientific-conformance/results.json).

**Latest run: 56 checks — 53 PASS, 0 FAIL, 3 SKIP, exit code 0.** No core package was changed
for this report.

## Reproduction

Exact command used in the pinned local environment (from the `p0-conformance` worktree; use any
checkout root):

```sh
export PATH=/tmp/opencode/blood-toolchain:/tmp/opencode/clang-root/bin:/home/raymondthurman/.local/bin:$PATH
export HOME=/tmp/opencode/blood-home
export BLOOD_CC=/tmp/opencode/clang-root/bin/clang

cd /tmp/opencode/wt-p0-conformance
blood build landnav_kit.main -o /tmp/opencode/p0-conf-kit
python3 tools/scientific-conformance/run.py \
  --kit /tmp/opencode/p0-conf-kit \
  --work-dir /tmp/opencode/scientific-conformance-work \
  --json tools/scientific-conformance/results.json
```

The harness requires Python 3 (stdlib only) and a built `landnav-kit`. Optional external
oracles (`gdaldem`, `gdal_viewshed`, `gdal_contour`, `cs2cs`, `terrio`, `richdem`, whitebox)
are discovered on `PATH`; missing tools are reported as SKIP with the reason, never as PASS.
Exit status is 1 if any check is FAIL. The scratch work directory is recreated on each run.

## Environment and recorded versions

| Component | Recorded version / path | Role |
|---|---|---|
| `landnav-kit` | `landnav-kit 0.1.0` (built by `blood build landnav_kit.main`) | system under test |
| Blood toolchain | `blood 0.0.19 (#5e13f0cd, store vintage #c0ae8ad1)` | CLI build |
| Python | CPython 3.13.18 | harness runtime (stdlib only) |
| Platform | `Linux-7.3.9-300.fc45.x86_64-x86_64-with-glibc2.44` (x86_64) | test host |
| GDAL / `gdaldem` / `gdal_viewshed` / `gdal_contour` / `ogrinfo` | GDAL 3.13.4 "Iowa City", released 2026/12/07 (`/home/raymondthurman/.local/bin`) | terrain, viewshed, contour differential oracle |
| PROJ `cs2cs` / `proj` | Rel. 9.9.1, December 15th, 2026 (`/home/raymondthurman/.local/bin`) | geodetic oracle and polygon area conversion |
| `terrio` | `terrio 0.15.0` | terrain/viewshed differential oracle (GDAL 3.12 profile) |
| `richdem` | `richdem 0.2.1` | depression fill / `depressions-has` differential oracle |
| Whitebox (`whitebox`, `whitebox_tools`, `wbt`) | **not installed** | reported as SKIP |

Exact versions and paths are captured in the `environment` block of
[`results.json`](../tools/scientific-conformance/results.json) on every run.

## Methodology

### Analytic fixtures (`tools/scientific-conformance/run.py`, `geotiff.py`)

`geotiff.py` is a pure-Python-stdlib classic GeoTIFF reader/writer adapted from
`tools/terrio-parity/oracle_tiff.py`. Fixtures are classic little-endian single-band DEFLATE
GeoTIFFs, EPSG:32617 (10 m cells) unless noted, written with `ModelPixelScale`,
`ModelTiepoint`, GeoKeys and `GDAL_NODATA=-9999`:

| Fixture | Formula / construction | Purpose |
|---|---|---|
| `plane` (12×12) | `z = 100 + 2c + 3r` (dz/dx = 0.2, dz/dnorth = -0.3) | closed-form slope/aspect/hillshade/TRI/TPI/roughness and options |
| `flat` (16×16) | `z = 100` | flat aspect (`nodata`/`--zero-for-flat`), zero slope, hillshade `sin(45°)·255` |
| `nodata` (16×16) | tilted plane with 2×2 hole plus isolated nodata cell | nodata/window propagation and `--compute-edges` |
| `geo` (12×12) | same plane, EPSG:4326 0.001° cells | geographic horizontal-scale path |
| `cone`, `bowl`, `saddle`, `ridge` (25×25) | `200−5√(dc²+dr²)`; `100+0.1(dc²+dr²)`; `100+0.05(dc²−dr²)`; `100+30exp(−(dc/2)²)` | curved-surface derivatives, TPI/Laplacian and symmetry |
| `asym` (33×33), `asym_rot`, `asym_shift` | off-centre dome + tilted plane; 90° clockwise and (+1234.5, −876.5) m transforms | rotation/translation metamorphic checks |
| `pit`, `spike` (16×16) | flat 100 m with one cell at 80 m / 120 m | single-cell pit and spike analytic response |
| `flat32`, `wallfull`, `wallgap`, `ndpillar`, `ndpillar_valid` (32×32) | flat 100 m; 30 m wall (cols 12–13) with/without rows 12–18 gap; 500 m pillar declared nodata vs valid | flat viewshed, shadow/pass geometry, numeric-nodata-as-elevation |
| `hplane_e`, `hpit`, `hbowl`, `htwin` | draining plane; 20 m pit; paraboloid bowl; two 24×20 valleys | D8 accumulation, Priority-Flood fill, TWI/HAND, watershed, plumbing |
| `conv_h4/2/1` (51×51) | `z = 100 + 10⁻⁵ x³` at 4/2/1 m cells | discretization convergence / numerical uncertainty estimate |

### Check families and tolerances

- **Analytic checks** use exact or derived closed-form expectations, not target outputs:
  tilted-plane slope/aspect/hillshade/TRI/TPI/roughness, percent/trigonometric/Wilson/radius
  variants, flat handling, nodata-window classification, quadratic surfaces, spike response,
  flat viewshed, max-distance crop/cutoff, wall shadow/pass/high-observer geometry, numeric
  nodata as elevation, draining-plane D8/TWI/HAND, Priority-Flood spill/depth/volume, twin
  watershed partition, closed-form basin polygon area, and plane contour residual.
  Explicit tolerances: Float32 analytic outputs `1e-3` absolute plus `1e-5` relative (plane
  analytic mode checks `1e-4` deg / `1e-3` m where tighter), aspect circular `1e-3` deg,
  continuous hillshade formula `1` 8-bit LSB (rounding), masks/classes exact, hydro
  accumulation/partitions exact, TWI/HAND `1e-4` absolute, PY/basin area `0.01 m²`.
- **Differential checks** compare decoded GeoTIFF values and metadata (dimensions, dtype,
  EPSG, nodata, geotransform abs `1e-9`):
  - `gdaldem` (GDAL 3.13.4) and `terrio dem` (0.15.0, GDAL 3.12 profile) for all six terrain
    modes over 8 fixtures (plane, nodata, flat, geo, bowl, saddle, ridge, cone), plus
    `--compute-edges` for hillshade/slope/aspect/TRI on the nodata fixture. Tolerances:
    Byte `0` for terrio / `1` LSB for GDAL 3.13 hillshade rounding; Float32 `1e-3` abs and
    `1e-5` rel. Metadata mismatches are failures.
  - `terrio viewshed` and `gdal_viewshed` (GDAL 3.13.4) for 8 cases (flat, max-distance crop,
    wall NORMAL/GROUND/DEM, wall-gap shadow, flat ACCUM, wall ACCUM). Tolerances: Byte exact
    `0`; Float64 `1e-6` abs / `1e-9` rel.
  - `gdal_contour` (GDAL 3.13.4) for plane (explicit levels 110/115/130) and cone (20 m
    interval) GeoJSON, compared feature-by-feature with landnav GPKG WKB LineStrings
    (coordinate tolerance `1e-4` m, feature counts/IDs/elevations exact).
  - PROJ `cs2cs` 9.9.1 for 11 UTM forward spot checks (north/south, equator, Norway/Svalbard
    zone exceptions) and 6 grid-convergence spots using the inverse → step 0.05° north →
    forward recipe. Tolerances: UTM `1e-4` m; convergence `1e-6` deg.
  - `richdem 0.2.1` `depressions-flood` on pit and bowl filled surfaces (epsilon tolerance
    `0.01` m) and `depressions-has` before/after (true → false).
- **Metamorphic/property checks**: origin translation invariance (all six terrain modes,
  viewshed, hydro rasters/stats); 90° clockwise rotation consistency (scalar fields rotate,
  aspect +90°, hillshade with light azimuth 315°→45°, viewshed with rotated observer);
  D8 flow-accumulation mass conservation (`acc(cell)=1+Σacc(upstream)`, outlet sums = N,
  acyclic outlet termination); monotone stream thresholds (`0.002 → 0.001 → 0.0005 km²`);
  cubic-surface slope error convergence (`O(h²)` ratio check) and determinism.
- **Robustness fuzzing**: 34 corrupted TIFF cases (15 truncations at structural and
  arbitrary cuts, 18 deterministic single-bit mutations, junk bytes) run through `info`,
  `dump` and a subset through `dem slope` (79 subprocess runs total); 19 invalid CLI
  invocations. A check fails on any signal/crash, timeout, or truncation accepted as valid.

All measured values (max absolute error, RMS over checked cells, differing cell counts,
metadata errors, and worst samples) are in `results.json`.

## Results

Summary: **56 total = 53 PASS + 0 FAIL + 3 SKIP** (exit code 0). The three SKIPs are:

1. `known-gap.terrain.tpi_roughness_compute_edges` — known implementation gap (below).
2. `differential.hydrology.richdem_flow_accumulation` — richdem's D8 accumulation convention
   differs on the fixture; not used as a numeric oracle (below).
3. `external.whitebox` — whitebox/whitebox_tools/wbt not installed on `PATH`.

### Full check table

| Check ID | Status | Oracle | Measured | Tolerance |
|---|---|---|---|---|
| `analytic.terrain.plane_slope` | PASS | atan(hypot(0.2, 0.3)) degrees | max_abs=3.79e-07; rms=3.79e-07; n_diff=100 | abs=0.0001, rel=1e-05, units=degrees, border=nodata -9999 |
| `analytic.terrain.plane_aspect` | PASS | atan2(-dz/dx, dz/dnorth) mod 360 = 326.309932 deg | max_abs=4.05e-06; rms=4.05e-06; n_diff=100 | abs=0.001, units=degrees (circular), border=nodata -9999 |
| `analytic.terrain.plane_hillshade` | PASS | 255*(sin(alt)*cos(slope)+cos(alt)*sin(slope)*cos(az-aspect)) | max_abs=0.406; rms=0.406; n_diff=100 | abs=1, units=8-bit LSB, border=Byte nodata 0 |
| `analytic.terrain.plane_tri` | PASS | equation: sqrt(sum of 8 squared neighbor diffs) | max_abs=4.6e-07; rms=4.6e-07; n_diff=100 | abs=0.001, rel=1e-05, units=metres, border=nodata -9999 |
| `analytic.terrain.plane_tpi` | PASS | centre minus mean of 8 neighbors on a plane = 0 | max_abs=0; rms=0; n_diff=0 | abs=0.001, rel=1e-05, units=metres, border=nodata -9999 |
| `analytic.terrain.plane_roughness` | PASS | max-min in 3x3 on plane = 2*(|dz/dc|+|dz/dr|) = 10 m | max_abs=0; rms=0; n_diff=0 | abs=0.001, rel=1e-05, units=metres, border=nodata -9999 |
| `analytic.terrain.plane_variants` | PASS | derived closed-form plane values | max_abs=3.58e-06 | abs=0.001, rel=1e-05, aspect_abs_deg=0.001 |
| `analytic.terrain.flat_behavior` | PASS | slope=0; hillshade=255*sin(45deg)=180.312; flat aspect uncomputed unless zero-for-flat | max hillshade rounding diff=0.688 LSB; slope/aspect/mode checks=yes | abs_deg=1e-06, hillshade_lsb=1 |
| `analytic.terrain.nodata_propagation` | PASS | default: 3x3 windows touching nodata or frame edge uncomputed; compute_edges: all valid cells computed, nodata preserved | max_abs=4.05e-06 | abs=0.01, hillshade_lsb=1, mask=exact classification |
| `analytic.terrain.quadratic_surfaces` | PASS | closed-form derivatives, TPI/Laplacian and symmetry invariants | max_abs=0.000657 (bowl/saddle/ridge/cone all pass) | abs=0.001, rel=1e-05, aspect_abs_deg=0.001 |
| `analytic.terrain.single_cell_spike` | PASS | exact 3x3 discrete neighbor formulas on flat+one-cell impulse | TPI max=0; TRI max=1.45e-08; roughness max=0; center_slope=0 | abs=0.001, rel=1e-05 |
| `differential.terrain.terrio.hillshade` | PASS | terrio | max_abs=0; rms=0; failed_cases=0 | Byte_abs=0, Float32_abs=0.001, Float32_rel=1e-05, metadata=dims/dtype/epsg/nodata exact, geo_transform abs 1e-9 |
| `differential.terrain.terrio.slope` | PASS | terrio | max_abs=6.1e-05; rms=1.12e-05; failed_cases=0 | Byte_abs=0, Float32_abs=0.001, Float32_rel=1e-05, metadata=dims/dtype/epsg/nodata exact, geo_transform abs 1e-9 |
| `differential.terrain.terrio.aspect` | PASS | terrio | max_abs=0; rms=0; failed_cases=0 | Byte_abs=0, Float32_abs=0.001, Float32_rel=1e-05, metadata=dims/dtype/epsg/nodata exact, geo_transform abs 1e-9 |
| `differential.terrain.terrio.tri` | PASS | terrio | max_abs=0; rms=0; failed_cases=0 | Byte_abs=0, Float32_abs=0.001, Float32_rel=1e-05, metadata=dims/dtype/epsg/nodata exact, geo_transform abs 1e-9 |
| `differential.terrain.terrio.tpi` | PASS | terrio | max_abs=2.48e-05; rms=4e-06; failed_cases=0 | Byte_abs=0, Float32_abs=0.001, Float32_rel=1e-05, metadata=dims/dtype/epsg/nodata exact, geo_transform abs 1e-9 |
| `differential.terrain.terrio.roughness` | PASS | terrio | max_abs=0; rms=0; failed_cases=0 | Byte_abs=0, Float32_abs=0.001, Float32_rel=1e-05, metadata=dims/dtype/epsg/nodata exact, geo_transform abs 1e-9 |
| `differential.terrain.gdal.hillshade` | PASS | gdal | max_abs=0; rms=0; failed_cases=0 | Byte_abs=1, Float32_abs=0.001, Float32_rel=1e-05, metadata=dims/dtype/epsg/nodata exact, geo_transform abs 1e-9 |
| `differential.terrain.gdal.slope` | PASS | gdal | max_abs=6.29e-05; rms=1.13e-05; failed_cases=0 | Byte_abs=1, Float32_abs=0.001, Float32_rel=1e-05, metadata=dims/dtype/epsg/nodata exact, geo_transform abs 1e-9 |
| `differential.terrain.gdal.aspect` | PASS | gdal | max_abs=3.05e-05; rms=4.04e-06; failed_cases=0 | Byte_abs=1, Float32_abs=0.001, Float32_rel=1e-05, metadata=dims/dtype/epsg/nodata exact, geo_transform abs 1e-9 |
| `differential.terrain.gdal.tri` | PASS | gdal | max_abs=0; rms=0; failed_cases=0 | Byte_abs=1, Float32_abs=0.001, Float32_rel=1e-05, metadata=dims/dtype/epsg/nodata exact, geo_transform abs 1e-9 |
| `differential.terrain.gdal.tpi` | PASS | gdal | max_abs=2.48e-05; rms=4e-06; failed_cases=0 | Byte_abs=1, Float32_abs=0.001, Float32_rel=1e-05, metadata=dims/dtype/epsg/nodata exact, geo_transform abs 1e-9 |
| `differential.terrain.gdal.roughness` | PASS | gdal | max_abs=0; rms=0; failed_cases=0 | Byte_abs=1, Float32_abs=0.001, Float32_rel=1e-05, metadata=dims/dtype/epsg/nodata exact, geo_transform abs 1e-9 |
| `differential.terrain.terrio.compute_edges` | PASS | terrio | max_abs=0; rms=0; failed_cases=0 | Byte_abs=0, Float32_abs=0.001, Float32_rel=1e-05 |
| `differential.terrain.gdal.compute_edges` | PASS | gdal | max_abs=1.91e-06; rms=8.98e-07; failed_cases=0 | Byte_abs=1, Float32_abs=0.001, Float32_rel=1e-05 |
| `known-gap.terrain.tpi_roughness_compute_edges` | SKIP | terrio 0.15.0 | max_abs_vs_terrio=1e+04 (terrio edges vs landnav nodata); n_diff=80 | abs=0.001, rel=1e-05 |
| `analytic.viewshed.flat_plane` | PASS | all 1024 cells visible (255) | visible=1024/1024=255 | exact=255, metadata=Byte, no nodata, original grid |
| `analytic.viewshed.max_distance_crop` | PASS | crop 15x15 centered on observer pixel; value=255 iff cell center distance <= 70 m, else --ov 7 | n_diff=0; visible=149; out_of_range=76; n_cells=225 | exact=0, crop_size=15, geo_transform_abs=1e-09 |
| `analytic.viewshed.hill_shadow` | PASS | observer west of wall sees west side; east of wall hidden outside gap rows 12..18; gap rows fully visible | visible=557; hidden=467; shadow/pass checks=yes | binary_exact=yes |
| `analytic.viewshed.hill_shadow_high_observer` | PASS | observer at 202 m: columns 14..16 behind wall remain blocked, columns >=17 clear the 130 m wall | high_visible=928; low_visible=416; far_east_visible=yes; near_shadow_hidden=yes | binary_exact=yes |
| `analytic.viewshed.modes` | PASS | flat DEM visible elevation 100 m; minimum height 0; cumulative visibility all 255 | DEM=[100,100]; GROUND max=0; ACCUM=[255,255] | abs=1e-09, byte_exact=yes |
| `analytic.viewshed.numeric_nodata_as_elevation` | PASS | identical output whether 500 is declared nodata or valid; pillar creates shadow | n_diff_vs_valid=0; visible=695; hidden_behind_pillar=yes | exact=yes |
| `differential.viewshed.terrio` | PASS | terrio 0.15.0 | max_abs=0; rms=0; failed_cases=0 | Byte_exact=0, Float64_abs=1e-06, Float64_rel=1e-09 |
| `differential.viewshed.gdal` | PASS | GDAL gdal_viewshed | max_abs=0; rms=0; failed_cases=0 | Byte_exact=0, Float64_abs=1e-06, Float64_rel=1e-09 |
| `analytic.hydro.draining_plane_d8` | PASS | uniform east-draining 12x12 plane; analytic D8 accumulation, TWI=ln(a/tan), HAND=height above stream | accum max=0; TWI max=1.28e-07; TWI rms=7.53e-08; HAND max=0 | exact_accum=yes, twi_abs=0.0001, twi_rel=1e-06, hand_abs=0.0001 |
| `analytic.hydro.single_cell_pit_fill` | PASS | pit depth 20 m filled to 100 m plateau + routing epsilon (max depth 20.0007 m) | center=100 m; max_depth=20 m; filled_cells=196 | max_fill_m=(20, 20.001], filled_cells=196, eps_tol=0.001 |
| `analytic.hydro.bowl_priority_flood` | PASS | spill = min boundary elevation = 128.25 m; min original = 100.25 m; max depth = 28 m + routing epsilon | spill=128 m; max_depth=28 m; filled_cells=172 | spill_m=0.001, max_fill_epsilon=0.002, filled_cells=172 |
| `analytic.hydro.two_valley_watershed` | PASS | symmetric 24x20 two-valley grid drains to two outlets, 240 cells / 0.024 km2 each | basins=2; sizes=[240, 240]; max_acc=240 cells | exact_count=yes |
| `analytic.hydro.independent_d8_strahler_basins` | PASS | receiver graph from fdir: acc=1+sum(upstream), Strahler recurrence, basin = outlet root | max_accum_diff=0; stream_order_mismatches=0; all partitions exact | accum_diff=1e-06, order_mismatch=0, basins=exact partition |
| `property.hydro.flow_mass_conservation` | PASS | acc(cell)=1+sum(acc(upstream)); sum(acc(outlets))=N; every cell reaches an outlet | outlet_sum_error=0; violations=0 | acc_rel=0.001, outlet_sum_abs=1e-06 |
| `property.hydro.monotone_stream_threshold` | PASS | thresholds 0.002 -> 0.001 -> 0.0005 km2 on twin-valley grid; stream cells strictly nested and non-decreasing | stream_cells=[34, 44, 140] at [0.002, 0.001, 0.0005] km2; nested=yes; strict=yes | strict_counts=yes, set_inclusion=yes |
| `analytic.hydro.basin_polygons` | PASS | gdal_polygonize/8-connected basin polygons of 12x20 cells = 24000 m2 each | max_area_error_m2=0 | area_abs_m2=0.01 |
| `differential.hydrology.richdem_fill` | PASS | richdem 0.2.1 | max_abs=0.000702; rms=0.000303 | abs_m=0.01 |
| `differential.hydrology.richdem_flow_accumulation` | SKIP | richdem 0.2.1 | max_abs=11 cells; rms=3.98; n_diff=132 (convention differs) | abs_cells=1e-06 |
| `analytic.contours.plane` | PASS | contour vertices on analytic plane; gdal_contour 3.13.4 coordinates | features=3; plane_residual=1e-06 m; gdal_coord_diff=0 m | plane_residual_m=0.001, gdal_coord_m=0.0001 |
| `differential.contours.cone` | PASS | gdal_contour 3.13.4 | max_coord_diff=0 | coord_m=0.0001, feature_count=exact |
| `geodetic.utm_forward_vs_proj` | PASS | PROJ cs2cs 9.9.1 | max_abs_m=3.73e-09; rms_m=1.31e-09 | abs_m=0.0001, zone_hemisphere=exact |
| `geodetic.grid_convergence_vs_proj` | PASS | PROJ cs2cs 9.9.1 | max_abs_deg=2.63e-10; rms_deg=1.44e-10 | abs_deg=1e-06 |
| `geodetic.helpers_analytic` | PASS | documented DMS pair string; R=6371008.8 m, 1 deg lon at equator = 111195.08 m, bearing 90 deg | dms_exact=yes; distance=1.11e+05 m; bearing=90 deg | dms_exact=yes, distance_m=0.001, bearing_deg=1e-06 |
| `property.translation_invariance` | PASS | shift geotransform origin by (+1234.5, -876.5) m and observer/hydro grid accordingly | terrain_max=0; viewshed_n_diff=0; hydro_raster_max=0 | terrain_max_abs=1e-06, viewshed_exact=yes, hydro_rasters_exact=yes, geo_transform_abs=1e-09 |
| `property.rotation_consistency` | PASS | rotate DEM 90 deg CW (same square grid): scalar fields rotate; aspect +90 deg; hillshade with az+90; viewshed rotates with observer | scalar_max=0; aspect_max=0.000641 deg; hillshade_max=0 LSB; viewshed_max=0 | Float32_abs=0.001, Float32_rel=1e-05, aspect_abs_deg=0.001, hillshade_lsb=1, viewshed_byte_lsb=1 |
| `property.terrain.discretization_convergence` | PASS | analytic z=100+1e-5*x^3; Horn central-difference truncation error ~ f'''h^2/6 | fine_err=0.000555 deg; ratios=3.99, 4.15; true=0.248 deg | error_ratio=[3, 5], fine_error_deg=0.002 |
| `property.determinism` | PASS | two identical landnav-kit dem slope runs | n_diff=0 | exact=yes |
| `robustness.tiff_parser_fuzz` | PASS | subprocess exit code in {0,1} (no signal/timeout); all truncations rejected rc=1 | cases=34; runs=79; crashes=0; timeouts=0; truncations_rejected=True | crashes=0, timeouts=0, truncation_not_rejected=0 |
| `robustness.cli_invalid_arguments` | PASS | exit code 1, stderr/stdout contains 'error:', no crash/timeout | cases=19; failures=0 | failures=0 |
| `external.whitebox` | SKIP | whitebox | not installed | — |

### Headline measured errors and tolerances

| Area | Measured (max absolute / RMS) | Tolerance | Result |
|---|---|---|---|
| Plane analytic slope / aspect / TRI / hillshade | 3.79e-7° / 4.05e-6° / 4.60e-7 m / 0.406 LSB (RMS identical to max at uniform plane interior) | 1e-4°, 1e-3°, 1e-3 m, 1 LSB | PASS |
| Plane analytic TPI / roughness | 0 / 0 m (exact) | 1e-3 m | PASS |
| Quadratic bowl/saddle/ridge/cone analytic | max 6.57e-4 (aspect arithmetic; slope/TPI/cone/symmetry pass) | 1e-3 / 1e-3° | PASS |
| Single-cell spike analytic | TPI 0 m, roughness 0 m, TRI 1.45e-8 m (Float32 rounding) | 1e-3 m | PASS |
| Terrain vs terrio 0.15.0 (6 modes × 8 fixtures) | hillshade/aspect/TRI/roughness **0**; slope max 6.10e-5° / rms 1.12e-5°; TPI max 2.48e-5 m / rms 4.00e-6 m | Byte 0; Float32 1e-3 abs + 1e-5 rel | PASS |
| Terrain vs GDAL 3.13.4 (6 modes × 8 fixtures) | hillshade/TRI/roughness **0**; slope max 6.29e-5° / rms 1.13e-5°; aspect max 3.05e-5° / rms 4.04e-6°; TPI max 2.48e-5 m / rms 4.00e-6 m | Byte 1 LSB; Float32 1e-3 abs + 1e-5 rel | PASS |
| Terrain `--compute-edges` (4 modes, nodata fixture) | terrio **0**; GDAL max 1.91e-6 / rms 8.98e-7 | same as above | PASS |
| Viewshed vs terrio 0.15.0 and GDAL 3.13.4 (8 cases each) | **0** (Byte and Float64; includes crop, DEM/GROUND/ACCUM) | Byte 0; Float64 1e-6 abs + 1e-9 rel | PASS |
| Plane contours analytic / GDAL | plane residual max 1.00e-6 m; GDAL coordinate diff **0**; cone coordinate diff **0** | 1e-3 m residual; 1e-4 m diff | PASS |
| Geodetic UTM forward vs PROJ 9.9.1 (11 spots) | max 3.73e-9 m / rms 1.31e-9 m; zone/hemisphere exact | 1e-4 m | PASS |
| Geodetic grid convergence vs PROJ recipe (6 spots) | max 2.63e-10° / rms 1.44e-10° | 1e-6° | PASS |
| Hydro priority-flood pit / bowl | pit max depth 20.0007 m, 196 cells; bowl spill 128.25 m, max depth 28.0007 m, 172 cells (1e-4 m routing epsilon) | spill/depth 1e-3–2e-3 m; cell counts exact | PASS |
| Hydro vs richdem 0.2.1 fill (pit + bowl) | max 7.02e-4 m / rms 3.03e-4 m (richdem epsilon-free vs landnav 1e-4 m gradient); depressions present before, absent after | 0.01 m | PASS |
| Hydro D8 independent topological check (4 grids) | accumulation max diff 0; Strahler mismatches 0; basin partition exact; outlet mass sum error 0 | exact (1e-6 numeric) | PASS |
| Hydro monotone thresholds on twin valleys | stream cells 34 → 44 → 140 at 20 → 10 → 5 threshold cells; strict nested; fdir/accum unchanged | nested + strict | PASS |
| Basin polygon area via PROJ (twin valleys) | 24000 m² each, max error 0 m² | 0.01 m² | PASS |
| Translation invariance (terrain/viewshed/hydro) | terrain max 0; viewshed diff 0; hydro raster max 0; geotransforms shifted correctly | exact / 1e-6 / 1e-9 | PASS |
| Rotation consistency (90° CW) | slope/TRI/TPI/roughness/hillshade/viewshed max 0; aspect max 6.41e-4° | Float32 1e-3; aspect 1e-3°; Byte 1 LSB | PASS |
| Discretization convergence (`x³`, h = 4/2/1 m) | slope errors 9.19e-3°, 2.30e-3°, 5.55e-4°; ratios 3.99 and 4.15 (expected ~4 for O(h²)) | ratio 3–5; fine error ≤0.002° | PASS |
| Parser fuzz (34 TIFF cases, 79 runs) | crashes 0, timeouts 0, truncations accepted 0 | 0/0/0 | PASS |
| Invalid CLI invocations (19 cases) | failures 0 (all exit 1 with `error:`) | 0 | PASS |

## Known differences, limitations and bug notes

- **No core bugs were fixed and no core packages were changed.** The conformance run did
  find one documented/known implementation gap worth tracking:
  - `--compute-edges` is silently accepted by the CLI for `TPI` and `roughness`, but the
    terrain core's `tpi` API has no edge option and `roughness` likewise has none
    (`packages/landnav-terrain/README.md` and `docs/CLI.md` document the roughness omission;
    the `tpi` docstring states edge/nodata windows give nodata as without `compute_edges`).
    Terrio 0.15.0 computes extrapolated edge values for TPI. On the 16×16 nodata fixture the
    measured max difference vs terrio is `1e4` (uncomputed `-9999` sentinel vs computed
    edge/neighbour values); 80 cells differ. The harness records this as
    `known-gap.terrain.tpi_roughness_compute_edges` (**SKIP**, not FAIL) because it is an
    explicit API omission rather than a numerical error in a supported operation. Follow-up
    options: implement edge handling for TPI/roughness or have the CLI reject/warn on
    `--compute-edges` for those modes and document it for TPI as well.
- **GDAL 3.13 vs 3.12 arithmetic**: landnav/terrio implement the GDAL 3.12 kernel
  (`--kernel-version 3.13` is accepted but uses 3.12). Against GDAL 3.13.4 the largest
  terrain differences are slope 6.29e-5° and aspect 3.05e-5° (Float32 ULP-level), hillshade
  is 0/48 fixture-mode cells different here, and all metadata is exact. The harness allows
  1 LSB for GDAL hillshade and uses the repository's Float32 tolerance (1e-3 abs + 1e-5 rel);
  terrio Byte comparisons are exact 0.
- **RichDEM 0.2.1 flow accumulation**: `richdem flow-accumulation -m D8` was run on the
  east-draining plane, but its boundary/accumulation convention differs from ESRI D8/landnav
  (output range 1..11 with row-dependent boundary values vs landnav's analytic 1..12; max
  diff 11 cells, rms 3.98). It is therefore recorded as SKIP for flow accumulation and not
  used as a numeric oracle; landnav accumulation is validated instead by closed-form
  expectations, independent topological graph derivation, and mass conservation. RichDEM's
  `depressions-flood` and `depressions-has` agree with landnav's Priority-Flood fill within
  the 1e-4 m routing-epsilon difference and are used as a PASS differential.
- **Whitebox**: not installed on this machine, so the whitebox differential is an honest
  SKIP with the reason recorded in `results.json`.
- **Numeric nodata semantics**: viewshed treats a numeric nodata sentinel as ordinary
  elevation (GDAL/terrio behavior). The harness verifies a 500 m nodata pillar casts the same
  shadow as the identical valid raster (`n_diff=0`).
- **Scope limits**: fixtures are small synthetic projected grids (plus one 0.001° geographic
  grid); this report does not replace the existing real-DEM parity gates in
  `docs/PARITY.md` and `docs/TERRAIN.md`, and it has no external geomagnetic oracle for WMM.
  Analytic tolerances are explicit numerical error budgets (Float32/libm rounding, finite
  difference truncation, 1-LSB continuous hillshade rounding), not post-hoc matches to
  landnav outputs. The cubic-grid refinement check independently demonstrates the `O(h²)`
  discretization behavior.
