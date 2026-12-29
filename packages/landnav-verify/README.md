# landnav-verify

Part of the [LandNav Field Kit documentation](../../docs/README.md); subsystem page in
[`docs/VERIFY.md`](../../docs/VERIFY.md), parity gate in
[`tools/verify/README.md`](../../tools/verify/README.md).

Pure-Blood (`caps: []`) verification, structural summary/diff, command-fixture gate and
`.rgis` project portabilize for `landnav-maps`.

- `verify.blood`: `audit_project` (every check in `src/verify.rs::audit`, plus Python
  `scripts/verify_sheets.py`'s extra `raster overlay paths` root-relative existence check),
  `dem_path_info`, `raster_refs`, `CheckResult`/`format_check`, base64 image decoding + SHA-256
  for `summarize`, structural diff (`json_eq`, `structural_diff_keys`, `truncate_chars`),
  fixture helpers (`split_lines`, `commands_match`, `fixture_text`, `unified_diff`) and POSIX
  path helpers (`lexical_clean`, `relpath_posix`).
- `portabilize.blood`: `strip_sources`, `portabilize_value`, `portabilize_text` matching
  `src/build.rs::portabilize` (embedded vectors, dataset `source` → `null`, layer string
  sources dropped, relief raster path `../data/<area>/dem_wgs84.tif`, absolute overlay rasters
  relativized, missing overlay path filled from config filename, feature-array `source` fields
  preserved).

No filesystem/stdio capability: `landnav-kit` owns reads/writes and passes JSON/text and path
existence flags in. The JSON parser in `landnav-build/json.blood` is a direct recursive
byte/string parser into the ordered `JValue` DOM (no intermediate `std.json.Value` copy),
preserving `int`/`uint`/`float`, duplicate-key position rules and Python-compatible compact
serialization.

## Package API

```blood
let checks: Vec<landnav_verify.CheckResult> = landnav_verify.audit_project(
    project_value, cfg_value, layout_name, crs, scale, project_parent,
    dem_exists, raster_exists_flags, dem_source_text, data_dir_path)?

let summary: landnav_build.JValue =
    landnav_verify.summarize(project_value, Option.Some(layout_name))?

let portable: landnav_build.JValue =
    landnav_verify.portabilize_value(project_value, cfg_value, abs_data_dir, abs_output_parent)

let out_text: str = landnav_verify.portabilize_text(
    input_json_text, cfg_value, abs_data_dir, abs_output_parent)?
```

`audit_project` returns the same labels/order/details as Rust `verify.rs`, with
`raster overlay paths` inserted immediately after `vector layers carry data` (Python order).
Structure failures return a single failed `project structure` row. `summarize` mirrors
`verify.rs::summarize`: layer config/count/sorted field names, dataset source/geometry type,
raster path, layout names and layout elements with `image` replaced by `image_sha256` and
`source` removed from the first kind payload.

## CLI (`landnav-kit`)

```sh
# Official-compatible batch audit (official rows pass/fail identically; + raster row)
landnav-kit verify --root /mnt/development/landnav-maps [slug...] [--json]

# Single project audit with an explicit area config (or --area <slug>)
landnav-kit verify projects/rapa_nui_landnav.rgis \
  --config areas/rapa_nui.json --root /mnt/development/landnav-maps --json

# Structural summary JSON (compact; --pretty for Python-spaced one-line JSON)
landnav-kit summarize projects/rapa_nui_landnav.rgis [--layout NAME] [--pretty]

# Rewrite/verify a portabilized project (input may be unportabilized or already portable)
landnav-kit portabilize in.rgis out.rgis --area rapa_nui \
  --root /mnt/development/landnav-maps [--data-dir DIR]
# or: --config areas/rapa_nui.json instead of --area/--root

# Golden command fixture gate and fixture regeneration
landnav-kit verify-pipeline --commands --root /mnt/development/landnav-maps
landnav-kit verify-pipeline --area rapa_nui --project out.rgis \
  --reference projects/rapa_nui_landnav.rgis --root /mnt/development/landnav-maps
landnav-kit fixture rapa_nui --root /mnt/development/landnav-maps --out /tmp/rapa.txt
```

`verify` exit code is 0 only when every audited (non-prototype) sheet passes; batch unknown
slugs fail with `error: unknown area slug(s): ...`. Prototype notices are printed during
collection before sheet audits, matching `verify.rs::verify_sheets`. `--json` emits one compact
object: single `{slug,name,project,checks:[{label,ok,detail}],passed}`; batch
`{sheets:[...],passed_count,total,passed[,skipped:[...]]}`.

`verify-pipeline --area --project --reference` prints audit rows, then `structural diff vs
<ref>: identical` or `differ in [...]` with `  key: new=... ref=...` lines (truncated to 160
characters), matching `verify.rs`.

## Parity (29 committed sheets)

- `verify` audit: 29/29 PASS, every official check row (label, PASS/FAIL, detail) equal to
  `target/release/landnav verify` (637 rows); prototype order equal; extra Python raster row
  present and passing. Batch wall time ~5.3 s (release).
- `verify-pipeline --commands`: 29/29 PASS, stdout and exit equal to official binary.
- `summarize`: 29/29 JSON equal to `scripts/verify_pipeline.py::summarize` (checked with
  `tools/verify/parity.py`).
- `portabilize`: byte-idempotent on all 29 committed projects (output bytes equal input).
- `fixture`: writes byte-identical golden commands for 29/29 areas.

Run the reproducible gate:

```sh
blood build landnav_kit.main --release --opt 3 -o /tmp/opencode/verify-scratch/landnav-kit-release
python3 tools/verify/parity.py \
  --kit /tmp/opencode/verify-scratch/landnav-kit-release \
  --root /mnt/development/landnav-maps
```

## Performance (largest project: `kansas_city_property.rgis`, 131.7 MiB)

Measured on this workspace (release, warm filesystem, `/usr/bin/time -f %M`):

| operation | wall | peak RSS |
|---|---:|---:|
| direct JSON parse alone | ~0.9–1.1 s | ~1.2 GiB |
| `verify kansas_city` | ~1.2 s | ~1178 MiB |
| `summarize` (parse + summary) | ~1.6 s | ~1473 MiB |
| `portabilize` (parse + transform + compact dump) | ~1.8 s | ~1499 MiB |
| full `verify` batch (29 sheets) | ~5.3 s | process peak dominated by 131.7 MiB sheet |

The direct parser replaced the previous `std.json.Value` two-pass parse (`~1.9–2.1 s`,
`~2.3 GiB` RSS on this file) and round-trips the file byte-exactly through
`py_json_dumps(..., false)`.

## Tests

`landnav_verify_tests.blood` (12 tests) covers the passing minimal project, synthetic broken projects for
each audit check (frame/grid/measured/MGRS/edges/CRS/GZD/hillshade/picture/grid-box/G-M/datum,
vector source + data, packaged DEM/absolute/wrong name, raster overlay, legend/exclude/spot/
class labels, sidebar panel/content/legend-inside/ladder exclusion, detail/full profile,
corners, ticks, white-label/client imprint, Copernicus notice + family error, structure errors),
`summarize` (fields order, counts, image SHA-256, errors), `json_eq`/structural diff/truncate/
unified diff/line splitting/fixture text, `relpath_posix`/`lexical_clean`, and portabilize
(source stripping, feature preservation, raster relativization/fallback, missing relief raster
insertion, idempotence, invalid JSON). `landnav-kit/kit_tests.blood` covers CLI parsing for the
new commands.

## Limitations

- `materialize` (embedded vectors → GeoJSON/GeoPackage) lives outside this package in
  `landnav-kit materialize` + pure `landnav-ingest` (validated by `tools/parity/materialize.py`).
- Error detail strings for malformed JSON/project decode use Blood messages (`invalid JSON`,
  `invalid UTF-8`, I/O kind) rather than serde_json line/column text; valid projects and
  structure messages match.
- Two-digit grid-ladder detection matches ASCII `0-9` only (official regex accepts Unicode
  decimal digits; no committed sheet uses non-ASCII digit text).
- Base64 image decoding accepts canonical standard padded and unpadded forms (matching the
  standard/no-pad fallback used by `verify.rs`); error text is generic.
- `portabilize` computes relative raster paths from the output file's parent (the official
  in-place build passes the saved project path); for an in-place or projects-dir output it is
  byte-identical to official, and synthetic paths are covered by tests.
