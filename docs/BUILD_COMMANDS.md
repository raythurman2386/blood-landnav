# LandNav build command stream (pure Blood)

Part of the [LandNav Field Kit documentation](README.md). Full public API and limitations
are in [`packages/landnav-build/README.md`](../packages/landnav-build/README.md).

`packages/landnav-build` is a pure-Blood (`caps: []`) port of the `landnav-maps`
`build --dry-run` command stream. `packages/landnav-kit` is the thin host that reads
the area configs and directory names and writes the stream; without `--dry-run` it can also
run the raw stream through `rustgis-cli` and portabilize the saved project.

## CLI

```sh
export PATH=/tmp/opencode/blood-toolchain:/tmp/opencode/clang-root/bin:$PATH
export LD_LIBRARY_PATH=/tmp/opencode/clang-root/usr/lib64
export BLOOD_CC=/tmp/opencode/clang-root/bin/clang
export HOME=/tmp/opencode/blood-home

blood build landnav_kit.main -o /tmp/opencode/bin/landnav-kit

landnav-kit build slade \
  --root /mnt/development/landnav-maps \
  --dry-run --cmds-out /tmp/slade_commands.txt

# Save + portabilize a project (requires rustgis-cli on PATH; keep --project outside maps)
landnav-kit build slade --root /mnt/development/landnav-maps \
  --project /tmp/slade_landnav.rgis

# or point at the repo root through the environment
LANDNAV_REPO_ROOT=/mnt/development/landnav-maps \
  landnav-kit build slade --dry-run --cmds-out /tmp/slade_commands.txt
```

Options:

- `<slug>` — area slug under `<root>/areas/<slug>.json` (required).
- `--root DIR` — `landnav-maps` repo root (default: `LANDNAV_REPO_ROOT`, else search upward from the current directory for `areas/`, `scripts/`, `tests/fixtures/`).
- `--data-dir DIR` — override the prepared data directory.
- `--project PATH` — override the output project path (dry-run: normalized `project.save`
  command; non-dry-run: target passed to `rustgis-cli --save`; default
  `<root>/projects/<cfg project>`).
- `--cmds-out PATH` — dry-run writes the normalized stream; non-dry-run writes the raw
  stream; without it dry-run prints to stdout.
- `--dry-run` — emit only the normalized fixture-style command stream. Without it, the host
  invokes `rustgis-cli run ... --save <project>`, requires it on PATH, then portabilizes the
  saved project in place with `landnav-verify`. Non-dry-run can write into `landnav-maps`
  when `--project` is left at the default, so pass `--project` outside the checkout to keep
  it untouched.

`--root` must contain `areas/`, `scripts/` and (for `dem_source.json` lookups)
`data/`; nothing is copied.

## Output

The stream matches `landnav-maps/tests/fixtures/<slug>_commands.txt` byte-for-byte,
with the official verification placeholders:

- `<DATA>/...` — the resolved data directory (`<root>/data/<data_area-or-slug>`)
- `<SCRIPTS>/...` — `<root>/scripts`
- `<PROJECT>/<filename>` — the `project.save` basename

## Label profiles, classes, and density tuning

`landnav-build` implements the shared `landnav-maps` label profiles (`classic` default,
`cartographic` for audited sheets), per-layer/per-class `halo`/`haloColor`/`haloWidth`,
`bold`/`italic`, style keys (`font`, `spacing`, `stretch`, `background`, `wrapChar`,
`wrapLength`, `lineAlign`), placement keys (`placement`, `repeat`, `lineOffset`, `offset`,
`overrun`, `otherPositions`, `stack`, `minSize`, `fit`, `abbreviations`, `weight`,
`obstacleWeight`, `clearance`, `removeDuplicates`, `callout`, `guide`), and `label_classes`
(`labels.class.add` + per-class commands + `labels.class.update` hiding the default class).
For example, dense urban sheets can label only the major roads once per corridor:

```json
"label_profile": "cartographic",
"labels": {
  "Main Roads": {"size": 5.5, "placement": "parallel", "removeDuplicates": 350},
  "Places": {"size": 7.5},
  "Peaks": {}
}
```

Omit `Local Roads` from `labels` (while keeping the layer in `layers`) to draw the street
grid without 20k+ residential street-name labels. Classic-profile configs remain compatible
with pre-profile streams, and existing area configs and all 36 golden fixtures are
unaffected unless they opt into these keys.

## Relief transparency (Blood extension)

Canonical print sheets keep the relief layer at `transparency: 100` (no hillshade); `verify`
and golden fixtures enforce that standard. A personal/custom config may set
`relief.transparency` to `0..99` (for example `35` for a subtle hillshade) to emit the
existing `shadedRelief` DEM symbology at that layer transparency. Absent
`relief.transparency` defaults to 100 and leaves command streams unchanged. Blood config
validation rejects values outside 0–100; `landnav-kit verify` still reports the expected
`hillshade off` failure for sheets that enable it.

## County sheet profile (Blood extension)

`sheet_profile: "county"` adds a Blood-only county overview layout. It requires
`frame_size_km: [width_km, height_km]` and reads `scale` (defaults to 1:100,000 sizing
when provided in the config) to derive:

- page width = `max(400 mm, frame_width_mm + 40 mm)` and height = `frame_height_mm + 80 mm`
  (25 mm top collar + 55 mm bottom collar);
- page orientation (`landscape` when width >= height, otherwise `portrait`);
- centered frame, neatline and corner positions; right-anchored declination diagram,
  G-M text, brand and terrain notice; full-width credit line; bottom-left legend, scale
  bar, grid box and notes reflowed from the frame bottom.

The canonical `landnav-maps` Python and Rust tools accept only `detail` and `full`; a
county config is not portable to those pipelines. Use
[`tools/county-map/plan_county.py`](../tools/county-map/plan_county.py) to compute an
aligned county frame, write a config, and validate a rendered sheet (including the
RustGIS 8192-pixel frame-width limit and blank-column check).

## Verification

```sh
python3 tools/parity/build_commands.py \
  --kit /tmp/opencode/bin/landnav-kit \
  --root /mnt/development/landnav-maps --all-configs
```

- 36/36 non-prototype `*_commands.txt` fixtures byte-exact (`--root` or `--via-env`).
- `--all-configs` also compares all 40 area configs (including the 4 prototypes)
  against the official `target/release/landnav` command stream.

## Limitations

- `.rgis` saving/portabilize is not in the pure `landnav-build` package: `landnav-kit`
  non-dry-run `build` delegates to external `rustgis-cli` and then portabilizes the saved
  JSON via `landnav-verify`; that host path is not covered by the fixture gate (fixtures use
  `--dry-run`).
- Config validation error formatting is ported for the checks, but only the valid
  config command streams and typed pure-validation tests are parity-pinned.
- Graticule projection uses WGS 84 UTM zone helpers added to `landnav-geo`
  (`utm_forward_zone`, `utm_inverse_fixed_zone`); all current sheets are UTM.
