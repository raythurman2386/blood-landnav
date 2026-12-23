# Terrio parity fixtures for Blood LandNav

Part of the [LandNav Field Kit documentation](../../docs/README.md); overall validation gates
and tolerances in [`docs/PARITY.md`](../../docs/PARITY.md).

Self-contained, offline regression/fixture set for the Blood packages being built in parallel:

- `packages/landnav-raster` — classic GeoTIFF reader/writer
- `packages/landnav-terrain` — hillshade, slope, aspect, TRI, TPI, roughness
- `packages/landnav-viewshed` — NORMAL viewshed
- `packages/landnav-kit` native CLI and the `landnav-kit-wasm` demo adapter

Everything here uses **Python 3 standard library only** plus the installed `terrio` CLI at fixture-generation
time. Comparing Blood outputs needs no network and no `terrio` (only `compare.py` + the fixtures).

Authored and verified with **terrio 0.15.0** (`which terrio`), default GDAL-3.12 arithmetic profile.

## Layout

```
tools/terrio-parity/
  oracle_tiff.py         pure-stdlib classic TIFF reader/writer + parity dump helpers
  dump_tiff.py           CLI: TIFF -> {cols,rows,data_type,nodata,geo_transform,epsg,values}
  generate_fixtures.py   regenerates inputs, runs terrio, writes expected JSON/TIFF/manifest/log
  compare.py             comparison harness (check / suite / run / self-check / list)
  fixtures/
    inputs/              7 small classic GeoTIFF DEMs (deflate strips)
    expected/            <input>.info.json, <case>.json (canonical), <case>.tif (terrio output)
    manifest.json        terrio version, input metadata, every case + flags + tolerance + SHA-256
    expected/terrio_commands.log   exact commands, exit codes, info summaries
```

Total fixture size: about **1.2 MiB** (7 inputs, 45 cases, 45 expected TIFFs + JSON dumps).

## Input fixtures

All inputs are classic little-endian single-band TIFFs, strips, DEFLATE compression 8, photometric
BlackIsZero, with `ModelPixelScale` (33550), `ModelTiepoint` (33922), `GeoKeyDirectory` (34735)
and `GDAL_NODATA` (42113) where applicable. All were validated with `terrio info --json INPUT`; the
raw JSON is saved at `fixtures/expected/<input>.info.json`.

| Input (`fixtures/inputs/`) | Size | Type | EPSG | Nodata | Source / purpose |
|---|---|---:|---|---|---|
| `rapa_nui_64x64_int16.tif` | 64x64 | Int16 | 4326 | none | Real crop of `/mnt/development/landnav-maps/data/rapa_nui/dem_wgs84.tif`, `x=256,y=192` (0.00027777° pixels). |
| `stone_mountain_64x64_float32.tif` | 64x64 | Float32 | 4326 | -999999 | Real crop of `/mnt/development/landnav-maps/data/stone_mountain/dem_wgs84.tif`, `x=704,y=704` (summit/valley relief, 0.00009259° pixels). |
| `synthetic_nodata_32x32_int16.tif` | 32x32 | Int16 | 4326 | -32768 | Sinusoidal hills, 5x5 flat plateau, 6x4 nodata hole, isolated nodata pixel; 0.0005° pixels. |
| `synthetic_ridge_valley_48x48_float32.tif` | 48x48 | Float32 | 4326 | -999999 | Fractional ridge/valley, 4x4 flat plateau, 2x2 nodata corner; 0.0005° pixels. |
| `utm_obstacle_32x32_int16.tif` | 32x32 | Int16 | 32617 | none | 10 m north-up UTM 17N, origin `(500000, 4000320)`, 100 m base, 30 m N-S wall at cols 12–13 with pass at row 16, 25 m hill. Viewshed shadow + pass. |
| `utm_flat_16x16_int16.tif` | 16x16 | Int16 | 32617 | none | 10 m north-up UTM 17N, origin `(500000, 4000160)`, all 100 m. Flat aspect/slope/hillshade and viewshed. |
| `utm_valley_32x32_int16.tif` | 32x32 | Int16 | 32617 | none | 10 m north-up UTM 17N, origin `(500000, 4000320)`, smooth U-shaped valley along row 16 (100–210 m). |

