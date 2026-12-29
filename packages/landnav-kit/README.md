# landnav-kit

Part of the [LandNav Field Kit documentation](../../docs/README.md); complete command/option
reference in [`docs/CLI.md`](../../docs/CLI.md).

Native command-line host for the pure-Blood LandNav field kernel (`landnav-geo`,
`landnav-raster`, `landnav-terrain`, `landnav-viewshed`, `landnav-build`, `landnav-vector`,
`landnav-osm`, `landnav-hydro`, `landnav-analysis`, `landnav-prep`, `landnav-export`,
`landnav-qa`, `landnav-verify`, `landnav-ingest`). This package is the only layer with
filesystem/stdio/env/process capabilities; the core packages stay `caps: []` and FFI-free.

## Layout

- `args.blood` — pure argument parsing into typed `Command`/`DemSpec`/`ViewshedSpec`/`GeoCommand`
- `transform.blood` — CRS scale derivation, raster ↔ terrain grid conversion, terrio-compatible
  terrain/viewshed output conversion, observer pixel snapping and `--md` crop math
- `report.blood` — `dump`/`info` JSON and `geo` helper JSON renderers
- `prep.blood` — offline DEM source planning (`plan-dem`) and `dem_source.json` rendering
- `osm_cli.blood` — `osm` host commands over the pure `landnav-osm` package
- `verify_cli.blood` — `verify`, `summarize`, `portabilize`, `verify-pipeline` and `fixture`
  host commands over the pure `landnav-verify` package
- `prepare_cli.blood` — `prepare-terrain`/`prepare-viewshed`/`prepare-science` host commands over
  the pure `landnav-analysis` package
- `export_cli.blood`, `field_cli.blood` — host orchestration for `export science-pack`,
  `export geolibre` and `export field-pack` over the pure `landnav-export` package
- `qa_cli.blood` — host wiring for `provenance show|check-all|summary`, `catalog` and `qa`
  over the pure `landnav-qa` package
- `data_cli.blood` — host wiring for `materialize`, `fetch-arcgis` (curl transport) and
  `census-grid` (cache/download/zip extraction/ACLF + GPKG selection) over `landnav-ingest`
- `geo_audit.blood` — pure six-check geodetic audit/report logic and batch `declination`
  config selection/dedupe/year formatting; host runners shell out to `magick` for PNGs
- `declination_cli.blood` — batch `declination` command selection/output orchestration
- `http_host.blood` — host-owned HTTP transport via `curl` (`GET`/`HEAD`/`POST`, atomic
  file writes, retry/sleep hooks; env `LANDNAV_OVERPASS_ENDPOINTS`, `LANDNAV_OSM_API_BASE`,
  `LANDNAV_FETCH_SLEEP_MS`)
- `prep_run.blood` — staged host orchestration for `prep <slug>` / `prep --config` over the
  pure `landnav-prep`, `landnav-raster`, `landnav-vector`, `landnav-osm`, `landnav-hydro`
  and `landnav-analysis` packages, cache-first with live DEM/OSM acquisition fallback
- `main.blood` — CLI dispatch, filesystem I/O (`build` config/asset loading, raster/vector
  writers), error reporting
- `kit_tests.blood`, `prep_tests.blood`, `osm_cli_tests.blood`, `prepare_cli_tests.blood`,
  `data_cli_tests.blood`, `geo_audit_tests.blood` — pure unit tests (32 total)
- `geo datum` / `geo vertical` and grid-backed `warp-nad83`/`warp-utm`/`vertical-convert`/
  prep host wiring lives in `main.blood` + `args.blood` + `datum_host.blood` + `prep_run.blood`; JSON
  rendering in `report.blood`; pure NTv2/GTX parsing/transforms in `landnav-geo`
  (`docs/CRS_DATUM.md`)

## Build

```sh
export PATH=/tmp/opencode/blood-toolchain:/tmp/opencode/clang-root/bin:$PATH
export LD_LIBRARY_PATH=/tmp/opencode/clang-root/usr/lib64
export BLOOD_CC=/tmp/opencode/clang-root/bin/clang
export HOME=/tmp/opencode/blood-home

# from packages/landnav-kit (or from the workspace root)
blood build landnav_kit.main -o /tmp/opencode/bin/landnav-kit
```

## Commands

