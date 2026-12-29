# Prep orchestration (`landnav-prep`)

`packages/landnav-prep` (`caps: []`, no FFI, no runtime dependencies) ports the
`landnav-maps` prep-stage planning (`src/prep.rs`, `scripts/prep_area.py`): config parsing,
stage masks/plans, offline DEM source planning/sea rules, and the shared UTM-warp +
hydrology preparation wrapper. Pure decoding/cache/merge/vectorization stays in the pure
packages (`landnav-raster`, `landnav-osm`, `landnav-prep`, `landnav-vector`). All
filesystem/stdio/env and host live-network work lives in `packages/landnav-kit`
(`prep_run.blood`, `http_host.blood`, `args.blood`, `main.blood`), using `curl` through
`.Process` with no FFI added to any pure package. Package API summary:
[`packages/landnav-prep/README.md`](../packages/landnav-prep/README.md).

## Package layout

| File | Contents |
|---|---|
| `prep.blood` | `PrepError`, `STAGES = [dem, contours, osm, hydro, terrain, viewshed, science, census]`, `StageMask`/`all()`/`none()`, `PrepOptions`/`parse_options` (`prep.bbox`, `units`, contour `interval`/`index_levels`/layer filenames, `prep.dem`/sea/legacy/tiles/fallback plus `horizontal_grid*`, `vertical*`/`vertical_*_grid*` datum options, `prep.osm`), `units_feet`, `contour_filenames`, `ContourSettings`/`contour_settings`, `parse_only`, `PrepPlan`/`make_plan`, `sea_mode_for`, `plan_dem_offline`, `dem_source_json_for`, `srtm_cache_names`, `HydroPrepResult`, `prepare_hydro` |
| Tests | `landnav_prep_tests.blood` (6 tests) + `mask_tests.blood` (1 test): prep options/contours/plan mask, stage filter + standalone analysis defaults, invalid prep fields, offline DEM sea/source plan, datum grid options parsing, tiny hydro warp+compute, buffered mask propagation through warp/crop/outputs |

## CLI (`landnav-kit prep`)

```text
landnav-kit prep <slug> --root <landnav-maps> [--data-dir IN] [--out-dir OUT] \
  [--only STAGES] [--science|--with-science] [--skip-existing] [--force] \
  [--skip-osm] [--in-place]
landnav-kit prep --config <area.json> [--root DIR] [--data-dir IN] [--out-dir OUT] ...
```

Options and semantics (verified in `args.blood`/`prep_run.blood`):

- `--root DIR` / `<slug>` loads `areas/<slug>.json` (with defaults); `--config area.json`
  loads one config file (with `extends` and defaults) and cannot be combined with a slug.
  `--root` defaults to `LANDNAV_REPO_ROOT` or upward search for `areas/` + `scripts/`.
- `--data-dir`/`--area` sets the input cache directory (default resolved data area).
  `--out-dir`/`--out` sets output; `--in-place` writes to the input directory and cannot be
  combined with `--out-dir`. If neither `--out-dir` nor `--in-place` is given, `--data-dir`
  is used as the output directory; otherwise the command fails rather than implicitly
  writing `<root>/data`.
- `--only STAGES` is a comma-separated subset of `dem,contours,osm,hydro,terrain,viewshed,
  science,census` or `all`. Without `--only`, all stages are eligible but analysis stages
  (`hydro`, `terrain`, `viewshed`) only run when enabled by `prep.*` config, `science` runs
  when enabled or `--science`/`--with-science` is passed, and `census` runs only when
  `prep.census_grid` is truthy. With an explicit `--only` subset, selected analysis stages
  run with defaults even if disabled in config; `--science` only forces science when the
  science stage is in the mask. `prep.hydro` accepts the official
  `stream_threshold_km2`/`min_basin_km2`/`resolution_m` plus Blood extensions `buffer_km`
  (default 0; DEM margin around the map frame, requires a DEM covering that margin) and
  `intermediates` (default false; writes `hydro_filled.tif`, `hydro_fdir.tif`,
  `hydro_stream_order.tif`, `hydro_basin_label.tif`).
