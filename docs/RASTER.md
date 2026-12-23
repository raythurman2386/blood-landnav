# Raster, DEM preparation and warp

`packages/landnav-raster` (`caps: []`) is the pure raster layer used by terrain, viewshed,
vector, hydro and analysis. It owns the `Raster` value type and byte-level GeoTIFF/HGT
format handling; `landnav-kit` owns all file reads/writes. Full API names and line-level
layout are in [`packages/landnav-raster/README.md`](../packages/landnav-raster/README.md).

## Raster model and GeoTIFF

- `Raster { cols, rows, data: RasterData, nodata: Option<f64>, epsg: Option<u32>,
  transform: GeoTransform, pixel_is_point: bool }` with `GeoTransform { x0, dx, rx, y0, ry, dy }`
  in GDAL convention; `RasterData` supports `U8`, `U16`, `I16`, `U32`, `I32`, `F32`, `F64`.
- `parse_geotiff(bytes) -> Raster fails { RasterError }` reads classic single-band TIFF:
  little/big endian, strips or tiles, uncompressed, Adobe Deflate (8) or LZW (5), predictor
  1, integer horizontal predictor 2, and floating-point byte-plane predictor 3 (for 32/64-bit
  float samples), 8/16/32-bit integer and 32/64-bit float, `GDAL_NODATA`,
  `ModelPixelScale`/`ModelTiepoint`/`ModelTransformation`, GeoKey EPSG and
  `GTRasterTypeGeoKey` PixelIsPoint (stored in `transform` using GDAL's corner convention;
  rotated `ModelTransformation` + PixelIsPoint also round-trips). The tiled
  Deflate/LZW + predictor-3 Float32 combinations used by Copernicus GLO-30 and USGS 3DEP
  COGs are covered by GDAL-generated fixtures; a full real USGS 10812×10812 Float32
  3DEP COG (43×43 256×256 LZW + predictor-3 tiles, nodata `-999999`) also decoded and
  cropped to `slade` in 5.2 s / 1.38 GiB RSS with 0 pixel diffs vs official.
- `write_geotiff(r)` emits one uncompressed classic little-endian single-band strip;
  `write_geotiff_deflate(r)` emits blocked multi-strip Adobe Deflate using the official
  `dem.rs::gdal_geotiff_options` formula (`deflate_block_rows`:
  `block_y = max(1, 8192 / (cols * bytes_per_sample))` clamped to `rows`,
  `RowsPerStrip = block_y`, whole-row strips with a partial last strip, and 4-byte-aligned
  `LONG` `StripOffsets`/`StripByteCounts` arrays when >1 strip). `write_geotiff_deflate_default(r)`
  uses terrio's default 64 KiB strip budget (`terrio_deflate_block_rows`:
  `block_y = max(1, 65536 / row_bytes)` clamped to rows) for analysis/terrain/hydro/science/
  feet outputs. Both list blocks in the same layout as GDAL/terrio and include
  `GTModelTypeGeoKey` + EPSG GeoKey (and optional PixelIsPoint). The kit uses the appropriate
  Deflate variant for all outputs (except the browser demo WASM adapter, which writes
  uncompressed so JS can decode without inflate).
- `Raster.sample`/`values_f64`/`data_type` are bounds-safe and never trap on ragged buffers.

Limits: no BigTIFF, multi-band, overviews, or compression other than 1 (none), 5 (LZW) and
8 (Deflate); PackBits/JPEG/WebP are rejected. The writer emits an uncompressed single-strip
TIFF or multi-strip Deflate with official `BLOCKYSIZE` blocking (GDAL/terrio block layout
matches; per-strip compressed stream bytes can differ from official zlib/terrio while
pixels/transform/EPSG/nodata match). No rotated terrain input, no general CRS catalog, and
no network access in the pure package (host `landnav-kit prep` owns live DEM downloads).

## DEM preparation ops

`ops.blood` matches GDAL/`landnav-maps` arithmetic for the prep subset:

- `clamp_sea(r)` — values below 0 m, nodata and NaN become 0 m; nodata is cleared (fresh Area
  raster), matching `dem.rs::clamp_sea` / `gdal raster calc`.
- `scale_linear(r, src_min, src_max, dst_min, dst_max)` / `write_feet(r)` — exact GDAL
  `translate -scale` arithmetic; `write_feet` uses `0..1000 m -> 0..3280.839895013 ft`.
- `affine_values(r, scale, offset)`, `raster_from_values(template, values)`, `round_half_up`.
- `translate_projwin(r, ulx, uly, lrx, lry, Resampling.Nearest|Bilinear)` — GDAL
  `-projwin` window semantics including PixelIsPoint corner-grid handling.

`hgt.blood`: `parse_hgt(name, bytes)` and `parse_hgt_gz(name, gz_bytes)` decode SRTM
`.hgt`/`.hgt.gz` tiles (big-endian Int16, pixel-is-point) with `hgt_origin` and `base_name`.

`dem_plan.blood`: offline source planning and `dem_source.json` rendering. `plan_offline`
selects the candidate family/chain (Copernicus GLO-30/GLO-90, Skadi SRTM, USGS 3DEP 1/3″,
`auto`, fallback, sea `clamp`/`keep`), names 1° tiles/URLs, records gaps/requested/fallback
from optional cached tile-list text, and `dem_source_json(plan)` formats the pretty JSON.
No network access happens here; host `landnav-kit prep` downloads missing tiles/rasters.

