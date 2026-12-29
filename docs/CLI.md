# `landnav-kit` CLI reference

`landnav-kit` is the native host binary built from `packages/landnav-kit` (`landnav_kit.main`),
the only package with `[.Fs, .Stdio, .Env, .Process]` capabilities. It has no other runtime
dependencies; all algorithms live in the pure workspace packages.

```sh
blood build landnav_kit.main -o /tmp/opencode/bin/landnav-kit
landnav-kit --help
landnav-kit version
```

Errors print `error: ...` to stderr and exit 1; success exits 0. `-h`/`--help` on any
subcommand prints the hint to run `landnav-kit --help` (it does not print subcommand-specific
usage). See [`packages/landnav-kit/README.md`](../packages/landnav-kit/README.md) for layouts,
examples and parity notes.

## `dem`

```text
landnav-kit dem <mode> [options] <input.tif> <output.tif>
```

Modes (case-insensitive): `hillshade` (`shade` alias), `slope`, `aspect`, `TRI`, `TPI`,
`roughness`.

Options:

- `-b, --band 1` — only band 1 is accepted
- `--kernel-version 3.12|3.13` — accepted; arithmetic remains the 3.12 kernel
- `--threads N` — accepted for CLI compatibility (computation is single-threaded)
- `--compute-edges` — compute border/nodata-adjacent cells
- `--alg Horn|ZevenbergenThorne|Riley|Wilson` — gradient/TRI algorithm (validated per mode)
- `-z, --z-factor Z`; `-s, --scale S`; `--xscale X --yscale Y` (scale exclusive with x/y)
- `--az DEG`; `--alt DEG`; `--combined`
- `-p, --percent`; `--trigonometric`; `--zero-for-flat`; `--radius N` (TPI, ≥1)

Outputs: hillshade Byte nodata 0; slope/aspect/TRI/TPI/roughness Float32 nodata -9999;
aspect `--zero-for-flat` Float32 with no nodata (flat/uncomputed cells 0). Geographic rasters
(EPSG 4000–4999, excluding 4978) derive scale from WGS 84 at centre latitude; projected use 1
unless overridden. North-up single-band classic GeoTIFF input only.

## `viewshed`

```text
landnav-kit viewshed [options] <input.tif> <output.tif>
```

Options: `--ox X`, `--oy Y`, `--oz H` (default 2), `--tz H` (default 0), `--md D` (default 0),
`--cc C` (curvature coefficient), `--om NORMAL|DEM|GROUND|ACCUM` (default NORMAL), `--os N`
(ACCUM spacing, default 10), `--ov N` (out-of-range byte 0..255, default 0), `-b/--band 1`,
`--threads N` (accepted, single-threaded).

Observer world coordinates are translated to top-left-relative local coordinates; observer
pixel snapping matches GDAL/terrio. `--md > 0` crops output to terrio's observer-radius box
and shifts the geotransform. NORMAL Byte 0/255/`--ov` no nodata; DEM/GROUND Float64; ACCUM
Byte 0..255 requiring `--md 0`. Geographic/unknown CRS and rotated/south-up rasters are
rejected.

## Raster/prep commands

```text
landnav-kit info <input.tif>
landnav-kit dump <input.tif>
landnav-kit clamp-sea <in.tif> <out.tif>
landnav-kit feet <in.tif> <out.tif>
landnav-kit translate-projwin <in.tif> <out.tif> <ulx> <uly> <lrx> <lry>
landnav-kit hgt <in.hgt|.hgt.gz> <out.tif> <ulx> <uly> <lrx> <lry> [--clamp]
landnav-kit warp-utm <in.tif> <out.tif> <epsg> <xmin> <ymin> <xmax> <ymax> <res> \
  [--bilinear|--near] [--et E] [--grid grid.gsb] [--grid-name N] [--grid-accuracy-m A] \
  [--grid-from DATUM --grid-to DATUM]
landnav-kit warp-nad83 <in.tif> <out.tif> [--bilinear|--near] [--et E] \
  [--grid grid.gsb] [--grid-name N] [--grid-accuracy-m A] \
  [--grid-from DATUM --grid-to DATUM]
landnav-kit vertical-convert <in.tif> <out.tif> --from <datum> --to <datum> \
  [--grid grid.gtx] [--src-grid grid.gtx] [--dst-grid grid.gtx] \
  [--grid-name N] [--src-grid-name N] [--dst-grid-name N] \
  [--accuracy-m A] [--src-accuracy-m A] [--dst-accuracy-m A]
landnav-kit plan-dem <config.json> <out.json> [--cop30 FILE] [--cop90 FILE]
```

