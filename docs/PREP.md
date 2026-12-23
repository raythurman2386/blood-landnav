# Prep orchestration (`landnav-prep`)

`packages/landnav-prep` (`caps: []`, no FFI, no runtime dependencies) ports the
`landnav-maps` prep-stage planning (`src/prep.rs`, `scripts/prep_area.py`): config parsing,
stage masks/plans, offline DEM source planning/sea rules, and the shared UTM-warp +
hydrology preparation wrapper. All filesystem/stdio/env work and the `landnav-kit prep`
command live in `packages/landnav-kit/prep_run.blood` plus `args.blood`/`main.blood`.
Package API summary: [`packages/landnav-prep/README.md`](../packages/landnav-prep/README.md).

## Package layout

| File | Contents |
|---|---|
| `prep.blood` | `PrepError`, `STAGES = [dem, contours, osm, hydro, terrain, viewshed, science, census]`, `StageMask`/`all()`/`none()`, `PrepOptions`/`parse_options` (`prep.bbox`, `units`, contour `interval`/`index_levels`/layer filenames, `prep.dem`/sea/legacy/tiles/fallback, `prep.osm`), `units_feet`, `contour_filenames`, `ContourSettings`/`contour_settings`, `parse_only`, `PrepPlan`/`make_plan`, `sea_mode_for`, `plan_dem_offline`, `dem_source_json_for`, `srtm_cache_names`, `HydroPrepResult`, `prepare_hydro` |
| Tests | `landnav_prep_tests.blood` (5 tests): prep options/contours/plan mask, stage filter + standalone analysis defaults, invalid prep fields, offline DEM sea/source plan, tiny hydro warp+compute |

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
  science stage is in the mask.
- `--skip-existing` skips writing outputs that already exist; `--force` is mutually
  exclusive with it (normal runs overwrite/refresh outputs); `--skip-osm` requires the full
  cached `os_*.json` set in the input (otherwise fails with missing cache names).
- All inputs are cached/local: **no live network fetches** occur. Missing cached DEM/OSM
  inputs fail with explicit messages.

### Stages and outputs

1. **dem**: builds/writes `dem_wgs84.tif` from cached input (legacy `srtm`/`usgs`/
   `copernicus`: cached HGT/HGT.GZ/NAD83/prepared DEM; non-legacy: cached tile listings and
   Copernicus/Skadi/USGS tiles or prepared `dem_wgs84.tif`), applies sea `clamp`/`keep`,
   writes `dem_source.json` for non-legacy sources (removes stale one for legacy), and
   writes `dem_ft.tif` when `prep.units == "feet"`.
2. **contours**: requires `prep.interval`, `prep.index_levels` and `Intermediate Contours`/
   `Index Contours` layer filenames; writes intermediate/index contour GeoPackages from
   `dem_ft.tif` (feet) or `dem_wgs84.tif` (metres).
3. **osm**: copies valid cached `os_*.json` from input, replays cached core API XML tiles or
   Overpass part replies per `prep.osm` (`core_api`, `overpass`, `overpass+core_api`), then
   vectorizes caches to GeoJSON layers (five line layers + present area layers).
4. **census** (config-gated): copies cached `census_housing.geojson`; raw Census ACLF/GPKG
   generation is not implemented offline.
5. **hydro**: warps the prepared DEM to the UTM map frame and writes
   `hydro_flow_accum.tif`, `hydro_twi.tif`, `hydro_hand.tif`, configured streams/basins
   GeoJSON filenames, and `hydro_stats.json`.
6. **terrain**: writes `terrain_slope.tif`, `terrain_aspect.tif`, `terrain_tri.tif`, cliff
   GeoJSON, `terrain_stats.json`.
7. **viewshed**: writes `viewshed.tif`, visible GeoJSON, `viewshed_stats.json` using
   observer config/`peaks.geojson` (output then input) or map center.
8. **science**: writes six `science_*.tif` rasters, `science_depressions.geojson`,
   `science_stats.json`.

## Capability, tests and limitations

- Pure package (`caps: []`); host `landnav-kit` owns all file/dir/stdio/env access and
  refuses implicit writes into `<root>/data`.
- 5 pure unit tests; `landnav-kit` adds `prep` parser/flag tests. There is no committed
  external parity gate for prep orchestration yet.
- Offline-only by design: cached DEM tiles/HGT/Overpass parts/XML required; no network
  fetching and no Census raw-grid generation. `--force` is accepted for explicit overwrite
  semantics (and rejected with `--skip-existing`), matching the default overwrite behavior.
- Hydro/terrain/viewshed/science stages reuse the pure packages' limits (projected/north-up
  rasters, UTM target, no nodata inside frame, etc. — see
  [`TERRAIN.md`](TERRAIN.md)).

```sh
blood test .               # workspace: 223 tests (this package: 5)
blood lint landnav-prep    # 0 findings
```