```text
landnav-kit dem <mode> [options] <input.tif> <output.tif>
landnav-kit viewshed [options] <input.tif> <output.tif>
landnav-kit contours <input.tif> (--interval M | --levels A,B) --out <out.gpkg> \
  [--index-levels A,B --index-out <index.gpkg>] [--field ELEV] [--layer contour] \
  [--nodata V] [--ignore-nodata]
landnav-kit osm vectorize --root <landnav-maps> <slug> [--out <dir>]
landnav-kit osm vectorize --area <data-dir> --config <area.json> [--out <dir>]
landnav-kit osm import-cache --root <landnav-maps> <slug> [--out <dir>]
landnav-kit osm import-cache --area <data-dir> --config <area.json> [--out <dir>]
landnav-kit hydro --in <projected-dem.tif> --out-dir <dir> \
  [--crs EPSG:32616] [--center-e E] [--center-n N] \
  [--stream-threshold-km2 0.2] [--min-basin-km2 1.0] [--resolution-m 10] \
  [--intermediates]
landnav-kit prepare-terrain  --root <landnav-maps> <slug> [--out-dir <dir>]
landnav-kit prepare-terrain  --config <area.json> --in <dem.tif> --out-dir <dir>
landnav-kit prepare-viewshed --root <landnav-maps> <slug> [--out-dir <dir>]
landnav-kit prepare-viewshed --config <area.json> --in <dem.tif> --out-dir <dir>
landnav-kit prepare-science  --root <landnav-maps> <slug> [--out-dir <dir>]
landnav-kit prepare-science  --config <area.json> --in <dem.tif> --out-dir <dir>
landnav-kit prep <slug> --root <landnav-maps> [--data-dir IN] --out-dir OUT \
  [--only STAGES] [--science] [--skip-existing] [--force] [--skip-osm] [--in-place]
landnav-kit prep --config <area.json> [--root DIR] [--data-dir IN] [--out-dir OUT] ...
landnav-kit clamp-sea <in.tif> <out.tif>
landnav-kit feet <in.tif> <out.tif>
landnav-kit translate-projwin <in.tif> <out.tif> ULX ULY LRX LRY
landnav-kit hgt <in.hgt> <out.tif> ULX ULY LRX LRY [--clamp]
landnav-kit warp-nad83 <in.tif> <out.tif> [--bilinear|--near] [--et E] \
  [--grid grid.gsb] [--grid-name N] [--grid-accuracy-m A] [--grid-from D --grid-to D]
landnav-kit warp-utm <in.tif> <out.tif> EPSG XMIN YMIN XMAX YMAX RES \
  [--bilinear|--near] [--et E] [--grid grid.gsb] [--grid-name N] [--grid-accuracy-m A]
landnav-kit vertical-convert <in.tif> <out.tif> --from DATUM --to DATUM \
  [--grid grid.gtx] [--src-grid grid.gtx] [--dst-grid grid.gtx] [--grid-name N] [--accuracy-m A]
landnav-kit plan-dem <config.json> <out.json> [--cop30 FILE] [--cop90 FILE]
landnav-kit info <input.tif>
landnav-kit dump <input.tif>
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
landnav-kit declination [--root DIR] [--area SLUG ...] [--out DIR]
landnav-kit declination-svg <decl> <conv> <gm> <year> <out.svg>
landnav-kit materialize <area> <reference.rgis> <target-dir> [--root DIR] [--data-dir DIR]
landnav-kit fetch-arcgis <url> <W> <S> <E> <N> <out> [--root DIR]
landnav-kit census-grid [--root DIR] [--data-dir DIR] [--cache-dir DIR] <area>
landnav-kit build <slug> [--root DIR] [--data-dir DIR] [--project PATH] \
  [--cmds-out PATH] [--dry-run]
landnav-kit verify [slugs...] [--root DIR] [--json] [--data-dir DIR]
landnav-kit verify <project.rgis> [--config area.json] [--layout NAME] [--crs CRS] \
  [--scale S] [--area SLUG] [--project PATH] [--root DIR] [--data-dir DIR] [--json]
landnav-kit summarize <project.rgis> [--layout NAME] [--pretty]
landnav-kit portabilize <in.rgis> <out.rgis> --area <slug>|--config <area.json> \
  [--root DIR] [--data-dir DIR]
landnav-kit verify-pipeline --commands [--root DIR]
landnav-kit verify-pipeline --area <slug> --project <file> [--reference <file>] [--root DIR]
landnav-kit fixture <area> [--out FILE] [--root DIR]
landnav-kit export science-pack <slug> [--root DIR] [--data-dir DIR] [--out DIR]
landnav-kit export geolibre <slug> --web-dir DIR [--out PATH] [--base-url URL] [--root DIR]
landnav-kit export field-pack <slug> [--root DIR] [--out DIR] [--web-dir DIR] \
  [--science-dir DIR] [--qgis-dir DIR] [--print-dir DIR] [--project PATH] \
  [--no-auto] [--include-qgis|--no-qgis] [--include-science|--no-science] \
  [--include-print|--no-print]
landnav-kit provenance show <slug> [--root DIR]
landnav-kit provenance check-all [--root DIR]
landnav-kit provenance summary [--root DIR]
landnav-kit catalog [--json | --check] [--root DIR]
landnav-kit qa <slug> [--out DIR] [--data-dir DIR] [--json] [--strict] [--root DIR] [--no-gdal]
landnav-kit version | --help
```

