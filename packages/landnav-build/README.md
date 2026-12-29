# landnav-build

Part of the [LandNav Field Kit documentation](../../docs/README.md); full subsystem page in
[`docs/BUILD_COMMANDS.md`](../../docs/BUILD_COMMANDS.md).

Pure-Blood (`caps: []`) port of the `landnav-maps` build command-stream:

- ordered JSON value with Python-compatible `json.dumps` (`ensure_ascii=True`),
  `repr`/`str`, truthiness, `int` vs `float` preservation and `py_float_str`
- `config.rs`: `extends` resolution, `deep_merge`, slug validation, all validation
  checks, `data_dir`/`asset_path` helpers and prep option validators
- `defaults.rs`: style/label/grid/relief/brand tables (shared `classic`/`cartographic`
  label profiles, Peaks outline), detail/full geometry, the
  Blood-only county geometry (`frame_size_km`, `scale`) and optional sidebar geometry
- optional `relief.transparency` (0–100, default 100 = no hillshade; Blood extension so a
  personal/custom sheet can render the existing `shadedRelief` hillshade; standard
  `landnav-maps` configs omit it and parity fixtures stay at 100)
- `cartography.rs`: `page_from_utm`, `py_round2`, UTM fixed-zone transform via
  `landnav-geo`, halo text, grid ladder, graticule ticks and corner labels
- `build.rs`: `emit_project`, `emit_layout`, sidebar panel/sections,
  `normalize_commands` (`<DATA>`, `<SCRIPTS>`, `<PROJECT>`), label profile selection,
  class-scoped labels (`label_classes`), style keys (`font`, `spacing`, etc.), and optional
  label placement pass-through (`removeDuplicates`, `weight`, `clearance`, `overrun`,
  `minSize`, `lineOffset`) for per-area density tuning

No filesystem, network or FFI capability: `landnav-kit` reads area configs,
`dem_source.json` and directory names, then calls this package with `BuildContext`.

## API

```blood
let cfg = landnav_build.load(slug, areas, areas_dir)?
let ctx = landnav_build.BuildContext { root, slug, data_dir, scripts_dir,
    scripts_names, data_names, dem_source_text, project_path }
let cmds: Vec<str> = landnav_build.build_stream(slug, cfg, ctx)?
```

`build_stream` returns normalized fixture-style command lines; `build_commands`
returns the raw stream with absolute paths; `normalize_commands` converts raw to
normalized.

## Limitations

- `.rgis` project saving/portabilize is not in this pure package: `landnav-kit` non-dry-run
  `build` invokes `rustgis-cli` and portabilizes the saved project via `landnav-verify`;
  `--dry-run` remains the fixture/parity path.
- CRS handling in the graticule helpers is WGS 84 UTM (`EPSG:326zz`/`EPSG:327zz`),
  matching all current `landnav-maps` sheets; no UPS/generic CRS in the pure port.
- `--data-dir` overrides are passed through as supplied (no host path canonicalize).
- `sheet_profile: "county"` is a Blood extension: it requires `frame_size_km`
  `[width_km, height_km]` and derives the page, frame, collar and page orientation from
  `scale`. Canonical `landnav-maps` Python/Rust validation currently accepts only
  `detail`/`full`, so county configs are not portable to those pipelines. The county
  planner/validator lives in [`tools/county-map/`](../../tools/county-map/README.md).

## Tests and parity

`landnav_build_tests.blood` (12 tests) pins Python/JSON formatting, defaults/geometry
(including detail/full/county page/frame derivation, `Peaks` dark outline, and
`classic`/`cartographic` shared label profiles), config validation (including
`label_profile`/`label_classes`), DEM family, cartography math and normalization.

Fixture parity (36/36 byte-exact; all 40 configs match the official binary):

```sh
blood build landnav_kit.main -o /tmp/opencode/bin/landnav-kit
python3 tools/parity/build_commands.py --kit /tmp/opencode/bin/landnav-kit \
  --root /mnt/development/landnav-maps --all-configs
```