- **Datum/geoid grids (`prep.dem.*`, opt-in):** `horizontal_grid` supplies an NTv2 (`.gsb`)
  grid used wherever the stage warps NAD83→WGS 84 (e.g. USGS DEMs), with optional
  `horizontal_grid_name` and `horizontal_grid_accuracy_m`; datum names default to the NTv2
  `SYSTEM_F`/`SYSTEM_T` header. `vertical` (alias `vertical_datum`) requests a target
  vertical datum (`ellipsoidal`, `NAVD88`, `EGM96`, `EGM2008`); `vertical_grid` and
  `vertical_out_grid` supply the GTX geoid grid(s) (ellipsoidal→orthometric uses
  `vertical_out_grid` or `vertical_grid`; orthometric→ellipsoidal uses `vertical_grid`;
  orthometric→orthometric needs both), with optional `*_grid_name` and
  `*_grid_accuracy_m`. Source metadata is assigned from the source plan (HGT/SRTM = EGM96,
  USGS = NAVD88, Copernicus = EGM2008), conversions are recorded in GeoTIFF vertical keys and
  `LANDNAV_*` provenance metadata, and `dem_ft.tif` keeps the vertical datum with vertical
  units changed to feet (9002). Missing/mismatched/out-of-grid operations fail explicitly.
- `--skip-existing` skips writing outputs that already exist; `--force` is mutually
  exclusive with it (normal runs overwrite/refresh outputs); `--skip-osm` requires the full
  cached `os_*.json` set in the input (otherwise fails with missing cache names).
- Inputs are cached/local first; live host DEM/OSM fetch runs only when caches/raw sources
  are absent (`--skip-osm` forces cached OSM only and never requests network). Missing
  inputs fail with explicit messages (or the live fetch error when network/transport fails).
  Deterministic mock tests set `LANDNAV_OSM_API_BASE`, `LANDNAV_OVERPASS_ENDPOINTS` and
  `LANDNAV_FETCH_SLEEP_MS=0`; `curl` must be on `PATH` for live fetches.

### Live acquisition (host-owned transport)

- **DEM sources**: Copernicus GLO-30/90 (cached `cop30_tileList.txt`/`cop90_tileList.txt`,
  1° bbox cells, ocean gap detection/GLO-90 rejection, HEAD checks, atomic `.part` download,
  decode tiled Deflate/LZW + predictor 3, in-memory mosaic, GDAL-rounded snap/crop); Skadi
  SRTM `.hgt.gz`/`.hgt` (HEAD check, gunzip, HGT cache reuse, crop, `-32768` nodata); USGS
  3DEP 1/3″ (`usgs_tileList`/`usgs_auto`/legacy single/tiles, tiled LZW + predictor-3
  Float32, in-memory mosaic, `translate_projwin`, NAD83→WGS 84 warp with Hawaii Helmert);
  legacy SRTM/USGS paths retained. Downloads land in `--out-dir` (never `<root>/data`),
  source fallback follows the official candidate chain, and non-legacy sources write exact
  pretty `dem_source.json` (`family`, `kind`, `requested`, `tiles`, `gaps`, `sea`,
  `vertical_datum`, `fallback_from`). `prep.units == "feet"` writes exact `dem_ft.tif`.
