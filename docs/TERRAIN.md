# Terrain, viewshed, science, prep outputs and hydrology

This page covers `landnav-terrain`, `landnav-viewshed`, `landnav-analysis` and
`landnav-hydro`. All four are pure (`caps: []`); file/stdio I/O and CLI dispatch live in
`landnav-kit`. Full API listings are in the package READMEs:
[terrain](../packages/landnav-terrain/README.md),
[viewshed](../packages/landnav-viewshed/README.md),
[analysis](../packages/landnav-analysis/README.md),
[hydro](../packages/landnav-hydro/README.md).

## Terrain metrics (`landnav-terrain`)

`DemGrid { cols, rows, cell_x, cell_y, values, nodata, mask }` is a row-major north-up grid
in metres (physical units; Raster scale/offset is applied when converting a Raster) with
optional numeric nodata and an explicit optional `mask` (`false` = invalid hole independent
of the stored value; `.None` = no separate mask). `cell_valid(g, idx)` resolves validity as
finite AND not numeric nodata AND explicit mask. `hillshade`, `slope`, `aspect`, `tri`, `tpi`,
`roughness` match terrio 0.15.0 / GDAL 3.12 `gdaldem` semantics for valid cells:

- Gradients: Horn (default) or Zevenbergen–Thorne; `compute_edges` for border/nodata windows.
- Hillshade defaults azimuth 315°, altitude 45°, z-factor 1, scale 1, optional `combined`.
- Slope degrees by default (or percent); aspect clockwise from north (azimuth) or
  `trigonometric` counterclockwise from east; flat cells nodata unless `zero_for_flat`.
- TRI Riley (default) or Wilson; TPI radius argument (CLI `--radius`, default 1); roughness.
  `compute_edges` applies to all six modes, including TPI (radius 1 matches terrio/GDAL edge
  extrapolation) and roughness (`tpi_with_edges` / `roughness_with_edges`).
- **Mask/nodata/NaN hole behavior (defined):** invalid cells always output nodata; their
  stored values are never read as elevations. Without `compute_edges`, any 3x3 (or TPI)
  window touching an invalid cell outputs nodata (no fake gradients across holes). With
  `compute_edges`, the existing GDAL/terrio rule replaces invalid window taps with the
  window centre value (for frame edges and interior holes alike) so the hole's stored value
  never leaks in and parity fixtures stay unchanged. Output `DemGrid.mask` preserves an
  input explicit mask. `validate_grid` allows partial holes when at least one cell is valid
  (all-non-finite -> `NonFinite`, all-nodata/masked -> `NoValidCells`).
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
Science inputs may contain invalid holes (explicit mask, numeric nodata or non-finite
samples) but must have at least one valid cell; all-non-finite remains `NonFinite` and
all-nodata/masked remains `NoValidCells`. Outputs keep dimensions/spacing, input nodata
field and explicit mask, and write the output nodata sentinel (or NaN) at invalid cells:

- Hillshade, curvature and TPI (any radius) output nodata for an invalid cell or any valid
  cell whose window/extrapolation touches an invalid cell (holes never act as neighbours).
- Priority-Flood / condition exclude holes; valid cells adjacent to holes are treated as
  open-drain boundary seeds (no barrier/dam, no fake depression rim around holes). Hole
  entries are NaN in `filled`/`filled_exact`/`depth`, and `fill_depth`/`condition` skip them.
- D8 receivers never point into holes (`NO_RECEIVER` at holes), masked flow accumulation
  (`flow_accumulation_masked`) starts holes at 0 and passes no flow, and SPI/CTI/tan slope
  output nodata where required neighbours are holes.
- Depression components, fill-depth stats and raster summaries skip invalid cells/labels
  (hole labels are 0; counts/volumes/percentiles use valid cells only).

## Viewshed (`landnav-viewshed`)

- Independent `DemGrid`/`TerrainError` contract; north-up projected metre grid; observer
  coordinates relative to the top-left outer corner with north-positive `y`, snapped to pixel
  by truncation toward zero.
- `viewshed` = NORMAL Byte-like values `0` invisible / `255` visible / `out_of_range` beyond
  `max_distance` (default 0 = unlimited). `viewshed_mode` adds `Dem` (minimum visible
  elevation) and `Ground` (minimum visible height). `viewshed_cumulative(g, o, spacing)`
  returns scaled 0..255 accumulated visibility; spacing must be positive, `max_distance` must
  be 0 and curvature disabled.
