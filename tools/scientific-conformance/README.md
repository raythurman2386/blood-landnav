# Scientific conformance harness

Part of the [LandNav Field Kit documentation](../../docs/README.md); methodology, measured
results, tolerances and known differences are in
[`docs/SCIENTIFIC_CONFORMANCE.md`](../../docs/SCIENTIFIC_CONFORMANCE.md).

Pure-Python-stdlib, independent analytic/differential/robustness harness for the built
`landnav-kit` CLI. It does not import or modify any Blood package.

## Layout

```text
tools/scientific-conformance/
  run.py          harness: fixtures, checks, JSON report, PASS/FAIL/SKIP exit code
  geotiff.py      pure-stdlib classic GeoTIFF reader/writer (adapted from tools/terrio-parity)
  results.json    committed result of the latest run (56 checks: 54 PASS, 0 FAIL, 2 SKIP)
  README.md       this file
```

## Usage

```sh
# build the CLI once (pinned toolchain)
export PATH=/tmp/opencode/blood-toolchain:/tmp/opencode/clang-root/bin:/home/raymondthurman/.local/bin:$PATH
export HOME=/tmp/opencode/blood-home
export BLOOD_CC=/tmp/opencode/clang-root/bin/clang
blood build landnav_kit.main -o /tmp/opencode/p0-conf-kit

python3 tools/scientific-conformance/run.py \
  --kit /tmp/opencode/p0-conf-kit \
  --work-dir /tmp/opencode/scientific-conformance-work \
  --json tools/scientific-conformance/results.json
```

`--kit` may also come from `LANDNAV_KIT`. `--work-dir` is recreated each run and holds the
generated GeoTIFF fixtures and outputs for inspection. `--json` writes the full
machine-readable report (environment/tool versions, summary, every check's tolerance,
metrics, details and notes). Without `--json`, results still print as one line per check and
a `SUMMARY: total=... PASS=... FAIL=... SKIP=... exit=...` line.

Exit status is `0` when there are no FAIL checks, `1` when any check FAILs; SKIPs are reported
honestly and do not fail the run. Missing optional tools (`gdaldem`, `gdal_viewshed`,
`gdal_contour`, `cs2cs`, `terrio`, `richdem`, whitebox) turn their checks into SKIPs with a
reason instead of passes.

## What it checks

- **Analytic fixtures** generated in `run.py` by `geotiff.py`: tilted plane, flat, nodata hole
  + isolated nodata, geographic plane, cone, bowl/paraboloid, saddle, ridge, asymmetric dome
  (plus 90°-rotated and origin-shifted copies), single-cell pit/spike, flat/wall/viewshed
  grids, numeric-nodata pillar, hydrology plane/pit/bowl/twin-valley grids, and cubic grids
  for discretization convergence.
- **Analytic expectations**: closed-form terrain values, option variants, flat behavior,
  nodata-window classification/`--compute-edges` (including TPI/roughness), quadratic/cone/spike responses, flat
  viewshed, max-distance crop/`--ov`, wall shadow/pass/high-observer geometry, numeric nodata as
  hole, draining-plane D8/TWI/HAND, Priority-Flood spill/depth/cells, twin watershed
  partition, basin polygon area, and plane contour residual.
- **Independent differentials**: GDAL 3.13.4 `gdaldem`/`gdal_viewshed`/`gdal_contour`,
  terrio 0.15.0 terrain/viewshed, PROJ 9.9.1 `cs2cs` UTM/convergence spot checks, richdem
  0.2.1 depression fill/`depressions-has`; whitebox is detected and skipped with a reason
  when absent. Metadata (dims, type, EPSG, nodata, geotransform) is checked as well as pixel
  max/RMS errors.
- **Metamorphic/property checks**: translation invariance, 90° rotation consistency (terrain,
  rotated light, viewshed), D8 flow-accumulation mass conservation, monotone stream-threshold
  behavior, discretization convergence `O(h²)`, determinism.
- **Robustness**: truncated/mutated/junk TIFF parser fuzzing through `info`/`dump`/`dem` and
  invalid CLI invocation checks; fails on crashes, signals, timeouts, or accepted truncations.

## Adding checks

Add fixtures in `build_fixtures()` and a `check_*` function called from `main()` via
`guarded(...)` so exceptions become FAIL checks rather than hiding other results. Record
every numeric metric with an explicit tolerance using `h.add(...)`; use `value_diff_stats()`
for abs/RMS/diff counts and `meta_errors()` for raster metadata. Do not mark a check PASS
without an actual assertion or measured metric.