- **OSM sources**: `core_api` (canonical 5×5 bbox tiles, recursive SW/SE/NW/NE splits on
  HTTP 400 `too many nodes` up to depth 5, per-tile XML cache
  `osm_api_<w6>_<s6>_<e6>_<n6>.xml`, 4 attempts with `3*(attempt+1)` s retries, pure XML
  parse/merge/filter, cache build only for missing `os_*.json`); `overpass` (pure query
  groups/split hashes, POST `data=<urlencode_plus(query)>`, official 3-endpoint fallback with
  2 attempts each and retry sleeps, remark rejection, per-part caches
  `os_<name>_<i>_<sha1-10>.json`, `(type,id)` dedupe, exact caches); `overpass+core_api`
  (Overpass failure after first failing group logs fallback and runs core API; both failing
  is an error; core failure after successful Overpass is logged and tolerated).
- Raw tile/XML/part caches are reused from input/output directories, and reruns with complete
  caches issue no HTTP requests. DNS/transport errors map to explicit failure messages.

### Stages and outputs

1. **dem**: builds/writes `dem_wgs84.tif` from cached input or live download (legacy
   `srtm`/`usgs`/`copernicus`: cached HGT/HGT.GZ/NAD83/prepared DEM; non-legacy: cached tile
   listings and Copernicus/Skadi/USGS tiles or prepared `dem_wgs84.tif`), writes the
   `dem_nad83.tif` NW/NAD83 intermediate for USGS legacy/auto sources as official does,
   applies sea `clamp`/`keep`, writes `dem_source.json` for non-legacy sources (removes
   stale one for legacy), assigns known source vertical metadata (HGT/USGS/Copernicus),
   optionally warps with `prep.dem.horizontal_grid` and applies GTX vertical conversion, and
   writes `dem_ft.tif` (vertical units 9002) when `prep.units == "feet"`.
2. **contours**: requires `prep.interval`, `prep.index_levels` and `Intermediate Contours`/
   `Index Contours` layer filenames; writes intermediate/index contour GeoPackages from
   `dem_ft.tif` (feet) or `dem_wgs84.tif` (metres).
3. **osm**: copies valid cached `os_*.json` from input, uses cached core API XML tiles or
   Overpass part replies, or live host fetches, per `prep.osm` (`core_api`, `overpass`,
   `overpass+core_api`), honoring `skip_osm`, `split_queries`, `railway`, `veg_tags`, `sites`
   and `military_extra`, then vectorizes caches to GeoJSON layers (five line layers + present
   area layers).
4. **census** (config-gated): copies cached `census_housing.geojson`; raw Census ACLF/GPKG
   generation is the separate `landnav-kit census-grid <area>` command (see
   [`CLI.md`](CLI.md)), which supports all six 2026 regional Albers WKT1 grids (AS, GUCNMI,
   HIMOI, PRUSVI, AK, CONUS) with WGS 84 UTM targets; non-Albers source CRS and non-UTM
   targets are refused.
5. **hydro**: warps the prepared DEM to the UTM map frame (optionally buffered by
   `prep.hydro.buffer_km`, rounded up to whole pixels) and writes
   `hydro_flow_accum.tif`, `hydro_twi.tif`, `hydro_hand.tif`, configured streams/basins
   GeoJSON filenames, and `hydro_stats.json`; with buffering, rasters are cropped to the
   frame, vectors are clipped to the frame, and stats include `buffer_km`, `frame_cols`,
   `frame_rows` (`cols`/`rows` describe the buffered analysis grid). With
   `prep.hydro.intermediates: true`, also writes `hydro_filled.tif`, `hydro_fdir.tif`,
   `hydro_stream_order.tif`, `hydro_basin_label.tif`.
6. **terrain**: writes `terrain_slope.tif`, `terrain_aspect.tif`, `terrain_tri.tif`, cliff
   GeoJSON, `terrain_stats.json`.
7. **viewshed**: writes `viewshed.tif`, visible GeoJSON, `viewshed_stats.json` using
   observer config/`peaks.geojson` (output then input) or map center.
8. **science**: writes six `science_*.tif` rasters, `science_depressions.geojson`,
   `science_stats.json`.

## Capability, tests and limitations