Errors print `error: ...` to stderr and exit 1. Successful commands exit 0.

### `dem`

Modes (case-insensitive): `hillshade` (`shade`), `slope`, `aspect`, `TRI`, `TPI`, `roughness`.

Options:

- `-b, --band 1` (only band 1), `--kernel-version 3.12|3.13` (3.13 accepted, arithmetic
  remains 3.12), `--threads N` (accepted, computation is single-threaded)
- `--compute-edges`, `--alg Horn|ZevenbergenThorne|Riley|Wilson`
- `-z, --z-factor Z`, `-s, --scale S`, `--xscale X --yscale Y`
- `--az DEG`, `--alt DEG`, `--combined`
- `-p, --percent`, `--trigonometric`, `--zero-for-flat`, `--radius N` (TPI)

Output metadata matches terrio/GDAL:

- `hillshade` → Byte, nodata `0`
- `slope`, `aspect`, `TRI`, `TPI`, `roughness` → Float32, nodata `-9999`
- `aspect --zero-for-flat` → Float32, no nodata (flat/uncomputed cells `0`)

For geographic rasters (EPSG 4000–4999, excluding geocentric 4978) the horizontal scale is derived
from the WGS 84 ellipsoid and the raster's centre latitude like GDAL ≥ 3.11 / terrio: east scale
`a · deg · cos(centre_lat)` and north scale `a · deg`. Projected rasters use metre scale 1 unless
`--scale` or `--xscale`/`--yscale` is given.

```sh
landnav-kit dem hillshade --az 270 --alt 30 in.tif hillshade.tif
landnav-kit dem slope -p in.tif slope_percent.tif
landnav-kit dem aspect --zero-for-flat in.tif aspect.tif
landnav-kit dem TRI --alg Wilson in.tif tri.tif
```

### `viewshed`

Options: `--ox`, `--oy`, `--oz` (default 2), `--tz` (default 0), `--md` (default 0), `--cc`,
`--om NORMAL|DEM|GROUND|ACCUM` (default NORMAL), `--os` (ACCUM spacing, default 10),
`--ov` (out-of-range byte 0..255, default 0), `-b/--band 1`, `--threads N`.

World `--ox/--oy` are translated to the viewshed package's top-left-relative local coordinates.
With `--md > 0` the output is cropped to terrio's observer-radius box clipped to the DEM and the
geotransform origin is updated (e.g. `--md 120` on the UTM obstacle fixture gives `17x25` with
north origin `4000280`). NORMAL output is Byte `0`/`255`/`--ov` with no nodata; DEM/GROUND are
Float64 with no nodata; ACCUM is Byte `0..255` and requires `--md 0`.

```sh
landnav-kit viewshed --ox 500045 --oy 4000155 --oz 2 --tz 0 --md 120 --om NORMAL --ov 0 \
  utm_obstacle.tif viewshed.tif
```

### `info` / `dump`

