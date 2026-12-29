# Derivative export (`landnav-export`)

`packages/landnav-export` (`caps: []`, no FFI, no runtime dependencies) is a pure-Blood port
of the `landnav-maps` derivative packagers: science pack, GeoLibre project export and field
delivery pack. `landnav-kit` owns all filesystem/stdio/env orchestration and the `export`
CLI commands. Package API details are in
[`packages/landnav-export/README.md`](../packages/landnav-export/README.md).

## Layout

| File | Contents |
|---|---|
| `format.blood` | `ExportError`, Python-compatible number/JSON formatting (`ensure_ascii=False` compact + `json.dumps(indent=2)` pretty), SHA-256 hex, `human_size`, HTML escaping, path/slug guards (`validate_slug`, `safe_report_path`, forbidden-path checks that strip ordinary `http(s)://` URLs before local-path scanning), JSON DOM helpers |
| `zip.blood` | Deterministic classic ZIP writer: fixed `2026-01-01` timestamp, DEFLATE via `std.compress.deflate`, Unix `create_system=3`, `0o644<<16` external attributes, sorted member order |
| `provenance.blood` | License registry validation (`validate_registry`), DEM-family resolution (`dem_family`, `dem_planned_family`, `terrain_family`), `sheet_provenance(cfg, registry, dem_source_text)` returning source/derived/unknown layer provenance, `summarize_provenance` |
| `science_pack.blood` | Science output catalog (`output_files`/`required_names`), preview candidate order, `build_readme` (methods, citations, attribution, statistics, top-10 table), `build_zip` |
| `geolibre.blood` | GeoLibre format `0.2.0` project builder (`build_project`: inline GeoJSON, relief `cog` layer, styles, storymap, print layout, metadata, base-URL normalization/validation), `validate_geolibre`, feature-collection/geometry/style helpers, path-safety helpers |
| `field_pack.blood` | RustGIS raster path mapping/rewriting (`raster_target_rel`, `collect_raster_entries`, `apply_raster_rewrites`), file classification, manifest (`build_manifest`), checksums (`checksums_text`), `README_FIELD.md` rendering (`build_field_readme`), local-path safety guard |
| Tests | `landnav_export_tests.blood` (9 tests): format helpers/u64 JSON, provenance source/derived/unknown resolution, deterministic ZIP writer/reader roundtrip+CRC, science-pack README, GeoLibre build/validation, field-pack paths/manifest/checksums/rewrite/readme |

## CLI (`landnav-kit export ...`)

```sh
# Science pack from prepared science outputs in data dir
landnav-kit export science-pack <slug> [--root DIR] [--data-dir DIR] [--out DIR]

# GeoLibre project from a prepared web bundle
landnav-kit export geolibre <slug> --web-dir DIR [--out PATH] [--base-url URL] [--root DIR]

# Field delivery pack from prepared web/QGIS/science/print artifacts
landnav-kit export field-pack <slug> [--root DIR] [--out DIR] [--web-dir DIR] \
  [--science-dir DIR] [--qgis-dir DIR] [--print-dir DIR] [--project PATH] \
  [--no-auto] [--include-qgis|--no-qgis] \
  [--include-science|--no-science] [--include-print|--no-print]
```

Semantics (verified against `export_cli.blood` / `field_cli.blood`):

- **science-pack**: requires the eight science outputs in the data dir (six
  `science_*.tif` rasters, `science_depressions.geojson`, `science_stats.json`); missing
  files fail with a hint to run `target/release/landnav science <slug>`. Copies required
  files plus preview PNG candidates (`<slug>_science_map.png` then sorted `science_*.png`)
  into `<out-root>/<slug>/`, writes `README.md`, then writes
  `<out-root>/<slug>_science_pack.zip`. Default out root: `<root>/dist/science`.
- **geolibre**: reads a prepared web bundle `<web-dir>/<slug>/manifest.json` (default
  web-dir `<root>/dist/web`), inline GeoJSON fallback layers, PMTiles paths and optional
  relief `cog` layer, builds a validated format `0.2.0` project, and writes pretty JSON
  (default `<root>/dist/field_packs/<slug>/<slug>.geolibre`); `--out` may be a file or a
  directory. Base URLs must be normalized http(s) URLs without userinfo/secret query params;
  bundle paths must stay inside the bundle.
- **field-pack**: stages `<out-root>/<slug>/` (default out root
  `<root>/dist/field_packs`), requires a prepared web bundle with `manifest.json` and
  `index.html` (`--web-dir`, default `<root>/dist/web`); it does **not** invoke
  `scripts/export_web.py` / `scripts/export_qgis.py`. Rewrites the embedded RustGIS project
  raster paths into the pack, copies web/QGIS/science/print artifacts per options (defaults:
  science on, print on, QGIS off), builds `${slug}.geolibre`, `README_FIELD.md`,
  `manifest.json` (schema version 1, SHA-256/size/kind per file, provenance summary,
  artifacts/versions/warnings), `checksums.sha256`, then writes
  `<out-root>/<slug>_field_pack.zip` with deterministic ZIP structure. `--no-auto` only
  changes missing-bundle messaging; automatic Python generation is not available inside the
  pure host. Symlinks in source trees are refused.

## Capability boundary and limitations

- Pure package (`caps: []`); orchestration/filesystem/process boundaries live in
  `landnav-kit`, which has no process/network capability, so Python bundle exporters are
  external prerequisites when prepared bundles are missing.
- ZIP member content, order, timestamps, attributes, CRCs and header structure match Python
  `zipfile`; compressed DEFLATE streams come from `std.compress.deflate` and do not
  byte-match zlib, so archive container bytes differ even though every member inflates
  identically.
- JSON preserves `u64` values above `i64::MAX` via `JValue.Uint` so `.rgis` rewrites are
  lossless.
- Science-pack/field-pack outputs depend on prepared inputs (science outputs, web bundle,
  optional QGIS/print artifacts); no cartography or PDF/QGIS generation is implemented here.
- Package tests (9) cover pure formatting/provenance/ZIP writer+reader/science/geolibre/field-pack logic
  with synthetic fixtures (including URL-tag path-safety cases); `landnav-kit` adds parser coverage
  (`parse export commands and defaults`). The committed `tools/parity/exports.py` gate validates
  all 34 science packs (file tree/README byte-exact + ZIP members/content/structure exact),
  34 GeoLibre projects byte-exact, and 34 field packs (tree/manifest/checksums/README/rgis/
  geolibre byte-exact + ZIP member order/content/structure exact; raw DEFLATE container
  bytes differ by design). `LANDNAV_VERIFY_SKIP_SLOW=1` skips the field-pack section in
  `tools/verify_all.sh`.

```sh
blood test .               # workspace: 295 tests (this package: 9)
blood lint landnav-export
```
