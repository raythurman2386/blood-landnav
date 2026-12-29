# landnav-analysis

Pure-Blood (`caps: []`, no FFI, no runtime dependencies) official preparation outputs
matching the `landnav-maps` Rust analysis pipeline (`src/terrain.rs`, `src/viewshed.rs`,
`src/science.rs`): UTM-frame terrain/cliff products, viewshed rasters/visible polygons, and
the terrain-science pack, all returned as pure values for the `landnav-kit` host to write.
Config option parsing, frame math, DEM warping, UTM↔WGS 84 reprojection (PROJ-compatible
Transverse Mercator via `landnav_geo.proj_tmerc_*`), GeoJSON and JSON serializers live here.

## Layout

| File | Contents |
|---|---|
| `analysis.blood` | `AnalysisError`, constants (`CLIFFS_LAYER`, `VIEWSHED_LAYER`, `DEPRESSIONS_LAYER`, filenames, default thresholds), `TerrainGradient`, `TerrainPrepOptions`/`default()`, `ViewshedPrepOptions`/`default()`, config parsers `terrain_options`, `viewshed_options`, `layer_filename`, `frame_rect`, `parse_epsg`, `config_epsg`, `utm_zone_north`, `reproject_to_wgs84`, `reproject_from_wgs84`, `source_resolution_m`, `WarpedDem` (with `buffer_px`), `warp_dem_for_analysis`, `warp_dem_for_analysis_buffered`, `count_nodata`, JSON helpers (`serde_float_str`, `pretty_json`, `compact_json`, `polygon_geometry_json`, `feature_json`, `feature_collection_json`, `xy_json`) |
| `terrain.blood` | `TerrainPrepResult` and `prepare_terrain` (None when `prep.terrain` disabled), `prepare_terrain_force`, `prepare_terrain_with_options`: slope/aspect/TRI Float32 rasters, cliff polygons, `terrain_stats.json` |
| `viewshed.blood` | `ViewshedPrepResult`, `prepare_viewshed` / `prepare_viewshed_force` / `prepare_viewshed_with_options`: observer resolution (configured, highest peak from `peaks.geojson`, or map center), NORMAL/DEM/GROUND/CUMULATIVE modes, max-distance crop and mask, visible polygons and stats |
| `science.blood` | `SciencePrepResult`, `prepare_science`: six Float32 rasters (hillshade, curvature, TPI r5, SPI, CTI, fill depth), depression polygons and ordered `science_stats.json` |
| Tests | `analysis_tests.blood` (7 tests) + `mask_tests.blood` (2 tests): option parsing/validation, frame/layer/EPSG/resolution helpers, synthetic terrain/viewshed/science cases, peak selection, crop/DEM masking, and mask/scale-offset propagation through warp/terrain/viewshed/science |

## Config options

- `prep.terrain`: `true` or object with `cliff_deg` (0–90, default 25), `resolution_m`
  (positive, default derived from source), `gradient` (`horn` or `zevenbergen_thorne`).
- `prep.viewshed`: `true` or object with `observer_e`/`observer_n` (both or neither),
  `observer_height` (default 2), `max_distance_m` (0 = uncropped), `resolution_m`,
  `mode` (`normal`/`single`, `ground`, `dem`, `cumulative`/`accum`), `observer_spacing`
  (default 10), `curvature_coefficient` (nonnegative or null). Cumulative mode refuses
  `max_distance_m != 0` and configured observer coordinates.
- `prep.science` has no separate option object in this package; `prepare_science` uses the
  defaults (depression min depth 0.05 m, min 25 cells). Frame uses `center.e`/`center.n`,
  `defaults::geometry_for(cfg)`, `scale` (default 50,000), and `layers` entries for output
  filenames (`terrain_cliffs.geojson`, `viewshed_visible.geojson`,
  `science_depressions.geojson`, `science_stats.json` defaults).

## CLI (`landnav-kit prepare-*`)

```sh
landnav-kit prepare-terrain  --root <landnav-maps> <slug> [--out-dir DIR]
landnav-kit prepare-terrain  --config <area.json> --in <dem.tif> --out-dir DIR
landnav-kit prepare-viewshed --root <landnav-maps> <slug> [--out-dir DIR]
landnav-kit prepare-viewshed --config <area.json> --in <dem.tif> --out-dir DIR
landnav-kit prepare-science  --root <landnav-maps> <slug> [--out-dir DIR]
landnav-kit prepare-science  --config <area.json> --in <dem.tif> --out-dir DIR
```

Aliases accepted: `--dem` for `--in`, `--area` for `--data-dir`, `--out` for `--out-dir`.
Outputs written into `--out-dir` (default: resolved data directory):

- terrain: `terrain_slope.tif`, `terrain_aspect.tif`, `terrain_tri.tif`,
  configured cliffs filename (`terrain_cliffs.geojson` default), `terrain_stats.json`.
- viewshed: `viewshed.tif`, configured visible filename (`viewshed_visible.geojson` default),
  `viewshed_stats.json`.
- science: `science_hillshade.tif`, `science_curvature.tif`, `science_tpi.tif`,
  `science_spi.tif`, `science_cti.tif`, `science_fill_depth.tif`, configured depressions
  filename (`science_depressions.geojson` default), `science_stats.json`.

The source DEM must be geographic (`dem_wgs84.tif`) for warping to the map UTM frame. Band
scale/offset is applied to physical values; explicit masks and nodata/NaN holes propagate
through the warp and are honored by terrain/viewshed/science/hydro: hole-affected cells are
marked invalid in output rasters (mask + nodata/NaN) and excluded from polygons and stats
(no nodata-as-elevation, no flow through holes). An all-invalid footprint still fails with
an explicit error from the underlying kernel.

## Parity and limitations

- Committed `tools/parity/analyses.py` fresh-official parity (official Rust binary run in temp
  dirs): `stone_mountain` viewshed raster exact, terrain stats JSON exact/≤1e-12, viewshed
  stats within 1e-12 abs / 1e-15 rel (0.0.26 trig vs Rust libm 1 ULP),
  cliffs 77/77 and depressions 257/257 features with coordinates ≤2.84e-14°, terrain
  aspect/slope/TRI within Float32 tolerance (6/6/18 cells), hydro flow_accum exact, TWI 8 /
  HAND 2 cells within Float32 tolerance; `rapa_nui` science rasters exact; `stone_mountain`
  science within Float32 tolerance (TPI 227 cells). See
  [`docs/TERRAIN.md`](../../docs/TERRAIN.md) for context.
- Only UTM target CRSs (`EPSG:32601..32660` / `EPSG:32701..32760`) are supported for frame
  reprojection; analysis requires projected UTM map frames. Band scale/offset and explicit
  masks/nodata/NaN holes propagate through warp and analysis; hole-affected cells are marked
  invalid (conservatively any window touching a hole is invalid; no gap-fill/interpolation)
  and an all-invalid footprint fails explicitly.
- No `.rgis`/cartography output here; this package returns pure product values and strings.
- Viewshed observer defaults are highest peak from `peaks.geojson` (or map center), matching
  the official prep behavior; DEM-warp resolution is derived from the source or overridden.
- `tools/parity/analyses.py` is wired into `tools/verify_all.sh` when a read-only `landnav-maps`
  checkout with `target/release/landnav` is available (skips cleanly otherwise).

```sh
blood test .               # workspace: 294 tests (this package: 9)
blood lint landnav-analysis
```