`info` prints compact JSON metadata (`cols`, `rows`, `data_type`, `nodata`, `geo_transform`,
`epsg`) without values; explicit `vertical_epsg`/`vertical_citation`/`vertical_units` and
`horizontal_*`/`vertical_*` grid provenance keys are appended only when present. `dump`
prints the full parity JSON object with `values` using terrio/GDAL data-type names
(`Byte`, `Int16`, `UInt16`, `Int32`, `UInt32`, `Float32`, `Float64`) and 9 significant digits for
Float32 / 17 for Float64. On all seven fixture inputs `dump` matches
`tools/terrio-parity/dump_tiff.py` byte-for-byte after canonical JSON compacting.

### `geo`

All `geo` helpers print JSON:

```sh
landnav-kit geo utm 37.860342945 -83.597444784
# {"zone":17,"north":true,"easting":271500.0000124085,"northing":4193499.999998765,"mgrs":"17SKB7150093499"}
landnav-kit geo mgrs 37.860342945 -83.597444784 5
landnav-kit geo dms -83.597444784 37.860342945
landnav-kit geo measure 37.860342945 -83.597444784 38.0 -83.6
landnav-kit geo convergence 17 N 271500 4193500
# {"deg":-1.5957369567658057,"dms":"1°36′W","mils":28}
landnav-kit geo gm -6.6 -1.6
# {"gm_deg":-5.0,"direction":"W","text":"G-M ANGLE 5.0° W  •  MAGNETIC NORTH 6.6° W OF TRUE","mils":90}
landnav-kit geo parse-latlon "37°54′47.1″ N  83°39′22.2″ W"
landnav-kit geo wmm 37.860342945 -83.597444784 2026
# {"min_deg":-6.586750216095144,"max_deg":-6.5534241695457975}
landnav-kit geo wmm-date 0 0 2026 1 1
landnav-kit geo audit --root /mnt/development/landnav-maps   # 33/33 official report
landnav-kit declination --root /mnt/development/landnav-maps --out /tmp/decl
landnav-kit declination-svg -6.6 -1.6 -5.0 2026 out.svg
```

`geo audit` reproduces the official six-check report and exit semantics (all configs, or
`<slugs...>`; `--json` for structured output). Batch `declination` skips configs missing
`decl`/`conv`/`gm`/`year`, dedupes shared `asset` names, writes SVGs and calls
`magick -background none <svg> <png>`; `--out` defaults to `<root>/scripts`.

### `materialize`, `fetch-arcgis` and `census-grid`

- `materialize`: exports embedded non-relief layers from a reference `.rgis` to config
  filenames under `<target-dir>` (compact GeoJSON or contour GeoPackage with exact feature
  rows/geometry blobs), copies the packaged DEM, and prints layer feature counts +
  `materialized into <dir>`.
- `fetch-arcgis`: pages a FeatureServer/MapServer layer via `curl` (1000/page, max 100 pages,
  alternating `exceededTransferLimit`, duplicate-offset refusal, error/truncation checks) to
  compact GeoJSON and prints `<out>: <n> features`.
- `census-grid`: picks the 2026 Census Statistical Grid region from frame bbox, uses or
  downloads/extracts the cached regional GeoPackage/ACLF (via `curl`), joins housing classes
  and reprojects Albers → WGS 84 UTM, writing `<data-dir>/census_housing.geojson`.

### `build`

Emits the official `landnav-maps` build command stream for one area config
(`areas/<slug>.json`, resolving `extends`, applying defaults and validating like
`config.rs`) through the pure `landnav-build` package:

```sh
landnav-kit build slade --root /mnt/development/landnav-maps --dry-run \
  --cmds-out /tmp/slade_commands.txt
# equivalently: LANDNAV_REPO_ROOT=/mnt/development/landnav-maps landnav-kit build slade --dry-run
```

- `--root DIR` points at the `landnav-maps` repo root (default `LANDNAV_REPO_ROOT`, else search
  upward from the current directory for `areas/`, `scripts/`, `tests/fixtures/`); configs/assets/data
  are read in place, never copied.
- `--cmds-out PATH` writes the normalized command stream (`<DATA>`, `<SCRIPTS>`,
  `<PROJECT>` placeholders); without it the stream prints to stdout.
- `--data-dir` and `--project` override the prepared data directory / output path.
- `--dry-run` emits only the normalized command stream. Without it, the host runs the raw
  command stream through `rustgis-cli` (`--save <project>`, requires `rustgis-cli` on PATH),
  prints exit/command summary/stdout/stderr, then portabilizes the saved project in place
  with `landnav-verify` and prints `saved <project>`. The default project path is under
  `<root>/projects`, so pass `--project` outside `landnav-maps` to keep it untouched.
