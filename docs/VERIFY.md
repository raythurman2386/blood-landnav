# Verification, summary and portabilize

`packages/landnav-verify` (`caps: []`) ports the official project audit, structural summary,
command-fixture gate and `.rgis` portabilization rules from `landnav-maps/src/verify.rs` and
`src/build.rs`. `landnav-kit` is the host that reads project/config JSON and writes output;
the package itself has no filesystem/stdio capability. Full API details and limitations are
in [`packages/landnav-verify/README.md`](../packages/landnav-verify/README.md); the parity
gate is documented in [`tools/verify/README.md`](../tools/verify/README.md).

## Pure package API

- `verify.blood`:
  - `audit_project(project_value, cfg_value, layout_name, crs, scale, project_parent,
    dem_exists, raster_exists_flags, dem_source_text, data_dir_path) -> Vec<CheckResult>`:
    every check in `verify.rs::audit` plus Python `scripts/verify_sheets.py`'s
    `raster overlay paths` root-relative existence check. Returns official check labels,
    order and details; structure failures return one failed `project structure` row.
  - `dem_path_info`, `raster_refs`, `CheckResult`, `format_check`, `audit_ok`.
  - `summarize(project_value, Option<str> layout_name) -> JValue`: layer config/count/sorted
    field names, dataset source/geometry type, raster path, layout names/elements with
    `image` replaced by `image_sha256` and first-kind payload `source` removed; base64 image
    decoding + SHA-256.
  - Structural/fixture helpers: `json_eq`, `structural_diff_keys`, `truncate_chars`,
    `split_lines`, `commands_match`, `fixture_text`, `unified_diff`; POSIX path helpers
    `lexical_clean`, `relpath_posix`.
- `portabilize.blood`: `strip_sources`, `portabilize_value`, `portabilize_text` matching
  `src/build.rs::portabilize`: embedded vectors stripped, dataset `source` → `null`, layer
  string sources dropped, relief raster path `../data/<area>/dem_wgs84.tif`, absolute overlay
  rasters relativized, missing overlay path filled from config filename, feature-array
  `source` fields preserved. Output is idempotent on already-portable projects.
- JSON parsing/serialization uses the direct ordered `JValue` parser/DOM in
  `landnav-build/json.blood` (preserves `int`/`uint`/`float`, duplicate-key position rules,
  Python-compatible compact output). It parses the 131.7 MiB
  `kansas_city_property.rgis` in ~0.9–1.1 s at ~1.2 GiB peak RSS and round-trips byte-exact.

## CLI (`landnav-kit`)

```sh
# Batch audit (default: all areas under --root; prototypes skipped with notice)
landnav-kit verify [slugs...] [--root DIR] [--json] [--data-dir DIR]

# Single project audit
landnav-kit verify <project.rgis> --config <area.json> [--layout NAME] [--crs CRS] \
  [--scale S] [--root DIR] [--data-dir DIR] [--json]
landnav-kit verify <project.rgis> --area <slug> [--root DIR] [--json]

# Structural summary JSON (compact; --pretty = Python-spaced single-line JSON)
landnav-kit summarize <project.rgis> [--layout NAME] [--pretty]

# Portabilize a project (input may be raw or already portable)
landnav-kit portabilize <in.rgis> <out.rgis> --area <slug> [--root DIR] [--data-dir DIR]
landnav-kit portabilize <in.rgis> <out.rgis> --config <area.json> [--root DIR] [--data-dir DIR]

# Golden command fixture gate and fixture regeneration
landnav-kit verify-pipeline --commands [--root DIR]
landnav-kit verify-pipeline --area <slug> --project <file.rgis> [--reference <ref.rgis>] [--root DIR]
landnav-kit fixture <area> [--out FILE] [--root DIR]
```

`verify --json` emits one compact object per sheet `{slug, name, project, checks:[{label, ok,
detail}], passed}`; batch emits `{sheets, passed_count, total, passed, skipped?}`. Exit code
is 0 only when every audited sheet passes; unknown slugs fail with
`error: unknown area slug(s): ...`. `verify-pipeline --area --project --reference` prints audit
rows then `structural diff vs <ref>: identical` or `differ in [...]` with truncated
`key: new=... ref=...` lines matching `verify.rs`. `fixture` writes the normalized command
stream (`<DATA>`, `<SCRIPTS>`, `<PROJECT>` placeholders) to stdout or `--out`.

## Parity and performance

- The reproducible gate `tools/verify/parity.py` passes on the committed suite:
  - `verify` audit: **29/29** sheets PASS, **637** official check rows identical to
    `target/release/landnav verify` (labels/order/details), plus one passing
    `raster overlay paths` row per sheet; batch ~5.3 s (release).
  - `verify-pipeline --commands`: **29/29** PASS, stdout and exit equal to official.
  - `summarize`: **29/29** JSON equal to `scripts/verify_pipeline.py::summarize`.
  - `portabilize`: byte-idempotent on all **29/29** committed projects.
  - `fixture`: **29/29** byte-identical golden command files.
- Largest project (`kansas_city_property.rgis`, 131.7 MiB, release, warm filesystem):
  verify ~1.2 s/~1.18 GiB peak RSS; summarize ~1.6–1.7 s/~1.47 GiB; portabilize
  ~1.8–2.0 s/~1.50 GiB (numbers vary slightly by run).
- Package tests: 12 synthetic tests covering a passing minimal project, broken cases for every
  audit check, summary/diff/fixture helpers, path helpers, portabilize source stripping and
  idempotence; `landnav-kit` has 32 host tests including verify/summarize/portabilize CLI
  parsing, export command parsing, data-ingestion parsers, geo audit and declination logic.

## Limitations

- `landnav-verify` does not own `materialize`; `landnav-ingest` implements materialize,
  ArcGIS pagination, Census grid preparation and read-only GeoPackage selection/reprojection,
  with live network access only in `landnav-kit` via `curl`.
- Malformed JSON/decode error detail strings use Blood messages (e.g. `invalid JSON`,
  `invalid UTF-8`, I/O kind) rather than serde_json line/column text; valid projects and
  structure messages match.
- Two-digit grid-ladder detection accepts ASCII `0-9` only (official regex accepts Unicode
  decimal digits; no committed sheet uses non-ASCII digits).
- Base64 decoding accepts canonical standard padded/unpadded forms matching the standard/
  no-pad fallback in `verify.rs`; error text is generic.
- `portabilize` computes relative raster paths from the output file's parent; for in-place or
  `projects/`-dir output it is byte-identical to official and synthetic paths are tested.

```sh
blood test .               # workspace: 260 tests (this package: 12)
blood lint landnav-verify  # note: verify_all.sh lint loop omits landnav-verify/landnav-export; CI omits landnav-export
```