- `info` prints compact metadata JSON `{cols,rows,data_type,nodata,geo_transform,epsg}`
  (no values); when present it also appends explicit vertical metadata
  (`vertical_epsg`, `vertical_citation`, `vertical_units`) and grid provenance
  (`horizontal_grid`/`_method`/`_accuracy_m`, `vertical_grid`/`_method`/`_accuracy_m`), so
  plain-raster JSON is unchanged; `dump` adds `values` using terrio/GDAL type names and
  9/17 significant digits for Float32/Float64, matching `tools/terrio-parity/dump_tiff.py`
  on the fixture inputs.
- `translate-projwin` uses nearest sampling; `hgt --clamp` applies `clamp_sea` after crop.
- `warp-utm` `epsg` accepts `EPSG:32616` or `32616`; `--grid` requires a NAD83 (EPSG:4269)
  source and a matching NTv2 grid; default error threshold 0.125 px,
  default nearest, `--bilinear` selects bilinear.
- `warp-nad83` emits the GDALSuggestedWarpOutput2 WGS 84 grid; `--et` overrides error
  threshold. With `--grid` it applies an NTv2 horizontal datum shift through the explicit
  CRS policy layer, infers datum names from the grid header unless `--grid-from/--grid-to`
  override them, and records grid name/method/accuracy in the output.
- `vertical-convert` converts heights using a GTX geoid grid with `h = H + N`
  (`ellipsoidal ↔ NAVD88/EGM96/EGM2008`; orthometric→orthometric needs `--src-grid` and
  `--dst-grid`); floating-point rasters only; missing grids/out-of-coverage fail explicitly.
  It writes GeoTIFF vertical CRS keys (`VerticalCSTypeGeoKey` etc.) plus `LANDNAV_*`
  `GDAL_METADATA` provenance; GDAL reads compound CRS metadata.
- `plan-dem` parses `prep.bbox`/`prep.dem` and renders `dem_source.json` offline; optional
  `--cop30`/`--cop90` read cached tile-list text; legacy explicit DEM sources are refused.

## `contours`

```text
landnav-kit contours <input.tif> (--interval M | --levels A,B) --out <out.gpkg> \
  [--index-levels A,B --index-out <index.gpkg>] [--field ELEV] [--layer contour] \
  [--nodata V] [--ignore-nodata]
```

Aliases: `-i` for `--interval`, `-fl` for `--levels`, `-o` for `--out`, `-a` for `--field`,
`--nln` for `--layer`. `--interval` must be positive; `--levels` is a comma-separated number
list; `--index-levels` and `--index-out` must be paired; `--nodata` and `--ignore-nodata`
cannot combine. Writes contour line GeoPackage(s) via the pure SQLite writer.

## `osm`

```text
landnav-kit osm vectorize --root <landnav-maps> <slug> [--out <dir>]
landnav-kit osm vectorize --area <data-dir> --config <area.json> [--out <dir>]
landnav-kit osm import-cache --root <landnav-maps> <slug> [--out <dir>]
landnav-kit osm import-cache --area <data-dir> --config <area.json> [--out <dir>]
```

`vectorize` reads `os_*.json` caches and writes GeoJSON layers (five line layers always, plus
present area layers in order `veg`, `water`, `buildings`, `places`, `peaks`, `sites`).
`import-cache` merges `osm_api_*.xml` tile caches into `os_*.json` caches; `--root <slug>`
resolves `areas/<slug>.json` and `data/<data_area>` (default out = area dir). Existing valid
caches are preserved.

## `hydro`