The two real crops are regenerated from the read-only LandNav DEMs when available; if that path is
absent, `generate_fixtures.py` preserves existing real-crop inputs and continues with the synthetic
fixtures. The committed fixture files themselves are static and require nothing external.

## Expected cases and exact terrio commands

45 cases in `fixtures/manifest.json` (`cases[]`). Each JSON dump is canonical; each `.tif` is the
exact terrio output that produced it. Command shape used by the generator:

```
terrio dem <MODE> [OPTIONS] INPUT OUTPUT
terrio viewshed [OPTIONS] INPUT OUTPUT
```

Core six metrics for each of the four geographic DEMs
(`rapa_nui_64x64_int16`, `stone_mountain_64x64_float32`, `synthetic_nodata_32x32_int16`,
`synthetic_ridge_valley_48x48_float32`):

| Case suffix | Exact flags / defaults | Output |
|---|---|---|
| `__hillshade` | `terrio dem hillshade INPUT OUTPUT` (defaults: `--az 315 --alt 45`, `-z 1`, Horn, `--kernel-version 3.12`) | Byte, nodata 0 |
| `__slope` | `terrio dem slope INPUT OUTPUT` (degrees, Horn) | Float32, nodata -9999 |
| `__aspect` | `terrio dem aspect INPUT OUTPUT` (azimuth clockwise from north, Horn; flat -> -9999) | Float32, nodata -9999 |
| `__tri` | `terrio dem TRI INPUT OUTPUT` (Riley) | Float32, nodata -9999 |
| `__tpi` | `terrio dem TPI INPUT OUTPUT` | Float32, nodata -9999 |
| `__roughness` | `terrio dem roughness INPUT OUTPUT` | Float32, nodata -9999 |

Option/edge coverage:

| Case id | Command flags | Notes |
|---|---|---|
| `synthetic_nodata_32x32_int16__hillshade_compute_edges` | `dem hillshade --compute-edges` | Edges and nodata neighbourhoods computed. |
| `synthetic_nodata_32x32_int16__slope_compute_edges` | `dem slope --compute-edges` | Same for Float32 slope. |
| `synthetic_ridge_valley_48x48_float32__hillshade_az270_alt30` | `dem hillshade --az 270 --alt 30` | Explicit light direction. |
| `synthetic_ridge_valley_48x48_float32__slope_percent` | `dem slope -p` | Slope in percent. |
| `synthetic_ridge_valley_48x48_float32__aspect_zero_for_flat` | `dem aspect --zero-for-flat` | Flat cells 0, nodata is `null` (no nodata). |
| `synthetic_ridge_valley_48x48_float32__aspect_trigonometric` | `dem aspect --trigonometric` | Counterclockwise from east. |
| `synthetic_ridge_valley_48x48_float32__tri_wilson` | `dem TRI --alg Wilson` | Mean absolute difference. |
| `utm_flat_16x16_int16__aspect` | `dem aspect` | All flat cells -> -9999. |
| `utm_flat_16x16_int16__aspect_zero_for_flat` | `dem aspect --zero-for-flat` | All 0, nodata `null`. |
| `utm_flat_16x16_int16__slope` | `dem slope` | Interior 0, edge -9999. |
| `utm_flat_16x16_int16__hillshade` | `dem hillshade` | Interior 181 (sin 45°·255), edge 0. |
| `utm_flat_16x16_int16__viewshed_normal` | `viewshed --ox 500075 --oy 4000085 --oz 2 --tz 0 --md 0 --om NORMAL` | All 255 visible, Byte, nodata `null`. |
| `utm_obstacle_32x32_int16__hillshade` / `__slope` / `__aspect` | `dem ...` | Projected CRS uses metre scale (xscale=yscale=1). |
| `utm_obstacle_32x32_int16__viewshed_normal` | `viewshed --ox 500045 --oy 4000155 --oz 2 --tz 0 --md 0 --om NORMAL` | Observer 2 m above pixel (4,16); 429 visible / 595 hidden. |
| `utm_obstacle_32x32_int16__viewshed_normal_md120` | `viewshed --ox 500045 --oy 4000155 --oz 2 --tz 0 --md 120 --om NORMAL --ov 0` | Crops output to 17x25, origin x=500000, y=4000280; 290 visible / 135 hidden. |
| `utm_valley_32x32_int16__hillshade` / `__slope` / `__aspect` | `dem ...` | Projected valley. |
| `utm_valley_32x32_int16__viewshed_normal` | `viewshed --ox 500085 --oy 4000155 --oz 2 --tz 0 --md 0 --om NORMAL` | Observer at pixel (8,16); 1005 visible / 19 hidden. |