- Parity: 29/29 `tests/fixtures/*_commands.txt` are byte-exact and all 33 area configs
  (including 4 prototypes) match the official Rust binary via
  `python3 tools/parity/build_commands.py --kit <landnav-kit> --root /mnt/development/landnav-maps --all-configs`.
  See [`docs/BUILD_COMMANDS.md`](../../docs/BUILD_COMMANDS.md).

### `contours`, `osm`, and DEM prep helpers

```sh
landnav-kit contours data/rapa_nui/dem_wgs84.tif --interval 20 --out contours20.gpkg
landnav-kit contours data/rapa_nui/dem_wgs84.tif --levels 5,15,35 --out levels.gpkg \
  [--index-levels 100,200 --index-out index.gpkg] [--field ELEV] [--layer contour] \
  [--nodata V] [--ignore-nodata]
landnav-kit osm vectorize --root /mnt/development/landnav-maps rapa_nui --out /tmp/osm-rapa
landnav-kit osm vectorize --area data/rapa_nui --config areas/rapa_nui.json --out /tmp/osm-rapa
landnav-kit osm import-cache --root /mnt/development/landnav-maps rapa_nui --out /tmp/osm-cache
landnav-kit feet data/fort_sill/dem_wgs84.tif /tmp/fort_sill_ft.tif
landnav-kit clamp-sea data/rapa_nui/dem_wgs84.tif /tmp/rapa_clamped.tif
landnav-kit hgt data/rapa_nui/S28W110.hgt /tmp/rapa.tif -109.35 -27.20 -109.20 -27.05 --clamp
landnav-kit warp-nad83 data/slade/dem_nad83.tif /tmp/slade_wgs84.tif
landnav-kit warp-utm in.tif out.tif EPSG:32616 XMIN YMIN XMAX YMAX 10 --bilinear
landnav-kit plan-dem areas/monte_capanne.json /tmp/dem_source.json
```

Parity measured against `landnav-maps`: feet 0 pixel diff on `slade`/`fort_sill`; clamp-sea
0 diff on `monte_capanne`/`rapa_nui`; SRTM HGT 0 diff on `rapa_nui`, `uluru`, `machu_picchu`,
`gobekli`, `thingvellir`; `warp-nad83` 19/19 pixel-exact; `warp-utm` bilinear bit-identical to
terrio/GDAL; offline `plan-dem` 11/11 `dem_source.json` byte-exact. Output GeoTIFF blocking
uses the official `dem.rs` 8 KiB strip budget for DEM rasters and terrio's default 64 KiB
budget for analysis/terrain/hydro/science/feet outputs; GDAL block layout matches while
per-strip compressed stream bytes may differ. Real live downloads were verified pixel-exact
for Mount Everest and Monte Capanne (Copernicus), Rapa Nui (SRTM), and the real USGS 3DEP
historical `slade` tile `n38w084` (454,604,429 bytes, 10812×10812 Float32 LZW+predictor-3
COG): `dem_nad83`/`dem_wgs84`/`dem_ft` 0/4,665,600 diffs and exact metadata vs committed +
fresh official, 5.2 s / 1.38 GiB RSS legacy, 7.4 s / 3.09 GiB RSS `usgs_auto` offline,
`dem_source.json` 268 B byte-exact; OSM live fetch is covered deterministically by mock HTTP
and cached-XML rehydration.

Committed gates wired into `tools/verify_all.sh`: `tools/parity/contours.py` (58/58 current-config
contour GPKGs exact with R-tree validation), `tools/parity/osm.py` (195/195 cache JSONs byte-exact;
311/311 layers exact, 305 byte-exact + 6 `sites.geojson` semantic within 1e-12°),
`tools/parity/prep.py`, `tools/parity/analyses.py`, `tools/parity/live_prep.py` (8 mock-HTTP OSM checks),
`tools/parity/geo_declination.py` (33/33 audit byte-exact, 28/28 SVG byte-exact + PNG AE=0),
`tools/parity/materialize.py` (4 areas exact + R-tree), `tools/parity/arcgis.py` (11 mock-server checks)
and `tools/parity/census.py` (145 CONUS features exact, coords ≤8.53e-14°, synthetic regional
HIMOI probe). Optional on-demand `tools/parity/live_dem.py` (`--live`/`LANDNAV_LIVE=1`) validates a
real USGS 3DEP tile and skips by default.

