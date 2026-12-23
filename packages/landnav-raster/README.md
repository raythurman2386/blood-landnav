# landnav-raster

Pure-Blood (`caps: []`, no FFI, no runtime dependencies) raster model, classic GeoTIFF
reader/writer, DEM preparation helpers, offline DEM source planning and GDAL-compatible
resampling/warp. Hosts own all file and network I/O; bytes go in and out.

## Layout

| File | Contents |
|---|---|
| `landnav_raster.blood` | `DataType`, `RasterData`, `GeoTransform`, `Raster` (`cols`, `rows`, `data`, `nodata`, `epsg`, `transform`, `pixel_is_point`, optional `mask`, band `scale`/`offset`, vertical CRS `vertical_epsg`/`vertical_citation`/`vertical_units`, datum provenance `horizontal_grid`/`horizontal_method`/`horizontal_accuracy_m`/`vertical_grid`/`vertical_method`/`vertical_accuracy_m`), `RasterError`, `Raster.data_type`, validity helpers (`valid_mask`, `is_valid_cell`, `cell_count`, `nodata_matches`, `physical_nodata`, `scale_offset_valid`), raw/physical readers (`raw_values_f64`, `raw_sample`, `values_f64`, `sample`, `sampling_values_f64`), CRS metadata helpers (`copy_crs_metadata`, `copy_vertical_metadata`, `set_vertical_datum`, `Raster.vertical_crs`, `Raster.horizontal_datum`) |
| `tiff_parse.blood` | `parse_geotiff(bytes) -> Raster fails { RasterError }`: classic single-band TIFF/GeoTIFF, strips or tiles, little/big endian, uncompressed, Adobe Deflate (8) or LZW (5), predictor 1/2/3 (including floating-point byte-plane predictor 3 for 32/64-bit floats), 8/16/32-bit integer and 32/64-bit float, `GDAL_NODATA`, `ModelPixelScale`/`ModelTiepoint`/`ModelTransformation` (including rotated PixelIsPoint), EPSG GeoKeys, `GTRasterType` PixelIsPoint, `GDAL_METADATA` `SCALE`/`OFFSET`, GDAL internal mask IFDs (`NewSubfileType` bit 4) |
| `tiff_write.blood` | `write_geotiff(r) -> Vec<u8>` (one uncompressed strip), `write_geotiff_deflate(r)` (multi-strip Adobe Deflate with official `dem.rs` `BLOCKYSIZE` budget via `deflate_block_rows`) and `write_geotiff_deflate_default(r)` (terrio default 64 KiB budget via `terrio_deflate_block_rows`): classic little-endian single-band GeoTIFF with block arrays, `GTModelType` + EPSG GeoKeys, optional `GDAL_METADATA` scale/offset and appended uncompressed 8-bit internal mask IFD when `mask` is present |
| `ops.blood` | `clamp_sea` (negative/NaN/nodata → 0, clears nodata), `round_half_up`, `raster_from_values`, `scale_linear`, `write_feet` (exact `landnav-maps` 0..1000 m → 0..3280.839895013 ft scale), `affine_values`, `translate_projwin` (GDAL `-projwin` nearest/bilinear semantics), `Resampling`, `OpError` |
| `hgt.blood` | SRTM HGT tile reader: `base_name`, `hgt_origin`, `parse_hgt`, `parse_hgt_gz` (big-endian Int16, 3601²/1201² etc., pixel-is-point georeferencing), `HgtError` |
| `dem_plan.blood` | Offline DEM source planning: `PlanError`, `family`, `vertical_datum`, `terrain_credit`, `is_legacy`, `in_us`, `candidates`, `DemRequest`, `planned_family`, `sea_mode`, `ns`/`ew`, `cells`, `cop_name`/`cop_url`, `skadi_url`, `usgs_url`, `url_basename`, `token_in_list`, `SourcePlan`, `plan_offline`, `dem_source_json` |
| `mosaic.blood` | `VrtTile`, `VrtSpec`, `vrt_xml`, `mosaic_rasters` (cap `MAX_MOSAIC_CELLS = 500_000_000`), `snap_bbox`, `crop_snap_nearest` (GDAL 16-decimal geotransform rounding before snap/crop) |
| `warp.blood` | `WarpKind`, `sample_nearest`, `sample_bilinear_four`, `sample_bilinear_scaled`, `axis_range_scale`, `is_hawaii`, `nad83_to_wgs84`, `wgs84_to_nad83`, `warp_geographic_to_utm`, `suggested_nad83_to_wgs84_grid`, `warp_nad83_to_wgs84` (GDAL 3.12 kernel scales, approximate row transformer, legacy Hawaii Helmert / null NAD83→WGS84), plus grid-backed `warp_nad83_to_wgs84_with_grid`, `suggested_nad83_to_wgs84_grid_with_grid`, `warp_geographic_to_utm_with_grid` (NTv2 via `landnav-geo`, output provenance metadata) |
| `datum_ops.blood` | `convert_raster_vertical(src, src_crs, dst_crs, src_desc, src_grid, dst_desc, dst_grid)`: explicit GTX vertical conversion over floating-point geographic/UTM rasters with mask/nodata propagation, provenance metadata and typed `OpError.Datum` failures |
| Tests | `landnav_raster_tests.blood` (17), `prep_tests.blood` (10), `property_tests.blood` (3), `mask_tests.blood` (5), `datum_raster_tests.blood` (4): 39 tests total |