- **Scientific default respects holes:** numeric `DemGrid.nodata`, non-finite samples and
  explicit `mask == false` cells are invalid holes. They never act as elevation blockers or
  visible cells; the recurrence skips invalid predecessors (renormalising to valid ones or
  treating the hole as transparent), observers placed on invalid cells are refused with
  `BadOptions`, cumulative mode skips observers on holes, and outputs write the nodata/NaN
  sentinel plus a valid-pixel `mask` at holes. Non-finite samples are holes when at least
  one valid cell exists (all-non-finite -> `NonFinite`; all-nodata/masked -> `NoValidCells`).
- Legacy GDAL/terrio behavior that treats numeric nodata as ordinary elevation is retained
  only behind `ViewshedOptions.nodata_as_elevation = true` (explicit compat switch;
  non-finite samples are still refused in legacy mode; legacy does not synthesize hole
  masks). The pure grid is never cropped; hosts crop and shift geotransform for `--md`.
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
  for UTM EPSG 326xx/327xx. Warped rasters preserve band scale/offset and explicit masks;
  analysis converts to physical elevation with the scaled nodata sentinel and passes the
  mask through terrain/viewshed/science. Input holes are supported end-to-end and marked
  invalid in outputs (raster masks + nodata/NaN; polygons/stats exclude holes); point
  queries/cliff/visible/depression polygonization ignore invalid cells. `count_nodata`
  counts mask holes, ragged/NaN samples and numeric nodata uniformly.
- `prepare_hydro`/`prep.hydro` warp, buffered analysis, cropped rasters and hydro outputs
  all propagate explicit masks; holes never pass flow or manufacture depressions.

CLI: `prepare-terrain`, `prepare-viewshed`, `prepare-science` accept either
`--root <landnav-maps> <slug>` (reads `areas/<slug>.json`, `data/<area>/dem_wgs84.tif`,
optional `peaks.geojson`) or `--config <area.json> --in <dem.tif> [--data-dir DIR]`, plus
`--out-dir DIR` (`--out` alias). Output names are listed in the analysis README and
[`CLI.md`](CLI.md#prepare-terrain-prepare-viewshed-prepare-science).

`landnav-analysis` also defines defaults/options for official prep wiring; no `.rgis`
cartography output is produced here.

## Hydrology (`landnav-hydro`)

`compute(raster, HydroOptions)` starts from an already projected north-up DEM (matching
`hydro::prepare_with` after `terrio warp`). Numeric nodata, explicit mask holes and
non-finite samples are excluded from conditioning/routing/accumulation/watersheds/TWI/HAND
(holes act as open drains, never as barriers or flow paths; valid cells never route into
holes); all-invalid grids fail with an explicit "no valid cells" error. Output rasters carry
the analysis mask and write nodata sentinels (`-9999` / `0`) at holes; `crop_raster_pixels`
preserves mask and band scale/offset metadata. For a fully valid DEM behavior is unchanged:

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
- Committed `tools/parity/analyses.py` gate (fresh official Rust `landnav`, run in temp dirs):
  `stone_mountain` viewshed raster exact, terrain stats JSON exact/≤1e-12 (viewshed stats
  within 1e-12 abs / 1e-15 rel; 0.0.26 correctly rounded trig vs Rust libm 1 ULP),
  cliffs 77/77, depressions 257/257, coordinates ≤2.84e-14°; terrain aspect/slope/TRI
  within Float32 tolerance (6/6/18 cells); hydro flow_accum exact, TWI 8 cells (max
  1.14e-5), HAND 2 cells (max 3.05e-5), stats JSON exact/≤1e-12, streams/basins
  property/count exact with coordinates ≤2.84e-14°; science `rapa_nui` rasters exact and
  `stone_mountain` within Float32 tolerance (TPI 227 cells max 3.05e-5).
- Tests: terrain 28 (incl. mask/hole and TPI/roughness edge tests), viewshed 16 (including embedded terrio CLI parity and hole/legacy tests), analysis 9, hydro 11
  (including embedded `hydro_richdem_reference.json` invariants).

Limits: GDAL 3.12 arithmetic only (no 3.13 kernel/multidirectional/igor); projected north-up
single-band DEMs for viewshed/hydro; hole-aware terrain/science/hydro exclude invalid cells
and conservatively mark any window touching a hole invalid (no gap-filling/interpolation);
UTM EPSG 326xx/327xx only for analysis reprojection;
`prep.hydro` includes config-driven UTM warp (and optional `buffer_km`), while
`landnav-kit hydro` expects a pre-warped DEM and there is no `.rgis`/cartography output.
`tools/parity/analyses.py` and `tools/parity/prep.py` are wired into `tools/verify_all.sh` when a
`landnav-maps` checkout and official Rust binary are present (optional gates skip cleanly
when absent).
