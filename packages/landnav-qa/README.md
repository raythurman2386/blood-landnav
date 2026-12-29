# landnav-qa

Part of the [LandNav Field Kit documentation](../../docs/README.md); subsystem page in
[`docs/QA.md`](../../docs/QA.md).

Pure-Blood (`caps: []`, no FFI/I/O) ports of the official `landnav-maps` delivery/QA stack:

- `json.blood` — ordered JSON DOM helpers, Python-compatible parser accepting `NaN`/`Infinity`,
  deterministic `json.dumps(indent=2, ensure_ascii=False, sort_keys=...)`, and Python-style
  character clipping.
- `registry_data.blood` — embedded snapshot of `config/sources_registry.json` for partial-repo
  catalog fallback (local `--root/config/sources_registry.json` always wins when present).
- `provenance.blood` — registry validation/locking, DEM family planning (with
  `dem_source.json` override), optional layer matching, derived-layer detection,
  source/attribution/derived resolution, publish gate, `check-all` and `summary` reports.
- `catalog.blood` — schema-1 sheet/delivery catalog, fast compact `.rgis` first-map layer
  scanner, Git LFS pointer fallback, summary table and invariant checker.
- `sqlite_gpkg.blood` — minimal pure SQLite 3 b-tree/record reader extracting the GDAL
  `ogrinfo -json -so` subset used by OSM QA (driver/layers/feature counts/geometry types/
  fields/extents) without GDAL or SQLite dependencies.
- `qa.blood` — GeoJSON structural/coordinate/name inspection, TIFF metadata via
  `landnav-raster.parse_geotiff` with gdalinfo-compatible WGS 84 extent rounding, provenance
  summary, nine checks, schema-1 report assembly and formatting.
- `landnav_qa_tests.blood` — pinned unit tests (10 tests).

Host CLI wiring lives in `packages/landnav-kit/qa_cli.blood`:

```text
landnav-kit provenance show <slug> [--root DIR]
landnav-kit provenance check-all [--root DIR]
landnav-kit provenance summary [--root DIR]
landnav-kit catalog [--json | --check] [--root DIR]
landnav-kit qa <slug> [--out DIR] [--data-dir DIR] [--json] [--strict] [--root DIR] [--no-gdal]
```

Parity: committed gate `tools/parity/qa.py` (read-only `landnav-maps` scripts run at runtime)
checks provenance `show` 33/33 byte-exact, `check-all`/`summary` byte/exit exact, synthetic
maxar blocked exact, catalog JSON/summary/`--check` byte/exit exact on the repo and temp
partial/LFS/broken-registry repos, OSM QA 27/27 fresh official reports and 26/27 committed
`dist/qa` reports byte-exact (committed `mount_everest` predates a layer-stack reduction in
`areas/mount_everest.json`; fresh official matches Blood), plus missing-GDAL/empty-strict/
synthetic invalid/zero-name paths. See [`docs/QA.md`](../../docs/QA.md).

Limitations: GeoPackage metadata extraction implements the subset used by this pipeline's
feature tables (standard GeoPackage `gpkg_contents`/`gpkg_geometry_columns` and simple
attribute tables); GeoTIFF metadata assumes a north-up single-band raster with a WGS 84
transform (all repo DEMs). `--no-gdal` intentionally reproduces the GDAL-unavailable QA path.
The root `blood-lint.json` allows clone-heavy JValue DOM access perf advice.

```sh
blood test .               # workspace: 294 tests (this package: 10)
blood lint landnav-qa      # 0 findings
```
