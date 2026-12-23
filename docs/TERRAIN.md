# Terrain, viewshed, science, prep outputs and hydrology

This page covers `landnav-terrain`, `landnav-viewshed`, `landnav-analysis` and
`landnav-hydro`. All four are pure (`caps: []`); file/stdio I/O and CLI dispatch live in
`landnav-kit`. Full API listings are in the package READMEs:
[terrain](../packages/landnav-terrain/README.md),
[viewshed](../packages/landnav-viewshed/README.md),
[analysis](../packages/landnav-analysis/README.md),
[hydro](../packages/landnav-hydro/README.md).

## Terrain metrics (`landnav-terrain`)

`DemGrid { cols, rows, cell_x, cell_y, values, nodata }` is a row-major north-up grid in
metres with optional nodata. `hillshade`, `slope`, `aspect`, `tri`, `tpi`, `roughness`
match terrio 0.15.0 / GDAL 3.12 `gdaldem` semantics:

- Gradients: Horn (default) or Zevenbergen–Thorne; `compute_edges` for border/nodata windows.
- Hillshade defaults azimuth 315°, altitude 45°, z-factor 1, scale 1, optional `combined`.
- Slope degrees by default (or percent); aspect clockwise from north (azimuth) or
  `trigonometric` counterclockwise from east; flat cells nodata unless `zero_for_flat`.
- TRI Riley (default) or Wilson; TPI radius argument (CLI `--radius`, default 1); roughness.
- Uncomputed cells keep the input nodata sentinel (or NaN when nodata is absent).
- `aspect_f32` / `slope_f32` / `tri_f32` reproduce terrio's Float32 accumulation/angle path
  used for parity fixtures; the kit uses `aspect_f32`.

`landnav-terrain` also exposes `landnav_terrain.warp_dem_to_utm`,
`resample_dem_nearest`, `resample_dem_bilinear` over the raster warp.

