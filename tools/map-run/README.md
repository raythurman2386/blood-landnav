# Map-run acceptance harness

Part of the [LandNav Field Kit documentation](../../docs/README.md); overall parity gates in
[`docs/PARITY.md`](../../docs/PARITY.md).

Two read-only acceptance tools live here:

- `run_map.py` — runs the pure-Blood Field Kit geodetic helper sequence and six terrain
  modes against one `landnav-maps` area/DEM (optional projected viewshed) and compares to
  fresh terrio references; writes Blood/terrio GeoTIFFs plus `report.json`/`report.md`.
- `three_way.py` — builds one or more areas in isolated scratch dirs with legacy Python
  (`scripts/build_area.py`), pure Rust (`target/release/landnav build`), and Blood/RustGIS
  (`landnav-kit build` + `rustgis-cli --save` + Blood in-place portabilize), then compares
  normalized command streams (including golden fixtures when present), saved project
  SHA-256/size, official `landnav verify-pipeline` audit/structural diff, stage timings and
  optional `--render` 300 DPI layout PNG comparison. Reads `landnav-maps` read-only and
  never writes into it.

```sh
python3 tools/map-run/three_way.py --kit /tmp/opencode/bin/landnav-kit \
  --slugs rapa_nui,stone_mountain --out /tmp/opencode/three-way
python3 tools/map-run/three_way.py --kit /tmp/opencode/bin/landnav-kit --all --render
```

Options for `three_way.py`: `--landnav-maps DIR`, `--kit PATH`, `--slugs a,b`,
`--all`, `--out DIR`, `--render`, `--timeout SECONDS`. It requires `rustgis-cli` (and the
official `landnav`/Python export scripts for Python/Rust legs) and is not part of
`verify_all.sh` or CI; results depend on the local toolchain.

`run_map.py` runs the pure-Blood Field Kit against one `landnav-maps` area without modifying
`landnav-maps`. It is the repeatable acceptance check for the next map run:

Additional options accepted by `run_map.py`: `--landnav-maps DIR`,
`--dem PATH`, `--data-dir DIR`, `--terrio PATH`/`--no-terrio`, `--modes LIST`,
`--byte-abs X` (default 1.0), `--viewshed --ox X --oy Y [--oz 2] [--tz 0] [--md 0]`.
Default `--kit` lookup is `--kit`, `landnav-kit` on PATH, then
`/tmp/opencode/landnav-verify/bin/landnav-kit`.

```sh
# build the native kit first (or use tools/verify_all.sh output)
blood build landnav_kit.main -o /tmp/opencode/bin/landnav-kit

python3 tools/map-run/run_map.py --slug rapa_nui \
  --kit /tmp/opencode/bin/landnav-kit \
  --out /tmp/opencode/map-runs/rapa_nui
```

It reads `areas/<slug>.json` (resolving `extends`) and `data/<data_area>/dem_wgs84.tif`
read-only, then:

- runs `landnav-kit geo` for center UTM, MGRS square/p5, convergence, WMM declination span,
  G-M text/mils, center DMS and all four corner DMS labels; cross-checks the official
  `target/release/landnav geo <slug>` audit when present; verifies the declination diagram SVG
  byte-for-byte when the official SVG exists;
- runs `landnav-kit dem` in all six terrain modes on the full DEM;
- optionally runs `terrio` 0.15.0 on the same DEM and compares each Blood output with
  `tools/terrio-parity/compare.py` tolerances (Byte hillshade default allows ±1 LSB rounding;
  pass `--byte-abs 0` for strict exactness; Float32 uses abs 1e-3 / rel 1e-5);
- writes `<out>/blood/*.tif`, `<out>/terrio/*.tif`, `report.json` and `report.md`.

Geographic `dem_wgs84.tif` inputs skip `viewshed` (GDAL/terrio require a projected DEM). Pass
`--dem <projected.tif> --viewshed --ox ... --oy ...` when a projected map DEM is available;
the harness runs NORMAL viewshed through Blood and compares against terrio.

## Preflight on official map DEMs

- `rapa_nui`: geodetic checks pass (official audit 6/6); all six terrain modes exact (0
  mismatches across 173,489 cells).
- `stone_mountain`: geodetic checks pass (official audit 6/6); all six terrain modes pass
  (aspect/TRI/roughness exact; slope/TPI within Float32 tolerance; hillshade 287/2,254,068
  cells differ by ±1 LSB with default `--byte-abs 1`; use `--byte-abs 0` for strict exactness).
- Projected `utm_obstacle_32x32_int16.tif` + `--viewshed --ox 500045 --oy 4000155` matches
  terrio viewshed exactly.
