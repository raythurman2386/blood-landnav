# landnav-export

Part of the [LandNav Field Kit documentation](../../docs/README.md); subsystem page in
[`docs/EXPORT.md`](../../docs/EXPORT.md).

Pure-Blood (`caps: []`, no FFI, no runtime dependencies) ports of the `landnav-maps`
derivative packagers. Filesystem/stdio/env orchestration and the `export` CLI commands live
in `landnav-kit`; no network or process capability exists in this package.

## Layout / public API

- `format.blood` — `ExportError`, Python-compatible number/JSON formatting
  (`ensure_ascii=False` compact and `json.dumps(indent=2)` pretty JSON), SHA-256 hex,
  `human_size`, `fmt_num`/`fmt_value`/`py_round`, HTML escaping, path/slug guards
  (`validate_slug`, `safe_report_path`, forbidden-path checks that strip ordinary
  `http(s)://` URLs before scanning so OSM website/path values are treated as data),
  ordered JSON helpers.
- `zip.blood` — `ZipInput`, `zip_input`, `zip_bytes`: deterministic classic ZIP writer
  (fixed `2026-01-01` timestamp, DEFLATE via `std.compress.deflate`, Unix
  `create_system=3`, `0o644<<16` external attrs, sorted members).
- `provenance.blood` — `validate_registry`, license classes/source fields, DEM-family
  resolution (`dem_family`, `dem_is_legacy`, `dem_in_us`, `dem_planned_family`,
  `terrain_family`), `sheet_provenance(cfg, registry, dem_source_text)`,
  `summarize_provenance` for source/derived/unknown layer provenance.
- `science_pack.blood` — `ScienceOutput`, `output_files`, `required_names`,
  `preview_candidates`, `attribution_lines`, `stats_lines`, `build_readme` (methods,
  citations, attribution, statistics, top-10 table), `PackFile`, `PackFileBytes`, `build_zip`.
- `geolibre.blood` — `FORMAT_VERSION = "0.2.0"`, `build_project(slug, manifest, geo_sources,
  pmtiles, relief_exists, base_url)` (inline GeoJSON, relief `cog` layer, styles, storymap,
  print layout, metadata, base-URL normalization), `validate_geolibre`, feature-collection
  validation, geometry/style/bbox/zoom helpers, `safe_bundle_rel_path`/`normalize_rel_posix`.
- `field_pack.blood` — `FIELD_PACK_SCHEMA_VERSION`, `DISCLAIMER`, raster path mapping/rewrite
  (`raster_target_rel`, `collect_raster_entries`, `apply_raster_rewrites`), `classify_file`,
  `ManifestEntry`/`build_manifest`, `ChecksumEntry`/`checksums_text`,
  `ReadmeInput`/`build_field_readme`.
- Tests: `landnav_export_tests.blood` (9 tests) covering format/u64 JSON, provenance,
  deterministic ZIP, science-pack README, GeoLibre build/validation, field-pack
  paths/manifest/checksums/rewrite/README.

API example:

```blood
let prov = landnav_export.sheet_provenance(cfg, registry, dem_source_text)?
let readme = landnav_export.build_readme(slug, cfg, files, stats, Option.Some(prov), pngs)
let project = landnav_export.build_project(slug, manifest, geo_sources, pmtiles,
    relief_exists, base_url)?
let _ = landnav_export.validate_geolibre(project)?
let manifest = landnav_export.build_manifest(slug, web_manifest, provenance_summary, entries,
    generated_at, project_info, qgis_info, science_info, geolibre_info, warnings,
    Option.Some(rustgis_data), print_info)
let zip = landnav_export.zip_bytes(inputs)
```

## CLI (`landnav-kit`)

```sh
landnav-kit export science-pack <slug> [--root DIR] [--data-dir DIR] [--out DIR]
landnav-kit export geolibre <slug> --web-dir DIR [--out PATH] [--base-url URL] [--root DIR]
landnav-kit export field-pack <slug> [--root DIR] [--out DIR] [--web-dir DIR] \
  [--science-dir DIR] [--qgis-dir DIR] [--print-dir DIR] [--project PATH] \
  [--no-auto] [--include-qgis|--no-qgis] \
  [--include-science|--no-science] [--include-print|--no-print]
```

Default outputs: `<root>/dist/science/<slug>/` + `<slug>_science_pack.zip`;
`<root>/dist/field_packs/<slug>/<slug>.geolibre`; `<root>/dist/field_packs/<slug>/` +
`<slug>_field_pack.zip`. `field-pack` defaults to science on, print on, QGIS off, and
requires a prepared web bundle (`dist/web/<slug>/manifest.json` + `index.html`). See
[`docs/EXPORT.md`](../../docs/EXPORT.md) and [`docs/CLI.md`](../../docs/CLI.md#export) for
full option semantics.

## Limitations

- ZIP member content, order, dates, attributes, CRCs and header structure match Python
  `zipfile`; compressed DEFLATE streams come from `std.compress.deflate` and do not
  byte-match zlib, so archive container bytes differ (valid archives; every member inflates
  identically).
- `field-pack` does not invoke `scripts/export_web.py` / `export_qgis.py` when prepared
  bundles are missing (no process/network capability); pass prepared artifacts and
  `--no-auto`.
- JSON preserves `u64` values above `i64::MAX` via `JValue.Uint` so `.rgis` rewrites are
  lossless.
- No QGIS/print/PDF generation; those artifacts must be prepared externally.
- Validated by committed `tools/parity/exports.py` (see [`docs/EXPORT.md`](../../docs/EXPORT.md)):
  all 34 science packs, GeoLibre projects and field packs match the read-only
  `landnav-maps/dist` artifacts; package tests (9) and host CLI parser tests remain pure-logic
  coverage. `zip.blood` also provides a classic ZIP reader/extractor (stored/DEFLATE, CRC-32
  and size checks) used by the Census cache path in `landnav-kit`.

```sh
blood test .               # workspace: 294 tests (this package: 9)
blood lint landnav-export
```