Exact resolved commands with absolute paths are in `fixtures/expected/terrio_commands.log` and each
case's `terrio_command` array in `fixtures/manifest.json` (with `INPUT`/`OUTPUT` placeholders).

Terrain outputs copy the input CRS and geotransform. Geographic hillshade/slope derive the horizontal
metre scale from the CRS ellipsoid and centre latitude (GDAL ≥ 3.11 behavior, as terrio does);
projected EPSG:32617 DEMs use foot/degree ratio 1 because units are metres.

## JSON dump format

`dump_tiff.py` and every `fixtures/expected/<case>.json` produce:

```json
{
  "cols": 64,
  "rows": 64,
  "data_type": "Float32",
  "nodata": -9999,
  "geo_transform": [x0, sx, 0.0, y0, 0.0, -sy],
  "epsg": 4326,
  "values": [ ... flat row-major band-1 samples, length cols*rows ... ]
}
```

- `data_type` uses terrio/GDAL names: `Byte`, `Int16`, `UInt16`, `Float32`, `Float64`, ...
- Float32 values are written with 9 significant digits (exact IEEE-754 binary32 round-trip); Float64
  with 17 digits. This keeps JSON compact without losing expected values.
- Hillshade/viewshed outputs are `Byte` with `nodata` `0` (hillshade) or `null` (viewshed).
- `oracle_tiff.py` reads classic TIFFs, little/big endian, strips or tiles, compression 1
  (uncompressed) / 8 (DEFLATE) / 32773 (PackBits), predictor 1/2, 8/16/32/64-bit integer/float,
  GeoTIFF `ModelPixelScale`+`ModelTiepoint` or `ModelTransformation`, GeoKey EPSG, `GDAL_NODATA`.
  BigTIFF and multi-band rasters are intentionally unsupported (all fixtures are single-band classic).

## Tolerances

Metadata must match exactly except `geo_transform`, which is compared with absolute tolerance
`1e-9` per coefficient (override `--geo-tol`):

- `cols`, `rows`, `data_type`, `epsg` exact; `nodata` exact presence and value (float rel 1e-9 / abs 1e-6).

Pixel values use this documented rule for each cell (both finite or both NaN):

```
abs(expected - actual) <= abs_tol + rel_tol * max(|expected|, |actual|)
```

Defaults:

| Output type | abs_tol | rel_tol | Rationale |
|---|---:|---:|---|
| `Byte` (hillshade, viewshed) | `0` | `0` | Exact integer parity expected. Use `--abs 1` temporarily if a Blood hillshade differs only by rounding ±1. |
| `Float32` (slope, aspect, TRI, TPI, roughness) | `1e-3` | `1e-5` | Allows tiny differences from `atan`/`atan2` libm implementations and float32 sum ordering; e.g. at 360° tolerance is 0.0046°, at 1000 m 0.011 m. |
| `Float64` | `1e-6` | `1e-9` | Future high-precision products. |

