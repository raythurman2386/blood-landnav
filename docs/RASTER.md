# Raster, DEM preparation and warp

`packages/landnav-raster` (`caps: []`) is the pure raster layer used by terrain, viewshed,
vector, hydro and analysis. It owns the `Raster` value type and byte-level GeoTIFF/HGT
format handling; `landnav-kit` owns all file reads/writes. Full API names and line-level
layout are in [`packages/landnav-raster/README.md`](../packages/landnav-raster/README.md).

## Raster model and GeoTIFF

- `Raster { cols, rows, data: RasterData, nodata: Option<f64>, epsg: Option<u32>,
  transform: GeoTransform, pixel_is_point: bool, mask: Option<Vec<bool>>, scale: f64,
  offset: f64, vertical_epsg: Option<u32>, vertical_citation: Option<str>,
  vertical_units: Option<u16>, horizontal_grid/horizontal_method/vertical_grid/vertical_method:
  Option<str>, horizontal_accuracy_m/vertical_accuracy_m: Option<f64> }` with
  `GeoTransform { x0, dx, rx, y0, ry, dy }` in GDAL convention; `RasterData` supports
  `U8`, `U16`, `I16`, `U32`, `I32`, `F32`, `F64`. New fields have defaults (`.None` /
  identity scale-offset) so existing struct literals keep working. `copy_crs_metadata`,
  `copy_vertical_metadata`, `set_vertical_datum`, `Raster.vertical_crs` and
  `Raster.horizontal_datum` manage explicit vertical CRS and grid provenance; no metadata
  is ever guessed.
- **Validity and masks.** `mask` is an explicit row-major valid-pixel flag vector separate
  from the numeric nodata sentinel (`false` = invalid hole even when the stored sample is
  finite and not nodata; `.None` = no separate mask; malformed lengths are ignored).
  Effective cell validity (`Raster.valid_mask(r)`, `Raster.is_valid_cell(r, x, y)`) is the
  explicit mask AND a buffered finite sample that is not the numeric nodata sentinel
  (NaN-aware). `Raster.raw_values_f64` / `raw_sample` expose stored samples;
  `Raster.values_f64` / `sample` return physical values (`raw * scale + offset`) for valid
  cells and the physical nodata sentinel (or NaN) for invalid/masked/missing cells and
  non-finite scale/offset. `Raster.physical_nodata` reports the scaled nodata sentinel and
  `Raster.sampling_values_f64` replaces invalid cells with NaN for resampling kernels.
- **Band scale/offset.** Stored samples stay raw in `Raster.data` and `nodata` stays in raw
  storage units (GDAL convention); `scale`/`offset` map valid samples to physical values.
  Each `Raster` constructor/operation that derives from an input preserves the metadata;
  invalid/masked/nodata cells are never scaled into fake elevations.
- `parse_geotiff(bytes) -> Raster fails { RasterError }` reads classic single-band TIFF:
  little/big endian, strips or tiles, uncompressed, Adobe Deflate (8) or LZW (5), predictor
  1, integer horizontal predictor 2, and floating-point byte-plane predictor 3 (for 32/64-bit
  float samples), 8/16/32-bit integer and 32/64-bit float, `GDAL_NODATA`,
  `ModelPixelScale`/`ModelTiepoint`/`ModelTransformation`, GeoKey EPSG and
  `GTRasterTypeGeoKey` PixelIsPoint (stored in `transform` using GDAL's corner convention;
  rotated `ModelTransformation` + PixelIsPoint also round-trips). It also parses
  `GDAL_METADATA` `SCALE`/`OFFSET` items into `scale`/`offset`, vertical CRS GeoTIFF keys
  (`VerticalCSTypeGeoKey` 4096, `VerticalCitationGeoKey` 4097, `VerticalUnitsGeoKey` 4099,
  `GTCitationGeoKey` 1026 fallback) and `GDAL_METADATA` `LANDNAV_*` grid provenance items,
  and GDAL internal mask IFDs (`NewSubfileType` bit 4, 8-bit single-band strips/tiles) into
  the explicit `mask`. The tiled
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
  uncompressed so JS can decode without inflate). When `scale != 1`/`offset != 0` the
  writers emit an out-of-line `GDAL_METADATA` tag; when a well-formed explicit `mask` is
  present they append a classic uncompressed 8-bit internal mask IFD linked from the first
  IFD (`NewSubfileType = 4`), which `parse_geotiff` reads back. Vertical metadata writes
  `VerticalCSTypeGeoKey`/`VerticalCitationGeoKey`/`VerticalUnitsGeoKey` and
  `GTCitationGeoKey` (GeoAsciiParams) with GeoKeyDirectory minor revision 1; GDAL 3.13 reads
  the result as a compound CRS (e.g. `EPSG:4326+3855`). `GDAL_METADATA` items
  `LANDNAV_HORIZONTAL_GRID`/`_METHOD`/`_ACCURACY_M` and `LANDNAV_VERTICAL_*` round-trip when
  present; plain rasters without them keep byte-identical legacy output.
