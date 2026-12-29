# landnav-hydro

Part of the [LandNav Field Kit documentation](../../docs/README.md); subsystem overview in
[`docs/TERRAIN.md`](../../docs/TERRAIN.md#hydrology-landnav-hydro).

Pure-Blood port of `landnav-maps/src/hydro.rs` hydrology prototype. `caps: []`, no FFI,
no runtime dependencies.

## Layout

- `options.blood` — `HydroError`, `HydroOptions`, `options()` (`prep.hydro` true/false/object
  validation for the official `stream_threshold_km2`, `min_basin_km2`, `resolution_m` plus
  Blood extensions `buffer_km` and `intermediates`), `frame_rect()`, `layer_filename()`,
  `source_resolution_m()` / `source_resolution_cells()`, layer/option constants.
- `core.blood` — `compute()` on an already projected north-up DEM (`landnav_raster.Raster`):
  Priority-Flood + 1e-4 m epsilon (via `landnav-terrain`), steepest-descent D8, descending
  order, flow accumulation, Strahler stream order, stream segment tracing (sources,
  junctions, outlets; terminal confluence excluded from reach attributes), watershed
  labeling/sliver BFS merge, TWI, HAND, watershed polygonization (via `landnav-vector`
  `polygonize_raster`, 8-connected, nodata 0), and all `HydroStats` values. Invalid holes
  (numeric nodata, explicit `mask` false or non-finite samples) are excluded from flow:
  holes act as open drains, never barriers or flow paths; receivers never point into holes;
  masked variants (`stream_orders_masked`, `label_watersheds_masked`,
  `compute_twi_masked`, `compute_hand_masked`) keep hole outputs NaN/0, and `HydroResult.mask`
  (plus all output rasters and `crop_raster_pixels`) propagates the mask and band
  scale/offset metadata. A fully valid DEM is unchanged.
- `output.blood` — raster builders (`flow_accum_raster`, `twi_raster`, `hand_raster`,
  `filled_raster`, `fdir_raster`, `stream_order_raster`, `basin_label_raster`; map CRS),
  WGS 84 GeoJSON writers (`streams_geojson`, `basins_geojson`, clipped variants), optional
  buffered `stats_json_buffered`, and `crop_raster_pixels` for exact pixel-window cropping.
- `landnav_hydro_tests.blood` — options/frame/resolution, Strahler/tracing, watershed
  labeling, TWI/HAND analytic slope, end-to-end compute/errors + intermediate outputs, and
  the embedded `hydro_richdem_reference.json` invariants (fill, max fill/volume/surface, D8
  agreement, flow-accumulation acyclicity).
- `mask_tests.blood` — numeric nodata holes, explicit mask holes overriding extreme
  underlying values, no flow through holes, output mask/sentinel propagation and crop
  mask/scale/offset preservation.

## Intermediate rasters (optional)

`HydroOptions.intermediates = true` (config `prep.hydro.intermediates: true`, or
`landnav-kit hydro --intermediates`) writes four extra rasters alongside the six standard
outputs:

| File | Type | Encoding |
|---|---|---|
| `hydro_filled.tif` | Float32 | conditioned/filled elevation (nodata -9999) |
| `hydro_fdir.tif` | UInt8 | D8 flow direction: ESRI codes E=1, SE=2, S=4, SW=8, W=16, NW=32, N=64, NE=128; outlet/nodata 0 |
| `hydro_stream_order.tif` | UInt8 | Strahler order, 0 = non-stream (nodata 0) |
| `hydro_basin_label.tif` | Int32 | major watershed id, 0 = unassigned (nodata 0) |

## Warp boundary and `buffer_km`

`compute()` deliberately starts from a projected north-up grid, matching the output of
`terrio::ops::warp::warp_paths` in `hydro::prepare_with`. The kit CLI expects a pre-warped
projected DEM and does not chain config-driven warping automatically. Shared warping is
available in `landnav-raster` (`warp_geographic_to_utm`), `landnav-terrain`
(`warp_dem_to_utm`), and `landnav-analysis` (`warp_dem_for_analysis_buffered`); the warped
fixture for `stone_mountain` can still be produced in scratch with:

```sh
terrio warp /mnt/development/landnav-maps/data/stone_mountain/dem_wgs84.tif warp_stone.tif \
  --t-srs EPSG:32616 --tr 10 10 --te 759500 3738500 769500 3750500 \
  -r bilinear --ot Float32 --dstnodata -9999 --compress DEFLATE
```

(`frame_rect()` derives `759500 3738500 769500 3750500`; `source_resolution_m()` derives
10 m from the 1/3″ geographic source at the stone_mountain centre latitude.)

For map prep, `prep.hydro.buffer_km` (Blood extension, default 0) expands the warp by
`ceil(buffer_km * 1000 / resolution)` whole pixels on every side, runs conditioning/routing
on the buffered grid so edge cells see upstream terrain, then:

- crops `hydro_flow_accum.tif`, `hydro_twi.tif`, `hydro_hand.tif`, and optional
  intermediate rasters back to the map-frame pixel window;
- clips streams and basins to the projected frame for GeoJSON display (basin attributes keep
  full-basin values from the buffered run);
- writes `hydro_stats.json` with `buffer_km`, `frame_cols`, `frame_rows`; `cols`/`rows` and
  stats describe the buffered analysis grid.

The source DEM must cover the buffered extent; buffering cannot recover terrain outside
`prep.bbox` / the prepared DEM. `buffer_km = 0` (the default) produces byte-identical
official-parity outputs.

## CLI

`landnav-kit` adds:

```sh
landnav-kit hydro --in <projected-dem.tif> --out-dir <dir> \
  [--crs EPSG:32616] [--center-e E] [--center-n N] \
  [--stream-threshold-km2 0.2] [--min-basin-km2 1.0] [--resolution-m M] \
  [--intermediates]
```

It emits the six outputs into `--out-dir`: `hydro_streams.geojson`,
`hydro_basins.geojson`, `hydro_flow_accum.tif`, `hydro_twi.tif`, `hydro_hand.tif`,
`hydro_stats.json` (plus the four intermediates with `--intermediates`). `--resolution-m`,
when supplied, must match the projected grid pixel size (the DEM is expected to be
pre-warped at the processing resolution). `buffer_km` applies only to config-driven
`landnav-kit prep` where the warp extent is derived from the map frame.

## Threshold and buffer guidance

- Default `stream_threshold_km2: 0.2` and `min_basin_km2: 1.0` match `landnav-maps` and the
  committed parity fixtures. `stone_mountain` uses `prep.hydro: true` (these defaults, 10 m,
  no buffer) and is the reference sheet for exact parity.
- For published map linework, calibrate against authoritative hydrography (OSM/NHD) and
  terrain: 0.5–1.0 km² often reduces derived-stream clutter at 1:50,000/1:100,000; the chosen
  threshold is recorded in `hydro_stats.json` and should be reviewed per region.
- Start with `buffer_km: 0` for parity; use 2–5 km when stream thresholds/accumulation near
  the neatline matter, after preparing a DEM with matching margin. Buffers increase the
  analysis cell count and compute time/memory.

## Tests, parity and limitations

- 8 tests in `landnav_hydro_tests.blood`: options/frame/resolution, Strahler/tracing,
  watershed labeling, TWI/HAND analytic slope, end-to-end compute/errors + intermediate
  outputs, and embedded `hydro_richdem_reference.json` invariants (fill, max fill/volume/
  surface, D8 agreement, flow-accumulation acyclicity).
- Validated by committed `tools/parity/analyses.py` against fresh official Rust `stone_mountain`
  (run in temp dirs, read-only maps): flow_accum bit-exact, TWI 8 cells (max 1.14e-5), HAND
  2 cells (max 3.05e-5), stats JSON exact/≤1e-12, streams/basins properties/counts exact,
  coordinates ≤2.84e-14°.
- Limits: projected north-up single-band DEMs only; no automatic config warp in the CLI;
  `buffer_km`/`intermediates` are Blood prep extensions (not in the Rust oracle); no
  `.rgis`/cartography integration; parity is checked through `tools/parity/analyses.py` (wired
  into `tools/verify_all.sh` when a `landnav-maps` checkout/official binary exists).

```sh
blood test .               # workspace: 294 tests (this package: 11)
blood lint landnav-hydro
```