CLI (`landnav-kit dem <mode> ...`): modes Hillshade (`shade`), Slope, Aspect, TRI, TPI,
Roughness (case-insensitive). Output conventions: hillshade Byte nodata 0; slope/aspect/TRI/
TPI/roughness Float32 nodata -9999; `aspect --zero-for-flat` Float32 with no nodata. Geographic
rasters (EPSG 4000–4999, excluding geocentric 4978) derive horizontal scale from WGS 84 at the
raster centre latitude; projected rasters use scale 1 unless `--scale`/`--xscale`/`--yscale`.
See [`CLI.md`](CLI.md#dem) for the full option list.

## Terrain science pack (`landnav-terrain.science`)

`science_pack(g, DepressionOptions)` returns `ScienceResult` containing:

- `science_hillshade` — Horn 315°/45°, linearly extrapolated edges, clamped 0..255;
- `science_curvature` — Zevenbergen–Thorne total curvature (1/m), extrapolated edges;
- `science_tpi` / `science_tpi_radius` — Weiss clipped square window (default radius 5);
- `priority_flood` / `priority_flood_flat` / `condition` — Priority-Flood fill with 1e-4 m
  routing gradient and zero-epsilon exact fill;
- `d8_receivers`, `sorted_descending`, `flow_accumulation`, `wetness_indices`/`science_spi`/
  `science_cti` — D8 routing on the filled surface with central-difference tan(slope) floored
  at 1e-4;
- `fill_depth*`, `depression_components`/`depressions`/`depression_stats` — 8-connected
  components (default min depth 0.05 m, min 25 cells), row-major scan order, deterministic
  `top10` by volume then id;
- `raster_summary` percentiles (`p50`, `p90`, `p99`, `min`, `max`, NaN when empty).

Science outputs are stored as f32-rounded values widened to f64 in `DemGrid.values`.
Science inputs must be complete: finite samples, none equal to a numeric nodata sentinel.
Outputs keep dimensions/spacing and input nodata field.

## Viewshed (`landnav-viewshed`)

- Independent `DemGrid`/`TerrainError` contract; north-up projected metre grid; observer
  coordinates relative to the top-left outer corner with north-positive `y`, snapped to pixel
  by truncation toward zero.
- `viewshed` = NORMAL Byte-like values `0` invisible / `255` visible / `out_of_range` beyond
  `max_distance` (default 0 = unlimited). `viewshed_mode` adds `Dem` (minimum visible
  elevation) and `Ground` (minimum visible height). `viewshed_cumulative(g, o, spacing)`
  returns scaled 0..255 accumulated visibility; spacing must be positive, `max_distance` must
  be 0 and curvature disabled.
- Numeric nodata is treated as ordinary elevation (GDAL/terrio behavior); non-finite
  elevations are refused. The pure grid is never cropped; hosts crop and shift geotransform
  for `--md`.
- CLI modes: `--om NORMAL|DEM|GROUND|ACCUM` (default NORMAL), `--ox/--oy` world coordinates,
  `--oz` default 2, `--tz` default 0, `--md` default 0, `--cc` curvature coefficient, `--os`
  ACCUM spacing (default 10), `--ov` out-of-range byte 0..255; NORMAL Byte no nodata,
  DEM/GROUND Float64, ACCUM Byte. Geographic/unknown CRS and rotated/south-up rasters are
  rejected.

## Prep outputs (`landnav-analysis`)

Returns pure product values (`TerrainPrepResult`, `ViewshedPrepResult`,
`SciencePrepResult`); the kit writes them.

- `prepare_terrain*`: parse `prep.terrain` (cliff_deg default 25°, resolution_m, gradient
  `horn`/`zevenbergen_thorne`), warp DEM to the UTM map frame (`center.e/n`,
  `defaults::geometry_for(cfg)`, `scale` default 50 000), compute Float32 slope/aspect/TRI,
  cliff polygons, `terrain_stats.json`, steep/cliff counts.
- `prepare_viewshed*`: parse `prep.viewshed` (observer_e/n or highest peak from
  `peaks.geojson` or map center; observer_height 2 m; max_distance_m; resolution_m; mode
  normal/single, ground, dem, cumulative/accum; observer_spacing 10; curvature_coefficient),
  compute viewshed with `--md` crop and in-range mask, visible polygons and
  `viewshed_stats.json`.
- `prepare_science`: warp to UTM frame, run science pack, emit six Float32 rasters
  (`science_hillshade/curvature/tpi/spi/cti/fill_depth.tif`), depression polygons
  (`science_depressions.geojson` default) and `science_stats.json`.
- Reprojection uses PROJ-compatible exact Transverse Mercator (`landnav_geo.proj_tmerc_*`)
  for UTM EPSG 326xx/327xx. Input DEMs with nodata inside the frame are refused with explicit
  errors.

CLI: `prepare-terrain`, `prepare-viewshed`, `prepare-science` accept either
`--root <landnav-maps> <slug>` (reads `areas/<slug>.json`, `data/<area>/dem_wgs84.tif`,
optional `peaks.geojson`) or `--config <area.json> --in <dem.tif> [--data-dir DIR]`, plus
`--out-dir DIR` (`--out` alias). Output names are listed in the analysis README and
[`CLI.md`](CLI.md#prepare-terrain-prepare-viewshed-prepare-science).

`landnav-analysis` also defines defaults/options for official prep wiring; no `.rgis`
cartography output is produced here.

## Hydrology (`landnav-hydro`)

`compute(raster, HydroOptions)` starts from an already projected north-up DEM (matching
`hydro::prepare_with` after `terrio warp`):

- Priority-Flood + 1e-4 m epsilon (reusing terrain primitives), steepest-descent D8,
  descending order, flow accumulation;
- Strahler stream order, stream-segment tracing (sources, junctions, outlets; terminal
  confluence excluded), watershed labeling with sliver BFS merge, 8-connected basin
  polygonization via `landnav-vector` (`polygonize_raster`), TWI, HAND, and `HydroStats`;
- `options.blood` parses `prep.hydro` (`true`/`false`/object with `stream_threshold_km2`
  default 0.2, `min_basin_km2` default 1.0, `resolution_m`), derives frame rect, layer
  filenames and source resolution;
- `output.blood`: `flow_accum_raster`/`twi_raster`/`hand_raster` Float32 nodata -9999;
  optional `filled_raster` (Float32), `fdir_raster` (UInt8 ESRI D8 codes: E=1, SE=2, S=4,
  SW=8, W=16, NW=32, N=64, NE=128; outlet 0), `stream_order_raster` (UInt8, 0 non-stream),
  `basin_label_raster` (Int32, 0 unassigned); `streams_geojson`/`basins_geojson` WGS 84
  Python-style formatting plus clipped variants; `crop_raster_pixels`; `stats_json` pretty
  JSON (and `stats_json_buffered` adding `buffer_km`/`frame_cols`/`frame_rows`).

CLI:

```sh
landnav-kit hydro --in <projected-dem.tif> --out-dir <dir> \
  [--crs EPSG:32616] [--center-e E] [--center-n N] \
  [--stream-threshold-km2 0.2] [--min-basin-km2 1.0] [--resolution-m M] \
  [--intermediates]
```

Writes six files: `hydro_streams.geojson`, `hydro_basins.geojson`, `hydro_flow_accum.tif`,
`hydro_twi.tif`, `hydro_hand.tif`, `hydro_stats.json`; `--intermediates` adds
`hydro_filled.tif`, `hydro_fdir.tif`, `hydro_stream_order.tif`, `hydro_basin_label.tif`.
`--crs` is required if the input raster has no EPSG code; `--resolution-m` must match the
projected pixel size (no automatic warp). `compute()` does not warp; for config-driven
`prep.hydro`, `landnav-analysis.warp_dem_for_analysis_buffered` expands the frame by
`prep.hydro.buffer_km` (rounded up to whole pixels), `prepare_hydro` runs conditioning on
that grid, crops rasters back to the map frame, clips vectors to the frame, and records
buffer/frame metadata in `hydro_stats.json`. The prepared DEM must cover the buffered
extent.

### Threshold and buffer choices (stone_mountain reference)

- `stone_mountain` is the reference sheet for hydro parity: `prep.hydro: true`, 10 m
  processing resolution, default `stream_threshold_km2: 0.2`, `min_basin_km2: 1.0`, and
  `buffer_km: 0` (no buffer). That path remains byte-identical to the official Rust hydro
  outputs and is the only mode in the committed parity gate.
- `0.2 km²` is the canonical default and works for saturated/detailed maps, but can produce
  dense linework; for a cleaner 1:50,000 or 1:100,000 printed network, evaluate `0.5` or
  `1.0 km²` against authoritative OSM/NHD hydrography and keep the chosen value in
  `hydro_stats.json`.
- Use `buffer_km: 2`–`5` when accumulation/stream thresholds near the neatline matter, after
  preparing the DEM with matching margin; buffering runs on the larger grid, so stats
  `cols`/`rows` refer to the buffered grid while `frame_cols`/`frame_rows` report the
  cropped outputs. Keep `buffer_km: 0` for parity and smallest memory/time footprint.

## Parity status and limitations

Verified evidence in this tree:

- Terrio parity: **45/45** CLI + WASM cases (strict), 7 inputs, 4 viewshed cases incl.
  `--md 120` crop; 10 aspect fixtures bit-identical; Byte outputs exact; Float32 tolerance
  abs 1e-3 / rel 1e-5 (see [`tools/terrio-parity/README.md`](../tools/terrio-parity/README.md)).
- Full-map `tools/map-run` preflight: `rapa_nui` geodetic 6/6 and six terrain modes exact
  (0 mismatches/173,489 cells); `stone_mountain` geodetic 6/6, aspect/TRI/roughness exact,
  slope/TPI within Float32 tolerance, hillshade 287/2,254,068 cells ±1 LSB with default
  `--byte-abs 1`; projected `utm_obstacle` viewshed exact.
- Committed `parity/analyses.py` gate (fresh official Rust `landnav`, run in temp dirs):
  `stone_mountain` viewshed raster exact, terrain/viewshed stats JSON exact/≤1e-12,
  cliffs 77/77, depressions 257/257, coordinates ≤2.84e-14°; terrain aspect/slope/TRI
  within Float32 tolerance (6/6/18 cells); hydro flow_accum exact, TWI 8 cells (max
  1.14e-5), HAND 2 cells (max 3.05e-5), stats JSON exact/≤1e-12, streams/basins
  property/count exact with coordinates ≤2.84e-14°; science `rapa_nui` rasters exact and
  `stone_mountain` within Float32 tolerance (TPI 227 cells max 3.05e-5).
- Tests: terrain 25, viewshed 12 (including embedded terrio CLI parity), analysis 7, hydro 8
  (including embedded `hydro_richdem_reference.json` invariants).

Limits: GDAL 3.12 arithmetic only (no 3.13 kernel/multidirectional/igor); projected north-up
single-band DEMs for viewshed/hydro; analysis inputs require no nodata inside the map frame
(or the buffered `prep.hydro` extent); UTM EPSG 326xx/327xx only for analysis reprojection;
`prep.hydro` includes config-driven UTM warp (and optional `buffer_km`), while
`landnav-kit hydro` expects a pre-warped DEM and there is no `.rgis`/cartography output.
`parity/analyses.py` and `parity/prep.py` are wired into `tools/verify_all.sh` when a
`landnav-maps` checkout and official Rust binary are present (optional gates skip cleanly
when absent).
