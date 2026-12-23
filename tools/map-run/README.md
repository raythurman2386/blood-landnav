# Map-run acceptance harness

`run_map.py` runs the pure-Blood Field Kit against one `landnav-maps` area without modifying
`landnav-maps`. It is the repeatable acceptance check for the next map run:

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