## Guarantees and parity

- Reading/writing round-trips every `RasterData` type; arbitrary/mutated/truncated bytes and
  random rasters are covered by properties and never trap.
- `mask: Option<Vec<bool>>` is an explicit valid-pixel mask separate from the numeric
  nodata sentinel (default `.None`; malformed lengths ignored). Effective validity is mask
  AND finite AND not nodata (NaN-aware). `scale`/`offset` default to identity; stored samples
  and nodata remain raw, `values_f64`/`sample` return physical values (`raw*scale+offset`)
  for valid cells and physical nodata/NaN at invalid/masked cells. Internal GeoTIFF mask
  and GDAL metadata `SCALE`/`OFFSET` parse/write round-trip; crop/translate/mosaic/warp and
  clamp/scale/feet propagate masks and metadata (bilinear renormalizes valid weights);
  HGT keeps its `-32768` nodata sentinel and resolves it through `valid_mask`.
- `clamp_sea` / `write_feet` / `warp_nad83_to_wgs84` / `warp_utm` / `plan-dem` feed the
  `landnav-kit` DEM prep commands; see measured parity in
  [`packages/landnav-kit/README.md`](../landnav-kit/README.md):
  feet 0 pixel diff on `slade`/`fort_sill`; clamp-sea 0 diff on `monte_capanne`/`rapa_nui`;
  SRTM HGT 0 diff on five areas; `warp-nad83` 19/19 pixel-exact; `warp-utm` bilinear
  bit-identical to terrio/GDAL; `plan-dem` 11/11 `dem_source.json` byte-exact. Real USGS
  3DEP historical `n38w084` 10812×10812 Float32 tile (43×43 256×256 LZW + predictor-3
  tiles) decoded/cropped with 0/4,665,600 diffs vs official in legacy and `usgs_auto`
  offline prep (5.2 s / 1.38 GiB RSS legacy; 7.4 s / 3.09 GiB RSS with in-memory full-tile
  mosaic; `dem_nad83` intermediate included). Output `RowsPerStrip` matches official
  `dem.rs` (8 KiB budget) for DEM rasters and terrio default (64 KiB budget) for
  analysis/terrain/hydro/science/feet outputs; compressed strip bytes may differ.
- `landnav-kit info`/`dump` and all 45 terrio terrain/viewshed fixtures exercise the reader;
  see [`docs/RASTER.md`](../../docs/RASTER.md).

## Limitations

- Classic single-band TIFF/GeoTIFF only. BigTIFF, multi-band images, overviews, JPEG/WebP/
  PackBits compression (reader), tiled/compressed writer output and rotated terrain inputs
  are unsupported. Reader supports uncompressed, Deflate and LZW with predictor 1/2/3
  (tiled and striped; real Copernicus/SRTM/USGS 3DEP formats validated, including a full
  10812×10812 USGS 3DEP tile in scratch; raw tiles are not committed). The writer emits one
  uncompressed strip for `write_geotiff`, or multi-strip Adobe Deflate with official
  `BLOCKYSIZE` blocking in `write_geotiff_deflate`/`write_geotiff_deflate_default` (whole
  rows, partial last strip, LONG offset/count arrays); block layout matches GDAL/terrio,
  while per-strip compressed stream bytes can differ from official zlib/terrio.
  `mosaic_rasters` rejects mosaics above 500M cells and uses f64 staging (~3.1 GiB peak RSS
  for a full single 3DEP tile path).
- CRS support is limited to storing horizontal EPSG plus explicit vertical CRS/grid
  provenance metadata and explicit WGS 84 / NAD83 warp paths (geographic ↔ UTM, legacy
  NAD83→WGS84 null/Hawaii, or NTv2 grid-backed NAD83↔WGS84). Vertical conversion uses
  supplied GTX grids (`landnav-geo`); there is no EPSG catalog, grid download, GeoTIFF grid
  format or arbitrary projection engine.
- `plan_offline` builds URLs/tile names from config and optional tile listings only; this
  package performs no downloads/fetches (host `landnav-kit prep` owns live DEM acquisition
  through `curl`). VRT/mosaic helpers are pure in-memory planning and assembly, not a GDAL
  VRT reader.
- `write_geotiff*` expects `cols * rows` samples matching the typed buffer; hostile dimensions
  are the caller's responsibility.

## Tests and lints

```sh
blood test packages/landnav-raster   # or `blood test .` at the workspace root
blood lint landnav-raster
```

Both pass with 0 findings; workspace total is 294 tests.
