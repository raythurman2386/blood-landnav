# landnav-hydro

Part of the [LandNav Field Kit documentation](../../docs/README.md); subsystem overview in
[`docs/TERRAIN.md`](../../docs/TERRAIN.md#hydrology-landnav-hydro).

Pure-Blood port of `landnav-maps/src/hydro.rs` hydrology prototype. `caps: []`, no FFI,
no runtime dependencies.

## Layout

- `options.blood` — `HydroError`, `HydroOptions`, `options()` (`prep.hydro` true/false/object
  validation identical to `hydro::options`), `frame_rect()`, `layer_filename()`,
  `source_resolution_m()` / `source_resolution_cells()`, layer/option constants.
- `core.blood` — `compute()` on an already projected north-up DEM (`landnav_raster.Raster`):
  Priority-Flood + 1e-4 m epsilon (via `landnav-terrain`), steepest-descent D8, descending
  order, flow accumulation, Strahler stream order, stream segment tracing (sources,
  junctions, outlets; terminal confluence excluded from reach attributes), watershed
  labeling/sliver BFS merge, TWI, HAND, watershed polygonization (via `landnav-vector`
  `polygonize_raster`, 8-connected, nodata 0), and all `HydroStats` values.
- `output.blood` — Float32 GeoTIFF `Raster` builders (`flow_accum_raster`, `twi_raster`,
  `hand_raster`; nodata -9999, map CRS), WGS 84 GeoJSON writers (`streams_geojson`,
  `basins_geojson`; key order/field types/Python float formatting matching
  `write_layer_geojson`), and serde_json-pretty `stats_json`.
- `landnav_hydro_tests.blood` — options/frame/resolution, Strahler/tracing, watershed
  labeling, TWI/HAND analytic slope, end-to-end compute/errors, and the embedded
  `hydro_richdem_reference.json` invariants (fill, max fill/volume/surface, D8 agreement,
  flow-accumulation acyclicity).

## Warp boundary

`compute()` deliberately starts from the projected map-frame grid, matching the output of
`terrio::ops::warp::warp_paths` in `hydro::prepare_with`. The kit CLI likewise expects a
pre-warped projected DEM and does not chain config-driven warping automatically. Shared
warping is available in `landnav-raster` (`warp_geographic_to_utm`) and `landnav-terrain`
(`warp_dem_to_utm`); the warped fixture for `stone_mountain` can still be produced in scratch
with:

```sh
terrio warp /mnt/development/landnav-maps/data/stone_mountain/dem_wgs84.tif warp_stone.tif \
  --t-srs EPSG:32616 --tr 10 10 --te 759500 3738500 769500 3750500 \
  -r bilinear --ot Float32 --dstnodata -9999 --compress DEFLATE
```

(`frame_rect()` derives `759500 3738500 769500 3750500`; `source_resolution_m()` derives
10 m from the 1/3″ geographic source at the stone_mountain centre latitude.)

## CLI

`landnav-kit` adds:

```sh
landnav-kit hydro --in <projected-dem.tif> --out-dir <dir> \
  [--crs EPSG:32616] [--center-e E] [--center-n N] \
  [--stream-threshold-km2 0.2] [--min-basin-km2 1.0] [--resolution-m M]
```

It emits the six outputs into `--out-dir`: `hydro_streams.geojson`,
`hydro_basins.geojson`, `hydro_flow_accum.tif`, `hydro_twi.tif`, `hydro_hand.tif`,
`hydro_stats.json`. `--resolution-m`, when supplied, must match the projected grid pixel
size (the DEM is expected to be pre-warped at the processing resolution).

## Tests, parity and limitations

- 8 tests in `landnav_hydro_tests.blood`: options/frame/resolution, Strahler/tracing,
  watershed labeling, TWI/HAND analytic slope, end-to-end compute/errors, and embedded
  `hydro_richdem_reference.json` invariants (fill, max fill/volume/surface, D8 agreement,
  flow-accumulation acyclicity).
- Validated by committed `parity/analyses.py` against fresh official Rust `stone_mountain`
  (run in temp dirs, read-only maps): flow_accum bit-exact, TWI 8 cells (max 1.14e-5), HAND
  2 cells (max 3.05e-5), stats JSON exact/≤1e-12, streams/basins properties/counts exact,
  coordinates ≤2.84e-14°.
- Limits: projected north-up single-band DEMs only; no automatic config warp in the CLI;
  no `.rgis`/cartography integration; parity is checked through `parity/analyses.py` (wired
  into `tools/verify_all.sh` when a `landnav-maps` checkout/official binary exists).

```sh
blood test .               # workspace: 248 tests (this package: 8)
blood lint landnav-hydro
```
