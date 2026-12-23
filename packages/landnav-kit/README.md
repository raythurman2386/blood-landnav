# landnav-kit

Native command-line host for the pure-Blood LandNav field kernel (`landnav-geo`,
`landnav-raster`, `landnav-terrain`, `landnav-viewshed`, `landnav-build`, `landnav-vector`,
`landnav-osm`, `landnav-hydro`, `landnav-analysis`, `landnav-verify`). This package is the only layer with filesystem/stdio/env capabilities; the
core packages stay `caps: []` and FFI-free.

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
- `main.blood` — CLI dispatch, filesystem I/O (`build` config/asset loading, raster/vector
  writers), error reporting
- `kit_tests.blood`, `prep_tests.blood`, `osm_cli_tests.blood` — pure unit tests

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
  [--index-levels A,B --index-out <index.gpkg>] [--field ELEV] [--layer contour]
landnav-kit osm vectorize --root <landnav-maps> <slug> [--out <dir>]
landnav-kit osm import-cache --root <landnav-maps> <slug> [--out <dir>]
landnav-kit hydro --in <projected-dem.tif> --out-dir <dir> \
  [--crs EPSG:32616] [--center-e E] [--center-n N] \
  [--stream-threshold-km2 0.2] [--min-basin-km2 1.0] [--resolution-m 10]
landnav-kit prepare-terrain  --root <landnav-maps> <slug> [--out-dir <dir>]
landnav-kit prepare-terrain  --config <area.json> --in <dem.tif> --out-dir <dir>
landnav-kit prepare-viewshed --root <landnav-maps> <slug> [--out-dir <dir>]
landnav-kit prepare-viewshed --config <area.json> --in <dem.tif> --out-dir <dir>
landnav-kit prepare-science  --root <landnav-maps> <slug> [--out-dir <dir>]
landnav-kit prepare-science  --config <area.json> --in <dem.tif> --out-dir <dir>
landnav-kit clamp-sea <in.tif> <out.tif>
landnav-kit feet <in.tif> <out.tif>
landnav-kit translate-projwin <in.tif> <out.tif> ULX ULY LRX LRY
landnav-kit hgt <in.hgt> <out.tif> ULX ULY LRX LRY [--clamp]
landnav-kit warp-nad83 <in.tif> <out.tif> [--bilinear|--near] [--et E]
landnav-kit warp-utm <in.tif> <out.tif> EPSG XMIN YMIN XMAX YMAX RES \
  [--bilinear|--near] [--et E]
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
landnav-kit build <slug> [--root DIR] [--data-dir DIR] [--project PATH] \
  [--cmds-out PATH] --dry-run
landnav-kit verify [slugs...] [--root DIR] [--json]
landnav-kit verify <project.rgis> [--config area.json] [--layout NAME] [--crs CRS] [--area SLUG] [--json]
landnav-kit summarize <project.rgis> [--layout NAME] [--pretty]
landnav-kit portabilize <in.rgis> <out.rgis> --area <slug> [--root DIR] [--data-dir DIR]
landnav-kit verify-pipeline --commands [--root DIR]
landnav-kit verify-pipeline --area <slug> --project <file> [--reference <file>] [--root DIR]
landnav-kit fixture <area> [--out FILE] [--root DIR]
landnav-kit declination-svg <decl> <conv> <gm> <year> <out.svg>
landnav-kit version | --help
```

Errors print `error: ...` to stderr and exit 1. Successful commands exit 0.

### `dem`

Modes (case-insensitive): `hillshade` (`shade`), `slope`, `aspect`, `TRI`, `TPI`, `roughness`.

Options:

- `-b, --band 1` (only band 1), `--kernel-version 3.12|3.13`, `--threads N`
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
`epsg`) without values. `dump` prints the full parity JSON object
`{cols,rows,data_type,nodata,geo_transform,epsg,values}` using terrio/GDAL data-type names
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
landnav-kit declination-svg -6.6 -1.6 -5.0 2026 out.svg
```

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
- `--dry-run` is required. Saving/portabilizing the `.rgis` project needs `rustgis-cli`
  and is intentionally left as a separate host step; without `--dry-run` the command
  fails with that explanation.
- Parity: 29/29 `tests/fixtures/*_commands.txt` are byte-exact and all 33 area configs
  (including 4 prototypes) match the official Rust binary via
  `python3 parity/build_commands.py --kit <landnav-kit> --root /mnt/development/landnav-maps --all-configs`.
  See [`docs/BUILD_COMMANDS.md`](../../docs/BUILD_COMMANDS.md).

### `contours`, `osm`, and DEM prep helpers

```sh
landnav-kit contours data/rapa_nui/dem_wgs84.tif --interval 20 --out contours20.gpkg
landnav-kit osm vectorize --root /mnt/development/landnav-maps rapa_nui --out /tmp/osm-rapa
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
terrio/GDAL; offline `plan-dem` 11/11 `dem_source.json` byte-exact. Contours: 58/58 committed
GPKGs exact; OSM: 195/195 cache JSONs and 305/311 GeoJSONs byte-exact (remaining six differ
only in ≤2 ULP Python-compensated averaged points).

## Validation

With the workspace including this package:

```sh
blood check
blood test .          # workspace: 196 tests
blood lint landnav_kit
```

Results in this environment: `blood check` ok; workspace `blood test .` 196/196 passed;
`blood lint landnav_kit` 0 findings.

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

- Classic single-band uncompressed or DEFLATE TIFF input only (from `landnav-raster`); BigTIFF,
  multi-band and rotated rasters are rejected.
- `dem` requires a north-up raster (positive dx, negative dy, zero rotation).
- `--kernel-version 3.13` is accepted but terrain arithmetic remains the 3.12 kernel (the core
  terrain package implements 3.12; `--multidirectional`/`--igor` are not exposed). `roughness`
  ignores `--compute-edges` because the core API has no edge option for it.
- Geographic scale derivation assumes the WGS 84 ellipsoid and degree unit for any geographic EPSG
  because the raster model stores only the EPSG code, not full CRS WKT.
- `geo` uses WGS 84 only; `geo mgrs` defaults to precision 5.