- Pure package (`caps: []`); host `landnav-kit` owns all file/dir/stdio/env/process access,
  refuses implicit writes into `<root>/data`, and keeps live network transport in
  `http_host.blood` (`curl`).
- 5 pure unit tests; `landnav-kit` adds `prep` parser/flag tests. Committed external gates:
  `tools/parity/prep.py`, `tools/parity/osm.py`, `tools/parity/contours.py`, `tools/parity/analyses.py`,
  `tools/parity/live_prep.py` (deterministic mock HTTP) and `tools/parity/census.py` (cached CONUS grid +
  fixture-free synthetic regional HIMOI Albers WKT probe).
- Cached inputs are preferred; live network fetch is a fallback for DEM/OSM when caches are
  absent (raw Census grid generation is the separate `landnav-kit census-grid` command,
  supporting the six regional Albers WKT1 source grids with WGS 84 UTM targets only;
  non-Albers source CRS and non-UTM targets are refused). `--force` is accepted for explicit
  overwrite semantics (and rejected with `--skip-existing`), matching the default overwrite
  behavior.
- Real Copernicus/SRTM downloads were verified pixel-exact in development (Mount Everest,
  Monte Capanne, Rapa Nui). Real USGS 3DEP was also validated end-to-end: the historical
  `slade` tile
  `https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/13/TIFF/historical/n38w084/USGS_13_n38w084_20170202.tif`
  (454,604,429 bytes, MD5 `eb1008e48fc76a694af1c0bc165b78a8`, 10812×10812 Float32 COG,
  43×43 256×256 tiles, LZW + predictor 3, nodata `-999999`) was decoded and cropped by
  Blood `prep --only dem` to `dem_nad83.tif`/`dem_wgs84.tif`/`dem_ft.tif` (2160×2160
  Float32, 4,665,600 cells) with **0 pixel diffs / max abs 0** and exact metadata against
  committed `data/slade` and fresh official (legacy 5.2 s / 1.38 GiB RSS). The `usgs_auto`
  path (`prep.dem.kind = "auto"`, internally `usgs_auto`) also produced byte-identical
  rasters and exact `dem_source.json` (7.4 s / 3.09 GiB RSS; 0/4,665,600 diffs vs official
  on the same tile). A direct single-stream live `curl` fetch of the 455 MB tile hit the
  300 s timeout at observed bandwidth (~1.3 MB/s); the live host-`curl` path was verified
  against a localhost range server serving the same MD5-exact bytes. The `dem_tiles.vrt`
  intermediate is not written (in-memory mosaic; cap 500M cells). Output GeoTIFFs match
  pixels/transform/EPSG/nodata/type and use official `BLOCKYSIZE` multi-strip DEFLATE
  blocking (DEM `dem.rs` 8 KiB budget; analysis/terrain/hydro/science/feet terrio default
  64 KiB budget); GDAL/terrio block layout matches, while per-strip compressed stream bytes
  can differ from official zlib/terrio. Raw tile fixtures are not committed; USGS format
  remains covered by pure GDAL fixtures, a synthetic tiled tile, and optional on-demand
  `LANDNAV_LIVE=1 python3 tools/parity/live_dem.py --kit <landnav-kit> --landnav-maps
  <landnav-maps>` (skips by default; never in CI/offline gates).
- Hydro/terrain/viewshed/science stages reuse the pure packages' limits (projected/north-up
  rasters, UTM target, etc. — see [`TERRAIN.md`](TERRAIN.md)). Band scale/offset is applied
  before analysis; explicit valid-pixel masks and nodata/NaN holes propagate through the UTM
  warp, buffered hydro computation, frame crop and all analysis outputs. Hydro excludes holes
  from flow and treats them as open drains (no fake depressions/barriers); terrain, science
  and viewshed mark hole-affected cells invalid instead of treating nodata as elevation.

```sh
blood test .               # workspace: 295 tests (this package: 7)
blood lint landnav-prep    # 0 findings
```