Per-case tolerances are stored in `fixtures/manifest.json` (`cases[].tolerance`) and honored by
`compare.py` unless overridden on the command line (`--abs`, `--rel`, `--exact`).

## Comparison harness usage

Run from this directory or anywhere (paths are resolved from script location; relative `--actual` is
resolved from the current directory):

```bash
# One fixture vs a produced TIFF or JSON dump (case id or path for --expected)
python3 compare.py check \
  --expected rapa_nui_64x64_int16__slope \
  --actual /tmp/opencode/out/slope.tif
python3 compare.py --expected fixtures/expected/utm_obstacle_32x32_int16__viewshed_normal.json \
  --actual /tmp/opencode/out/viewshed.json --json

# Whole output directory with files named <case-id>.tif or <case-id>.json
python3 compare.py suite --dir /tmp/opencode/blood-outputs

# Run a Blood kit command template for all cases and compare each result
python3 compare.py run \
  --cmd "blood-kit {subcommand} {args} {input} {output}" \
  --out-dir /tmp/opencode/kit-out
# placeholders: {input} {output} {case} {subcommand} {mode} {args}
# e.g. {subcommand} -> "dem slope" or "viewshed", {args} -> "-p" / "--ox 500045 ..."

# Verify fixtures and terrio reproducibility (stored JSON vs stored TIFF + terrio rerun)
python3 compare.py self-check

# List cases / filter
python3 compare.py list
python3 compare.py list --filter viewshed
```

Exit code is 0 when all checks pass, 1 on fixture/value/meta mismatch (or missing output), 2 on usage
or missing manifest. Output reports `PASS/FAIL`, per-case tolerance, max absolute/relative error,
mismatch count, metadata errors, and up to `--max-samples` (default 10) sample mismatches with
index/row/col and expected/actual values. `--json-report PATH` writes the full report list for CI.

### How the Blood packages / kit should consume this

1. `landnav-raster`: implement `dump_tiff.py`-equivalent JSON output (fields above) or write classic
   GeoTIFFs; compare against `fixtures/expected/<input>.info.json` for reader metadata and use the
   expected TIFFs for writer round-trip checks.
2. `landnav-terrain`: for each case invoke Blood with the same flags as `cases[].subcommand`+`args`
   (see manifest) and compare via `compare.py run` or per-case `check`. Pay particular attention to
   nodata propagation (`__hillshade`, `__slope`, `--compute-edges`), flat handling
   (`aspect` vs `--zero-for-flat`), geographic scale (real crops EPSG:4326), and projected scale.
3. `landnav-viewshed`: match `--ox/--oy/--oz/--tz/--md/--om NORMAL`, Byte 0/255 output, no nodata
   value, output crop + geotransform for `--md 120` (`--ov 0`), and observer pixel snapping.
4. `landnav-kit` CLI: mirror the `terrio` argument order `terrio <subcommand> <flags> INPUT OUTPUT`
   and run `python3 compare.py run --cmd "blood-kit {subcommand} {args} {input} {output}"`.

## Regenerating fixtures

```bash
cd /mnt/development/blood-landnav/tools/terrio-parity
python3 generate_fixtures.py
# optional: python3 generate_fixtures.py --landnav-dir /path/to/landnav-maps/data
```

Requirements: `terrio 0.15.0` on PATH, Python 3 stdlib. Real-DEM crops read (read-only)
`<landnav-dir>/rapa_nui/dem_wgs84.tif` and `<landnav-dir>/stone_mountain/dem_wgs84.tif`; synthetic
inputs are always regenerated identically. The script rewrites `fixtures/inputs/*`, clears stale
expected artifacts for its own cases, runs every case, validates each input and output with
`terrio info --json`, writes JSON dumps, `manifest.json` with SHA-256s, and
`expected/terrio_commands.log`. It fails loudly on any non-zero terrio exit or metadata mismatch.
Regeneration does not touch any Blood package or `landnav-maps` files.
