# landnav-terrain

Pure-Blood (`caps: []`, no FFI, no runtime dependencies) DEM terrain analysis matching
terrio 0.15.0 / GDAL `gdaldem` semantics, plus the official terrain-science pack and
DemGrid warp helpers. All functions operate on owned values (`DemGrid`) and do no I/O.

## Layout

| File | Contents |
|---|---|
| `types.blood` | `DemGrid` (`cols`, `rows`, `cell_x`, `cell_y`, `values`, `nodata`, optional `mask`), `TerrainError` (`BadGrid`, `EmptyGrid`, `TooSmall`, `NonFinite`, `BadOptions`, `NoValidCells`), `is_valid`, `cell_valid`, `check_grid`, `grid`, `index`, `at` |
| `dem.blood` | `GradientAlg` (`Horn`, `ZevenbergenThorne`), `TriAlg` (`Riley`, `Wilson`), option structs with `default()` (`HillshadeOptions`, `SlopeOptions`, `AspectOptions`, `TriOptions`), and `hillshade`, `slope`, `aspect`, `aspect_f32`, `slope_f32`, `tri_f32`, `tri`, `tpi`, `roughness` |
| `science.blood` | Official science pack: `science_pack`, `science_hillshade`, `science_curvature`, `science_tpi` / `science_tpi_radius`, `priority_flood` / `priority_flood_flat`, `condition`, `d8_receivers`, `sorted_descending`, `flow_accumulation`, `wetness_from_filled`, `wetness_indices`, `science_spi`, `science_cti`, `fill_depth_from_values`, `fill_depth`, `fill_depth_stats*`, `depression_components`, `depressions`, `depression_stats`, `raster_summary`, `percentile_sorted`; result/stat structs (`ScienceResult`, `ConditionedGrid`, `WetnessGrids`, `RasterSummary`, `FillDepthStats`, `Depression`, `DepressionResult`, `DepressionStats`, `DepressionOptions`) |
| `warp.blood` | `warp_dem_to_utm`, `resample_dem_nearest`, `resample_dem_bilinear` over `landnav_raster.warp_geographic_to_utm` |
| Tests | `dem_tests.blood` (12), `dem_property_tests.blood` (2), `science_tests.blood` (9), `warp_tests.blood` (2), `mask_tests.blood` (2): 27 tests total |

## Semantics and parity

- Terrain options mirror terrio `DemOptions`: Horn gradients by default, hillshade azimuth
  315°/altitude 45°/z-factor 1, slope degrees unless `percent`, aspect azimuth clockwise from
  north, flat cells nodata unless `zero_for_flat`, Riley TRI default, TPI taking an explicit
  radius (the CLI default is 1; the WASM adapter maps 0 to 1), and `compute_edges` controlling
  border/nodata-adjacent cells. Uncomputed cells carry the input nodata sentinel or NaN when
  none is set. Explicit `mask` holes, numeric nodata and NaN are invalid cells whose stored
  values are never read as neighbours: without `compute_edges` any window touching a hole
  is nodata; with `compute_edges` invalid taps use the existing GDAL/terrio centre-value
  replacement rule (mask-independent, parity-preserving). Output `DemGrid.mask` propagates
  the input mask.
- `aspect_f32` / `slope_f32` / `tri_f32` use terrio's Float32 window sums and angle
  adjustments; the kit's `aspect` path uses `aspect_f32`, making all 10 committed aspect
  fixtures bit-identical to terrio 0.15.0.
- Science results are stored as f32-rounded values widened to f64 in `DemGrid.values`.
  Science inputs allow invalid holes (mask/nodata/non-finite) when at least one valid cell
  remains; all-non-finite stays `NonFinite`, all-nodata/masked stays `NoValidCells`.
  Hillshade uses Horn 315/45 with linear edge extrapolation; curvature is
  Zevenbergen–Thorne; TPI is Weiss radius 5/default; SPI/CTI use D8 flow accumulation on the
  Priority-Flood surface (flat epsilon 1e-4 m); depression components are 8-connected with
  deterministic row-major scan order. Holes never act as neighbours: hillshade/curvature/TPI
  output nodata for windows touching holes; Priority-Flood excludes holes and seeds valid
  cells adjacent to holes as open-drain boundary cells (no barriers/fake depressions);
  `d8_receivers`/`flow_accumulation_masked` pass no flow through holes; fill-depth/depression
  stats and summaries skip invalid cells (`flow_accumulation_masked`, `cell_valid` added;
  `priority_flood`/`priority_flood_flat` return NaN at holes).
- Verified parity (see [`docs/TERRAIN.md`](../../docs/TERRAIN.md) and
  [`packages/landnav-kit/README.md`](../landnav-kit/README.md)):
  - 45/45 `tools/terrio-parity` cases pass strict mode via the native CLI and WASM demo
    (Byte outputs exact; Float32 tolerance abs 1e-3 / rel 1e-5).
  - Full-map `tools/map-run` preflight: `rapa_nui` all six modes exact (0 mismatches across
    173,489 cells); `stone_mountain` aspect/TRI/roughness exact, slope/TPI within Float32
    tolerance, hillshade 287/2,254,068 cells ±1 LSB with default `--byte-abs 1`.
  - Science prep parity via committed `parity/analyses.py` (fresh official Rust):
    `rapa_nui` rasters exact; `stone_mountain` within Float32 tolerance (TPI 227 cells max
    3.05e-5); see [`packages/landnav-analysis/README.md`](../landnav-analysis/README.md).

## Limitations

- The pure kernel implements the GDAL 3.12 arithmetic profile only; `--kernel-version 3.13`
  is accepted by the CLI but uses the 3.12 kernel, and `--multidirectional`/`--igor` are not
  exposed.
- `roughness` has no edge-option API; `--compute-edges` is ignored for it by the host CLI.
- Terrain functions need at least a 3×3 grid and positive finite cell spacing; degenerate
  grids are refused with typed errors.
- Science helpers support invalid holes conservatively (any window touching a hole is
  invalid; no gap-filling/interpolation) and are pure value transforms; raster/GeoJSON/stats
  file writing lives in `landnav-analysis` and `landnav-kit`.

## Tests and lints

```sh
blood test .               # workspace: 286 tests (this package: 27)
blood lint landnav-terrain
```

0 lint findings.