- `Raster.sample`/`values_f64`/`data_type` are bounds-safe and never trap on ragged buffers;
  invalid/masked cells read back as the physical nodata sentinel (or NaN when absent).

Limits: no BigTIFF, multi-band, overviews, or compression other than 1 (none), 5 (LZW) and
8 (Deflate); PackBits/JPEG/WebP are rejected. The writer emits an uncompressed single-strip
TIFF or multi-strip Deflate with official `BLOCKYSIZE` blocking (GDAL/terrio block layout
matches; per-strip compressed stream bytes can differ from official zlib/terrio while
pixels/transform/EPSG/nodata match). No rotated terrain input, no general CRS catalog, and
no network access in the pure package (host `landnav-kit prep` owns live DEM downloads).

## DEM preparation ops

`ops.blood` matches GDAL/`landnav-maps` arithmetic for the prep subset:

- `clamp_sea(r)` — values below 0 m, nodata and NaN become 0 m; nodata is cleared (fresh Area
  raster), matching `dem.rs::clamp_sea` / `gdal raster calc`. An explicit `mask` and band
  scale/offset metadata are preserved (masked cells stay invalid rather than becoming sea).
- `scale_linear(r, src_min, src_max, dst_min, dst_max)` / `write_feet(r)` — exact GDAL
  `translate -scale` arithmetic; `write_feet` uses `0..1000 m -> 0..3280.839895013 ft` and
  changes a declared vertical unit from 9001 metre to 9002 foot. Both preserve the input
  mask, scale/offset and vertical/grid provenance metadata.
- `affine_values(r, scale, offset)`, `raster_from_values(template, values)`, `round_half_up`.
- `translate_projwin(r, ulx, uly, lrx, lry, Resampling.Nearest|Bilinear)` — GDAL
  `-projwin` window semantics including PixelIsPoint corner-grid handling. Resampling uses
  raw stored samples but skips invalid/masked holes (bilinear renormalizes remaining valid
  weights); an explicit input mask yields a resampled output mask, and scale/offset metadata
  is preserved.

`hgt.blood`: `parse_hgt(name, bytes)` and `parse_hgt_gz(name, gz_bytes)` decode SRTM
`.hgt`/`.hgt.gz` tiles (big-endian Int16, pixel-is-point) with `hgt_origin` and `base_name`.
HGT keeps the SRTM `-32768` numeric nodata sentinel (no separate explicit mask); effective
validity (`valid_mask`, `values_f64`, `sample`) excludes those samples consistently. HGT
tiles are tagged with explicit vertical CRS metadata (`vertical_epsg = 5773`, citation
`EGM96 height`, units 9001) because SRTM elevations are EGM96 orthometric.

`dem_plan.blood`: offline source planning and `dem_source.json` rendering. `plan_offline`
selects the candidate family/chain (Copernicus GLO-30/GLO-90, Skadi SRTM, USGS 3DEP 1/3″,
`auto`, fallback, sea `clamp`/`keep`), names 1° tiles/URLs, records gaps/requested/fallback
from optional cached tile-list text, and `dem_source_json(plan)` formats the pretty JSON.
No network access happens here; host `landnav-kit prep` downloads missing tiles/rasters.

`mosaic.blood`: `vrt_xml(VrtSpec)` renders a `gdalbuildvrt`-style VRT (WGS 84/NAD83 WKT),
`mosaic_rasters` merges same-CRS north-up tiles in memory (finest resolution, first valid
source wins, gaps nodata; masked/nodata tile cells are skipped; cap
`MAX_MOSAIC_CELLS = 500_000_000`, enough for four full 10812×10812 3DEP tiles),
`snap_bbox` / `crop_snap_nearest` match `dem.rs::snap` and nearest-sampled mosaic crops,
including the official 16-decimal GDAL geotransform rounding before snap (`thresh=true`).
When any contributing tile has an explicit mask the mosaic gains an explicit valid mask
(gaps/holes false), and scale/offset metadata follows the template.

## Warp and resampling

`warp.blood` is a pure GDAL 3.12-compatible warp subset:

- Kernels: `sample_nearest`, fixed 4-tap `sample_bilinear_four` (edge clamp, nodata taps
  skipped/renormalized) and `sample_bilinear_scaled` with GDAL 3.12 window-ratio scaling
  (`axis_range_scale`, 0.95 four-tap threshold).