```text
landnav-kit hydro --in <projected-dem.tif> --out-dir <dir> \
  [--crs EPSG:32616] [--center-e E] [--center-n N] \
  [--stream-threshold-km2 0.2] [--min-basin-km2 1.0] [--resolution-m M] \
  [--intermediates]
```

Aliases `-i`/`--in`, `-o`/`--out-dir`. Requires `--in` and `--out-dir`. `--crs` required if
the raster has no EPSG code; must be `EPSG:<code>` form. Thresholds/resolution must be
positive. Input must already be a projected north-up DEM; `--resolution-m` must match its
pixel size. Writes the six outputs listed in [`TERRAIN.md`](TERRAIN.md#hydrology-landnav-hydro);
`--intermediates` adds `hydro_filled.tif`, `hydro_fdir.tif`, `hydro_stream_order.tif` and
`hydro_basin_label.tif`. `prep.hydro.buffer_km` (config-driven `prep` only) warps a margin
around the map frame, computes there, then crops outputs to the frame.

## `prepare-terrain`, `prepare-viewshed`, `prepare-science`

```text
landnav-kit prepare-terrain  --root <landnav-maps> <slug> [--out-dir DIR]
landnav-kit prepare-terrain  --config <area.json> --in <dem.tif> [--out-dir DIR]
landnav-kit prepare-viewshed --root <landnav-maps> <slug> [--out-dir DIR]
landnav-kit prepare-viewshed --config <area.json> --in <dem.tif> [--out-dir DIR]
landnav-kit prepare-science  --root <landnav-maps> <slug> [--out-dir DIR]
landnav-kit prepare-science  --config <area.json> --in <dem.tif> [--out-dir DIR]
```

Accepted option aliases: `--dem` for `--in`, `--data-dir`/`--area` for the data directory
override, `--out` for `--out-dir`. With `--config`, either `--in` or `--data-dir` supplies the
DEM; `--root` and `--config` forms are mutually exclusive. The config form loads `extends`
parent configs and merges defaults; `--root` uses the area config from `areas/<slug>.json`
(including validated defaults) and optional `data/<area>/peaks.geojson`. Output filenames and
config options are in [`TERRAIN.md`](TERRAIN.md#prep-outputs-landnav-analysis) and the
[analysis README](../packages/landnav-analysis/README.md).

## `geo` and declination helpers

```text
landnav-kit geo utm <lat> <lon>
landnav-kit geo mgrs <lat> <lon> [precision]
landnav-kit geo dms <lon> <lat>
landnav-kit geo measure <lat1> <lon1> <lat2> <lon2>
landnav-kit geo convergence <zone> <N|S> <easting> <northing>
landnav-kit geo gm <decl_deg> <conv_deg>
landnav-kit geo parse-latlon "<lat DMS>  <lon DMS>"
landnav-kit geo wmm <lat> <lon> <year>
landnav-kit geo wmm-date <lat> <lon> <year> <month> <day>
landnav-kit geo datum <grid.gsb> <lat> <lon> [--inverse]
landnav-kit geo vertical <grid.gtx> <lat> <lon> <height_m> [--inverse]
landnav-kit geo audit [slugs...] [--root DIR] [--json]
landnav-kit declination-svg <decl> <conv> <gm> <year> <out.svg>
landnav-kit declination [--root DIR] [--area SLUG ...] [--out DIR]
```

The helper `geo` subcommands print JSON to stdout:

- `utm`: `{zone, north, easting, northing, mgrs}` (MGRS precision 5)
- `mgrs`: `{mgrs, precision}` (default precision 5; 0..11)
- `dms`: `{lat, lon, pair}` (`geo dms` takes **lon then lat**)
- `measure`: `{distance_m, bearing_deg}`
- `convergence`: `{deg, dms, mils}` (`zone` 1..60; hemisphere `N`/`S`, also accepts
  `true`/`false`/`1`/`0`)
- `gm`: `{gm_deg, direction, text, mils}`
- `parse-latlon`: `{lat, lon}` (N/S + E/W labels; last wins)
- `wmm`: `{min_deg, max_deg}` — WMM declination span across the calendar year (years 2020–2029)
- `wmm-date`: `{declination_deg}` — WMM declination for the given date (years 2020–2029)
- `datum`: `{kind, direction, in_lat, in_lon, lat, lon, north_shift_arcsec,
  east_shift_arcsec, gs_type, little_endian, subgrids}` — NTv2 `.gsb` forward (or inverse)
  transform; see [`CRS_DATUM.md`](CRS_DATUM.md)
- `vertical`: `{kind, direction, lat, lon, input_height_m, height_m, geoid_undulation_m}` —
  GTX geoid transform (`H = h - N` forward, `h = H + N` with `--inverse`); see
  [`CRS_DATUM.md`](CRS_DATUM.md)

`geo audit` reports the six geodetic checks per sheet (declination/WMM, convergence, G-M
angle, collar text, MGRS square, corner DMS) in the same human-readable format and exit
semantics as `landnav geo`; `--json` emits `{passed,total,ok,sheets:[{slug,ok,checks}]}`.
Unknown slugs fail with `error: unknown area slug: <slug>`.

`declination-svg` writes the exact FM 3-25.26 prong diagram SVG for the supplied values/year
(`year` is a non-empty string label). Batch `declination` generates all configured sheets'
unique `declination_*` SVGs and rasterizes PNGs via ImageMagick `magick -background none`;
configs without `decl`/`conv`/`gm`/`year` are skipped, shared asset names are deduplicated by
first occurrence, `--out` defaults to `<root>/scripts`, and `--area`/`--slug` restricts the
selected configs.

## `materialize`, `fetch-arcgis` and `census-grid`

```text
landnav-kit materialize <area> <reference.rgis> <target-dir> [--root DIR] [--data-dir DIR]
landnav-kit fetch-arcgis <url> <W> <S> <E> <N> <out> [--root DIR]
landnav-kit census-grid [--root DIR] [--data-dir DIR] [--cache-dir DIR] <area>
```

- `materialize`: exports each configured non-relief layer embedded in the reference project
  to `<target-dir>/<config filename>` (compact GeoJSON, or a GeoPackage with a pure SQLite
  writer for `.gpkg` layers), copies the relief DEM from the resolved data directory, and
  prints `<file>: <n> features` lines plus `materialized into <target>`. Rejects Git LFS
  pointer reference files and missing packaged DEMs with explicit errors. Pass a scratch
  `--root`/`--data-dir` and target to keep `landnav-maps` untouched.
- `fetch-arcgis`: pages a FeatureServer/MapServer layer (query params `where=1=1`,
  `outFields=*`, bbox envelope WGS 84, `f=geojson`) through `curl`, 1000 features per page,
  max 100 pages. Stops when `exceededTransferLimit` (top-level or `properties`) is false or a
  page is empty; refuses a repeated first-feature offset; fails on ArcGIS `error` objects,
  non-JSON, missing `features`, HTTP ≥400, or truncation; writes compact GeoJSON atomically
  and prints `<out>: <n> features`.
- `census-grid`: selects the 2026 Census Statistical Grid region (AS, GUCNMI, CONUS,
  HIMOI, PRUSVI, AK) from the area frame bbox, uses the cached regional GeoPackage + ACLF
  file (`--cache-dir`, else `LANDNAV_CENSUS_CACHE`, else `<root>/data/_cache/census_grid`;
  downloads/extracts via `curl` only if absent), filters/joins cells and reprojects the
  regional Albers WKT1 source CRS (SRS 100000, GRS80) into the area's WGS 84 UTM CRS
  (`EPSG:326xx`/`327xx`), writing `<data-dir>/census_housing.geojson`; prints
  `census grid <region>: <cells> cells (...) -> census_housing.geojson`. Non-Albers source
  WKT and target CRS outside WGS 84 UTM are refused.

## `build`

```text
landnav-kit build <slug> [--root DIR] [--data-dir DIR] [--project PATH] \
  [--cmds-out PATH] [--dry-run]
```

`--root` defaults to `LANDNAV_REPO_ROOT`, else searches upward from cwd for `areas/`,
`scripts/`, `tests/fixtures/`. `--data-dir`/`--project` override resolved paths. `--project`
defaults to `<root>/projects/<cfg project>`.

- `--dry-run`: emits the normalized fixture-style command stream (`<DATA>`, `<SCRIPTS>`,
  `<PROJECT>` placeholders) via `landnav-build.build_stream`; `--cmds-out` writes it to a
  file, otherwise it prints to stdout.
- Without `--dry-run`: emits the raw command stream (`build_commands`); if `--cmds-out` is
  given, writes that raw stream there. Creates the project parent directory, invokes
  `rustgis-cli run --cmd ... --save <project>`, prints `exit <code> commands <n>`, streams
  its stdout/stderr, fails on non-zero exit, then reads the saved project, portabilizes it
  in place via `landnav-verify` using the resolved data directory/output parent, and prints
  `saved <project>`. Requires `rustgis-cli` on PATH and may write into `landnav-maps` if
  `--project` points there; use `--project` outside the maps checkout to keep it untouched.
- Parity fixtures (`tools/parity/build_commands.py`) exercise `--dry-run` only; non-dry-run save
  has no committed parity gate. See [`BUILD_COMMANDS.md`](BUILD_COMMANDS.md).

## `prep`

```text
landnav-kit prep <slug> --root <landnav-maps> [--data-dir IN] [--out-dir OUT] \
  [--only STAGES] [--science|--with-science] [--skip-existing] [--force] \
  [--skip-osm] [--in-place]
landnav-kit prep --config <area.json> [--root DIR] [--data-dir IN] [--out-dir OUT] ...
```

Staged prep orchestration over local cached inputs first, with live DEM/OSM fetch fallback
when caches are absent (`--skip-osm` forces cached OSM only). Stages:
`dem`, `contours`, `osm`, `hydro`, `terrain`, `viewshed`, `science`, `census` (`--only all`
or a comma-separated subset). Without `--only`, analysis stages run only when enabled in
`prep.*` config; an explicit `--only` subset runs selected analysis stages with defaults;
`--science`/`--with-science` forces science when the science stage is in the mask. `--root`
and `--config` are mutually exclusive; `--config` cannot take a separate slug. Output
directory: `--out-dir` or `--in-place` (input dir); if neither is given, `--data-dir` is used
as output; otherwise the command fails rather than implicitly writing `<root>/data`.
`--skip-existing` and `--force` are mutually exclusive; `--in-place` and `--out-dir` are
mutually exclusive. `--skip-osm` requires cached `os_*.json` inputs (else fails). OSM core API
XML tiles retry and split on "too many nodes"; Overpass modes fetch split-query parts with
endpoint fallback/retry and deduplicate; `overpass+core_api` falls back to the OSM core API.
Deterministic test overrides: `LANDNAV_OSM_API_BASE`, `LANDNAV_OVERPASS_ENDPOINTS`, and
`LANDNAV_FETCH_SLEEP_MS=0` (no sleeps).

Outputs per stage: DEM (`dem_wgs84.tif`, non-legacy `dem_source.json`, optional `dem_ft.tif`
for `units == "feet"`); contours (intermediate + index GeoPackages using layer filenames
`Intermediate Contours`/`Index Contours`); OSM (cached XML/Overpass replay + GeoJSON layers);
census (copies cached `census_housing.geojson` only when `prep.census_grid` is enabled);
hydro (`hydro_flow_accum.tif`, `hydro_twi.tif`, `hydro_hand.tif`, configured streams/basins
GeoJSON, `hydro_stats.json`; optional `prep.hydro.intermediates` adds
`hydro_filled.tif`, `hydro_fdir.tif`, `hydro_stream_order.tif`, `hydro_basin_label.tif`);
terrain/viewshed/science outputs as in the `prepare-*` sections. See [`PREP.md`](PREP.md) for
details and limits.

## `verify` / `summarize` / `portabilize` / `verify-pipeline` / `fixture`

```text
landnav-kit verify [slugs...] [--root DIR] [--json] [--data-dir DIR]
landnav-kit verify <project.rgis> [--config area.json] [--layout NAME] [--crs CRS] \
  [--area SLUG] [--scale S] [--project PATH] [--root DIR] [--data-dir DIR] [--json]
landnav-kit summarize <project.rgis> [--layout NAME] [--pretty]
landnav-kit portabilize <in.rgis> <out.rgis> --area <slug>|--config <area.json> \
  [--root DIR] [--data-dir DIR]
landnav-kit verify-pipeline --commands [--root DIR]
landnav-kit verify-pipeline --area <slug> --project <file.rgis> [--reference <ref.rgis>] [--root DIR]
landnav-kit fixture <area> [--out FILE] [--root DIR]
```

`--area` and `--slug` are accepted as aliases for area selection. Single-project `verify`
requires `--config <area.json>` or `--area <slug>` when given a project path. Details, exit
codes and JSON shapes are in [`VERIFY.md`](VERIFY.md) and the
[verify README](../packages/landnav-verify/README.md).

## `export`

```text
landnav-kit export science-pack <slug> [--root DIR] [--data-dir DIR] [--out DIR]
landnav-kit export geolibre <slug> --web-dir DIR [--out PATH] [--base-url URL] [--root DIR]
landnav-kit export field-pack <slug> [--root DIR] [--out DIR] [--web-dir DIR] \
  [--science-dir DIR] [--qgis-dir DIR] [--print-dir DIR] [--project PATH] \
  [--no-auto] [--include-qgis|--no-qgis] \
  [--include-science|--no-science] [--include-print|--no-print]
```

All three commands require prepared inputs; the host does not run Python/QGIS/PDF generators
or fetch network data. See [`EXPORT.md`](EXPORT.md) and
[`packages/landnav-export/README.md`](../packages/landnav-export/README.md).

- `science-pack`: requires the eight science outputs in the resolved data dir
  (`science_hillshade.tif`, `science_curvature.tif`, `science_tpi.tif`, `science_spi.tif`,
  `science_cti.tif`, `science_fill_depth.tif`, `science_depressions.geojson`,
  `science_stats.json`). Copies them plus preview PNG candidates to
  `<out-root>/<slug>/`, writes `README.md`, and produces `<out-root>/<slug>_science_pack.zip`.
  Default out root `<root>/dist/science`; `--out` sets the out root.
- `geolibre`: reads prepared bundle `<web-dir>/<slug>/manifest.json` (default web dir
  `<root>/dist/web`), builds and validates a format 0.2.0 project from inline GeoJSON
  fallback layers, PMTiles paths and relief COG, and writes pretty JSON to `--out`
  (default `<root>/dist/field_packs/<slug>/<slug>.geolibre`; a directory or trailing `/`
  appends `<slug>.geolibre`). `--base-url` must normalize to an http(s) URL without
  userinfo/secret query params; unsafe bundle paths are rejected.
- `field-pack`: stages `<out-root>/<slug>/` (default out root `<root>/dist/field_packs`),
  requires a prepared web bundle (`manifest.json` + `index.html`; default web dir
  `<root>/dist/web`), includes science by default (`--no-science` disables), print by
  default (`--no-print` disables; default print dir `<root>/dist/store`), QGIS opt-in
  (`--include-qgis`; default `<root>/dist/qgis`), and accepts `--project` for a RustGIS
  project to rewrite/copy. Writes `README_FIELD.md`, `manifest.json` (schema version 1, file
  SHA-256/size/kind, provenance summary, artifacts/versions/warnings), `checksums.sha256`,
  `${slug}.geolibre`, and `<out-root>/<slug>_field_pack.zip`. `--no-auto` only changes the
  missing-web-bundle message; prepared bundles are always required. Source-tree symlinks are
  refused.

## `provenance`, `catalog` and `qa`

```text
landnav-kit provenance show <slug> [--root DIR]
landnav-kit provenance check-all [--root DIR]
landnav-kit provenance summary [--root DIR]
landnav-kit catalog [--json | --check] [--root DIR]
landnav-kit qa <slug> [--out DIR] [--data-dir DIR] [--json] [--strict] [--root DIR] [--no-gdal]
```

- `provenance`: reads `<root>/config/sources_registry.json` and resolves sheet provenance;
  `show` prints pretty JSON for one slug, `check-all` prints the pretty report and exits 1 if
  `ok` is false, `summary` prints the pretty summary. Missing/unreadable registry is an error.
- `catalog`: default prints the schema-1 catalog summary table; `--json` prints catalog JSON;
  `--check` prints `catalog check passed: <total> sheets (...)` or fails with
  `catalog check failed: ...`. `--json` and `--check` are mutually exclusive.
- `qa`: writes `<out>/osm_qa.json` (default `<root>/dist/qa`) after inspecting configured
  GeoJSON/GeoPackage/raster artifacts; `--json` prints report JSON, otherwise prints summary +
  report path; `--strict` exits 1 on any FAIL; `--no-gdal` reproduces the GDAL-unavailable
  path; `--data-dir` overrides the data area directory.

See [`QA.md`](QA.md) and [`packages/landnav-qa/README.md`](../packages/landnav-qa/README.md).

## Known CLI limits

- Classic single-band GeoTIFF input only (uncompressed, Deflate or LZW; predictor 1/2/3);
  non-north-up terrain rasters and non-projected/rotated viewshed rasters are rejected.
- `--kernel-version 3.13` is accepted but arithmetic stays the 3.12 kernel; `--threads` is
  accepted but unused. `--compute-edges` applies to all six terrain modes, including TPI and roughness.
- Geographic scale derivation assumes WGS 84 degree units for any geographic EPSG because
  the raster model stores only the EPSG code, not full CRS WKT.
- `geo` projections/WMM use WGS 84 only; WMM valid years are 2020–2029 and height 0 m.
  `geo datum`/`geo vertical`/`warp-* --grid`/`vertical-convert` use only explicitly supplied
  NTv2/GTX grid files (no grid download, EPSG catalog, GeoTIFF grids, NADCON5 or velocity
  models); supported named datums are WGS84, NAD83(+HARN/2011/CSRS), ETRS89 and vertical
  ellipsoidal/NAVD88/EGM96/EGM2008.
- `materialize`/GPKG output covers embedded vectors/contour line layers including the
  R-tree extension/shadow tables/triggers (read-only Census GPKG uses the pure SQLite
  reader; no generic GPKG writing beyond the contour/materialized writer; fixed
  deterministic `last_change` timestamp and non-STR R-tree node clustering differ from
  official container bytes); non-dry-run `build` saves/portabilizes a `.rgis` only when
  `rustgis-cli` is installed on PATH. Census `census-grid` supports all six 2026 regional
  Albers WKT1 source grids (AS, GUCNMI, HIMOI, PRUSVI, AK, CONUS) with WGS 84 UTM targets
  only (non-Albers/non-UTM CRS refused). Output GeoTIFF blocking matches official
  `dem.rs`/terrio budgets; per-strip compressed stream bytes may differ.
- Live network access is limited to `prep` DEM/OSM fetch, `fetch-arcgis` and `census-grid`
  downloads via `curl`; all can be driven with local mock/cached inputs.
- Export commands require prepared bundles/artifacts and do not invoke `export_web.py`,
  `export_qgis.py`, `science_pack.py`, QGIS or PDF engines; ZIP DEFLATE member streams are
  valid but not byte-identical to zlib (container bytes differ).
- QA GeoPackage metadata covers the feature-table subset used by the pipeline and TIFF
  metadata assumes north-up single-band WGS 84 rasters; `--no-gdal` intentionally reproduces
  the GDAL-unavailable path. Parity scripts (including export/QA/prep/new data commands) are
  committed `tools/parity/` gates wired into `verify_all.sh`.
- `prep` prefers cached DEM tiles/HGT/OSM XML/Overpass parts/prepared DEMs and fetches live
  only when caches are absent; its `census` stage copies cached `census_housing.geojson`
  (raw Census grid generation is the separate `census-grid` command). `--force` is accepted
  for explicit overwrite semantics (same as default) and is rejected together with
  `--skip-existing`.