## Validation

With the workspace including this package:

```sh
blood check
blood test .          # workspace: 294 tests (this package: 33)
blood lint landnav_kit
```

Results in this environment: `blood check` ok; workspace `blood test .` 294/294 passed;
`blood lint landnav_kit` 0 findings.

> Note: both CI and `tools/verify_all.sh` lint all 17 targets, including
> `landnav-verify`, `landnav-export`, `landnav-qa`, `landnav-prep` and `landnav-ingest`.

## Terrio parity

```sh
python3 /mnt/development/blood-landnav/tools/terrio-parity/compare.py run \
  --cmd "/tmp/opencode/bin/landnav-kit {subcommand} {args} {input} {output}" \
  --out-dir /tmp/opencode/kit-out
```

**Result: 45 / 45 cases passed.**

All 45 cases pass, including all 10 aspect fixtures (now bit-identical via `landnav-terrain.aspect_f32`), all viewshed cases including `--md 120` cropping, and all exact Byte hillshade cases.

The Float32 aspect parity gap was fixed additively by `landnav-terrain.aspect_f32` (terrio
`f32` window sums, DX/DY widened for `atan2`, f32 angle adjustments), which the CLI uses for
`aspect`; all 10 aspect fixtures are now bit-identical to terrio output.

## Known limitations

- Classic single-band TIFF input only (uncompressed, Deflate or LZW, predictor 1/2/3 from
  `landnav-raster`); BigTIFF, multi-band, PackBits/JPEG and rotated rasters are rejected.
- `dem` requires a north-up raster (positive dx, negative dy, zero rotation).
- `--kernel-version 3.13` is accepted but terrain arithmetic remains the 3.12 kernel (the core
  terrain package implements 3.12; `--multidirectional`/`--igor` are not exposed). `--threads` is
  parsed but computation is single-threaded.
- Geographic scale derivation assumes the WGS 84 ellipsoid and degree unit for any geographic EPSG
  because the raster model stores only the EPSG code, not full CRS WKT.
- `geo` uses WGS 84 only; `geo mgrs` defaults to precision 5.
- `export science-pack`/`geolibre`/`field-pack` require prepared inputs and do not run
  Python/QGIS/PDF generators; ZIP DEFLATE member streams are valid but do not byte-match
  zlib container bytes (see [`docs/EXPORT.md`](../../docs/EXPORT.md)).
- QA GeoPackage metadata covers the pipeline's feature-table subset and TIFF metadata assumes
  north-up single-band WGS 84 rasters; `--no-gdal` reproduces the GDAL-unavailable QA path
  (see [`docs/QA.md`](../../docs/QA.md)).
- `prep` prefers cached inputs and falls back to live host DEM/OSM acquisition via `curl`
  when caches are absent (`--skip-osm` forces cached OSM only); raw Census grid generation is
  the separate `census-grid` command (all six regional Albers WKT1 grids with WGS 84 UTM
  targets). Live transport requires `curl`. Real USGS 3DEP historical `n38w084` 10812×10812
  tile end-to-end prep was verified (0 diffs on `dem_nad83`/`dem_wgs84`/`dem_ft` vs official;
  `dem_source.json` byte-exact for `usgs_auto`; live host-`curl` fetch validated through
  localhost; a direct 455 MB single-stream download hit the 300 s curl timeout at observed
  bandwidth). Raw USGS tiles are not committed; USGS decode remains covered by pure GDAL
  fixtures + a synthetic tiled tile and the optional `LANDNAV_LIVE=1 python3
  tools/parity/live_dem.py ...` script (skips by default and is not in `tools/verify_all.sh`).
  Intermediate `dem_tiles.vrt` is not written (in-memory mosaic; cap 500M cells). Batch
  `declination` PNGs require ImageMagick `magick`; `fetch-arcgis`/live transport error
  wording comes from `curl`. Committed `tools/parity/prep.py`, `tools/parity/live_prep.py` and
  `tools/parity/analyses.py` are wired into `tools/verify_all.sh` when `landnav-maps` is present.