- CRS transforms: `nad83_to_wgs84`/`wgs84_to_nad83` implement the legacy null transform
  outside Hawaii and Helmert `NAD83 to WGS 84 (3)` inside Hawaii (`is_hawaii`) for parity.
  Grid-backed `warp_nad83_to_wgs84_with_grid`, `suggested_nad83_to_wgs84_grid_with_grid` and
  `warp_geographic_to_utm_with_grid` call `landnav_geo.transform_horizontal` with an explicit
  NTv2 grid/descriptor, reject missing/mismatched grids, and record grid name/method/declared
  accuracy on the output (`horizontal_grid`, `horizontal_method`, `horizontal_accuracy_m`).
  `OpError.Datum(DatumError)` carries policy/grid failures; unsupported CRS return typed
  `OpError`.
- `warp_geographic_to_utm(raster, dst_epsg, xmin, ymin, xmax, ymax, resolution, resampling,
  error_threshold)` transforms a WGS 84/NAD83 geographic raster onto a target UTM frame with
  GDAL/terrio's approximate row transformer (default error threshold 0.125 px, row chunking
  512 aligned).
- `suggested_nad83_to_wgs84_grid(src)` reproduces `GDALSuggestedWarpOutput2` grid selection;
  `warp_nad83_to_wgs84(src, resampling, error_threshold)` emits the warped WGS 84 raster.
  Kernels operate on raw samples with invalid/masked cells excluded; an explicit input
  mask is resampled to an output mask, scale/offset metadata is preserved, and numeric
  nodata continues to use the nodata fill sentinel (no synthesized mask for legacy parity).

`datum_ops.blood` adds pure vertical conversion:
`convert_raster_vertical(src, src_crs, dst_crs, src_desc, src_grid, dst_desc, dst_grid)`
applies `landnav_geo.transform_vertical` per cell on floating-point geographic/UTM rasters
(`height = physical raw*scale+offset`, output identity scale/offset), carries explicit masks
and nodata, rejects integer storage, missing grids, out-of-coverage and all-nodata taps
with `OpError.Datum(...)`, and writes destination vertical EPSG/citation/units plus grid
name(s), method and declared accuracy. It does not extrapolate or fall back to identity.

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
  [--bilinear|--near] [--et E] [--grid grid.gsb] [--grid-name N] [--grid-accuracy-m A]
landnav-kit warp-nad83 <in.tif> <out.tif> [--bilinear|--near] [--et E] \
  [--grid grid.gsb] [--grid-name N] [--grid-accuracy-m A]
landnav-kit vertical-convert <in.tif> <out.tif> --from <datum> --to <datum> \
  [--grid grid.gtx] [--src-grid grid.gtx] [--dst-grid grid.gtx] [--grid-name N] [--accuracy-m A]
landnav-kit plan-dem <config.json> <out.json> [--cop30 FILE] [--cop90 FILE]
```

All CLI outputs are written as Deflate classic GeoTIFFs except JSON/SVG/GeoJSON/GPKG
outputs. `translate-projwin` uses nearest resampling only at the CLI; `hgt --clamp` applies
`clamp_sea` after cropping. `plan-dem` requires `prep.bbox` and rejects legacy explicit DEM
sources (no `dem_source.json`); `--cop30/--cop90` accept cached `terrio info --json`-style
tile listings.

## Tests, parity and limits

- 39 tests (`landnav_raster_tests.blood` 17, `prep_tests.blood` 10, `property_tests.blood`
  3, `mask_tests.blood` 5, `datum_raster_tests.blood` 4): every data type round-trip,
  vertical GeoTIFF keys/provenance round-trip, NTv2 grid-backed warp provenance/shift and
  refusal, GTX vertical conversion/shift/refusal, feet unit metadata and crop/scale metadata
  preservation, deflate/predictor/tile/big-endian
  fixtures, tiled/striped LZW + predictor-3 Float32 fixtures, multi-strip DEFLATE
  `block_y`/array tags/partial last strip for both 8 KiB and 64 KiB budgets, rotated
  PixelIsPoint round-trips, malformed classification, arbitrary bytes never trap,
  mutated/truncated TIFF never traps, random rasters round-trip, clamp/feet/translate/
  NAD83/warp/VRT/mosaic constants, explicit masks separate from numeric nodata/NaN,
  internal GeoTIFF mask round-trip, GDAL `SCALE`/`OFFSET` metadata round-trip,
  translate/mosaic/warp/crop mask propagation, and HGT `-32768` validity.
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
- Not implemented: a general EPSG catalog, arbitrary projection support, GeoTIFF grid
  formats/NADCON5/velocity datums, raster algebra beyond the prep ops, live network
  fetching in the pure package, GDAL VRT reading, BigTIFF/multi-band, PackBits/JPEG
  compression. External `.msk` sidecar masks and compressed mask IFDs are not written
  (internal masks are written uncompressed; mask IFDs read accepts none/LZW/Deflate strips
  and tiles). `scale`/`offset` apply to single-band values only; complex/multi-band
  scale-per-sample metadata is not supported. Derived terrain/hydro/viewshed/science
  rasters do not yet copy vertical/grid provenance metadata.

```sh
blood test .          # workspace: 294 tests
blood lint landnav-raster
```
