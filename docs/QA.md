# Provenance, catalog and QA (`landnav-qa`)

`packages/landnav-qa` (`caps: []`, no FFI, no runtime dependencies; depends on
`landnav-build` and `landnav-raster`) ports the official `landnav-maps` delivery/QA stack:
sources-registry provenance, sheet/delivery catalog, and local OSM/vector QA reports.
`landnav-kit` (`qa_cli.blood`) owns filesystem/stdio/env access and the `provenance`,
`catalog` and `qa` CLI commands. Package layout and API are summarized in
[`packages/landnav-qa/README.md`](../packages/landnav-qa/README.md).

## Package layout

| File | Contents |
|---|---|
| `json.blood` | Ordered JSON helpers over `landnav_build.JValue`, Python-compatible parser accepting `NaN`/`Infinity`, deterministic `json.dumps(indent=2, ensure_ascii=False, sort_keys=...)`, Python-style character clipping |
| `registry_data.blood` | Embedded snapshot of `config/sources_registry.json` for partial-repo catalog fallback (local `--root/config/sources_registry.json` always wins when present) |
| `provenance.blood` | Registry validation/locking, DEM family planning (with `dem_source.json` override), optional layer matching, derived-layer detection, source/attribution/derived resolution, publish gate, `show_payload`, `check_all_report`, `summary_report` |
| `catalog.blood` | Schema-1 sheet/delivery catalog, fast compact `.rgis` first-map layer scanner, Git LFS pointer fallback, summary table and invariant checker |
| `sqlite_gpkg.blood` | Minimal pure SQLite 3 b-tree/record reader extracting the GDAL `ogrinfo -json -so` subset used by OSM QA (driver/layers/feature counts/geometry types/fields/extents) without GDAL/SQLite |
| `qa.blood` | GeoJSON structural/coordinate/name inspection, TIFF metadata via `landnav-raster.parse_geotiff` with gdalinfo-compatible WGS 84 extent rounding, provenance summary, nine checks, schema-1 report assembly/formatting (`render_report`, `format_summary`) |
| Tests | `landnav_qa_tests.blood` (10 tests): JSON/Python constants, registry validation, provenance resolution/families/optional/derived/gate, layer name rules, check-all semantics, catalog build/invariants/fast scanner/LFS/fallback, GeoJSON invalid geometry counts, QA name coverage/fail-vs-warn, helpers/TIFF/report formatting |

## CLI (`landnav-kit`)

```sh
landnav-kit provenance show <slug> [--root DIR]
landnav-kit provenance check-all [--root DIR]
landnav-kit provenance summary [--root DIR]
landnav-kit catalog [--json | --check] [--root DIR]
landnav-kit qa <slug> [--out DIR] [--data-dir DIR] [--json] [--strict] [--root DIR] [--no-gdal]
```

- `--root` defaults to `LANDNAV_REPO_ROOT`, else searches upward for a root with `areas/`,
  `scripts/` and `tests/fixtures/`.
- **provenance**: `show` prints pretty JSON provenance payload for one sheet (exit 1 on
  load/payload error); `check-all` prints the pretty report and exits 1 if `ok` is false;
  `summary` prints the pretty summary (exit 1 on error). The registry is read from
  `<root>/config/sources_registry.json`; missing/unreadable registry prints an error and
  exits 1.
- **catalog**: default prints the catalog summary table; `--json` prints schema-1 catalog
  JSON; `--check` runs invariant checks and prints
  `catalog check passed: <total> sheets (<public> public, <off> off-storefront, <proto> prototype)`
  or fails with `catalog check failed: ...`. `--json` and `--check` are mutually exclusive.
- **qa**: inspects the sheet's configured vector/GeoJSON/GeoPackage/raster artifacts, builds a
  schema-1 report at `<out>/osm_qa.json` (default out `<root>/dist/qa`), and prints the report
  JSON (`--json`) or summary text plus report path. `--strict` exits 1 when any check is FAIL;
  `--no-gdal` reproduces the GDAL-unavailable QA path (marks GDAL entries unavailable instead
  of running embedded GPKG/GeoTIFF metadata readers); `--data-dir` overrides the data area
  directory.

## Parity and limitations

Committed gate `tools/parity/qa.py` generates all expectations read-only from the official
`landnav-maps/scripts/{provenance,sheet_catalog,osm_qa}.py` at runtime (no stored scratch
oracles) and checks:

- provenance `show` 33/33 byte-exact; `check-all`/`summary` byte/exit exact; kansas_city
  blocked (3 unknown sources); synthetic `maxar_open_data` temp repo show/check-all blocked
  exact.
- catalog JSON/summary/`--check` byte/exit exact on the repo and temporary partial,
  Git-LFS-pointer and broken-registry repos (sanitized errors, no temp-path leak).
- OSM QA 27/27 fresh official reports byte-exact and 26/27 committed `dist/qa` reports
  byte-exact; the committed `dist/qa/mount_everest/osm_qa.json` predates a layer-stack
  reduction in `areas/mount_everest.json` while fresh official output matches Blood;
  missing-GDAL path exact, `--strict` empty-data exit 1 with 12 missing layers and no path
  leak, and synthetic invalid-geometry / zero-name reports exact.

Limitations: GeoPackage metadata extraction covers the feature-table subset used by this
pipeline (standard `gpkg_contents`/`gpkg_geometry_columns` and simple attribute tables);
GeoTIFF metadata assumes a north-up single-band raster with WGS 84 transform (matching all
repo DEMs); `--no-gdal` intentionally reproduces the GDAL-unavailable path. The root
`blood-lint.json` allows clone-heavy JValue DOM access perf advice for this port.
`tools/verify_all.sh` and CI lint all 19 targets including `landnav-qa`,
`landnav-ingest` and `blood-gis`; `LANDNAV_VERIFY_SKIP_SLOW=1` skips this gate in `verify_all.sh`.

```sh
blood test .               # workspace: 294 tests (this package: 10)
blood lint landnav-qa      # 0 findings
```