`mosaic.blood`: `vrt_xml(VrtSpec)` renders a `gdalbuildvrt`-style VRT (WGS 84/NAD83 WKT),
`mosaic_rasters` merges same-CRS north-up tiles in memory (finest resolution, first valid
source wins, gaps nodata; cap `MAX_MOSAIC_CELLS = 500_000_000`, enough for four full
10812×10812 3DEP tiles), `snap_bbox` / `crop_snap_nearest` match `dem.rs::snap` and
nearest-sampled mosaic crops, including the official 16-decimal GDAL geotransform rounding
before snap (`thresh=true`).

## Warp and resampling

`warp.blood` is a pure GDAL 3.12-compatible warp subset:

- Kernels: `sample_nearest`, fixed 4-tap `sample_bilinear_four` (edge clamp, nodata taps
  skipped/renormalized) and `sample_bilinear_scaled` with GDAL 3.12 window-ratio scaling
  (`axis_range_scale`, 0.95 four-tap threshold).
- CRS transforms: `nad83_to_wgs84`/`wgs84_to_nad83` implement null transform outside Hawaii
  and Helmert `NAD83 to WGS 84 (3)` inside Hawaii (`is_hawaii`); unsupported CRS return
  typed `OpError`.
- `warp_geographic_to_utm(raster, dst_epsg, xmin, ymin, xmax, ymax, resolution, resampling,
  error_threshold)` transforms a WGS 84/NAD83 geographic raster onto a target UTM frame with
  GDAL/terrio's approximate row transformer (default error threshold 0.125 px, row chunking
  512 aligned).
- `suggested_nad83_to_wgs84_grid(src)` reproduces `GDALSuggestedWarpOutput2` grid selection;
  `warp_nad83_to_wgs84(src, resampling, error_threshold)` emits the warped WGS 84 raster.

`landnav-terrain.warp_dem_to_utm` / `resample_dem_nearest` / `resample_dem_bilinear` wrap the
same warp for `DemGrid` (see [`TERRAIN.md`](TERRAIN.md)).

## CLI (landnav-kit)

```sh
landnav-kit info <input.tif>                 # compact metadata JSON, no values
landnav-kit dump <input.tif>                 # terrio-parity JSON incl. values
landnav-kit clamp-sea <in.tif> <out.tif>
landnav-kit feet <in.tif> <out.tif>
landnav-kit translate-projwin <in.tif> <out.tif> <ulx> <uly> <lrx> <lry>
landnav-kit hgt <in.hgt|.hgt.gz> <out.tif> <ulx> <uly> <lrx> <lry> [--clamp]
landnav-kit warp-utm <in.tif> <out.tif> <epsg> <xmin> <ymin> <xmax> <ymax> <res> \
  [--bilinear|--near] [--et E]
landnav-kit warp-nad83 <in.tif> <out.tif> [--bilinear|--near] [--et E]
landnav-kit plan-dem <config.json> <out.json> [--cop30 FILE] [--cop90 FILE]
```

All CLI outputs are written as Deflate classic GeoTIFFs except JSON/SVG/GeoJSON/GPKG
outputs. `translate-projwin` uses nearest resampling only at the CLI; `hgt --clamp` applies
`clamp_sea` after cropping. `plan-dem` requires `prep.bbox` and rejects legacy explicit DEM
sources (no `dem_source.json`); `--cop30/--cop90` accept cached `terrio info --json`-style
tile listings.

## Tests, parity and limits

- 30 tests (`landnav_raster_tests.blood` 17, `prep_tests.blood` 10, `property_tests.blood`
  3): every data type round-trip, deflate/predictor/tile/big-endian fixtures, tiled/striped
  LZW + predictor-3 Float32 fixtures, multi-strip DEFLATE `block_y`/array tags/partial last
  strip for both 8 KiB and 64 KiB budgets, rotated PixelIsPoint round-trips, malformed
  classification, arbitrary bytes never trap, mutated/truncated TIFF never traps, random
  rasters round-trip, clamp/feet/translate/NAD83/warp/VRT/mosaic constants.
- Measured parity (recorded in [`AGENTS.md`](../AGENTS.md) /
  [`packages/landnav-kit/README.md`](../packages/landnav-kit/README.md), read-only against
  `landnav-maps`): feet 0 pixel diff on `slade`/`fort_sill`; clamp-sea 0 diff on
  `monte_capanne`/`rapa_nui`; HGT 0 diff on `rapa_nui`, `uluru`, `machu_picchu`, `gobekli`,
  `thingvellir`; `warp-nad83` 19/19 pixel-exact; `warp-utm` bilinear bit-identical to
  terrio/GDAL; `plan-dem` 11/11 `dem_source.json` byte-exact. Output strip blocking matches
  official `dem.rs` (8 KiB) and terrio default (64 KiB) budgets across DEM, terrain,
  viewshed, hydro and science products. Real USGS 3DEP historical `n38w084` 10812×10812
  tile: 0/4,665,600 diffs for `dem_nad83`/`dem_wgs84`/`dem_ft` vs official (legacy and
  `usgs_auto` offline paths).
- The 45/45 terrio terrain/viewshed parity cases and `dump` checks exercise this reader/writer
  through the CLI and WASM demo.
- Not implemented: generic CRS/geoid models, arbitrary projection support, raster algebra
  beyond the prep ops, live network fetching in the pure package, GDAL VRT reading,
  BigTIFF/multi-band, PackBits/JPEG compression.

```sh
blood test .          # workspace: 260 tests
blood lint landnav-raster
```
