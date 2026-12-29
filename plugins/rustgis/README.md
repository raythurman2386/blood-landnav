# Blood LandNav — pure-Blood RustGIS WASM plugin

`plugins/rustgis/` is a RustGIS plugin (ABI 1) written in **pure Blood** on top of the
LandNav Field Kit packages. The core (`landnav-geo`, `landnav-raster`, `landnav-terrain`,
`landnav-vector`, `landnav-build`) remains `caps: []`; this package is only the tiny
`ffi: Ffi { symbols: [...] }` WASM adapter plus a deterministic post-link import rewriter.

The plugin adds:

- **Field Check** command (`plugin:blood-landnav/field-check`): reads `host.view` and
  `host.layers`, reports the map center in DMS, MGRS and UTM with grid convergence, plus
  layer/feature counts, and notifies the status bar.
- **Terrain Inspect** tool: takes a GeoTIFF file parameter (`files` permission), parses it
  with `landnav-raster`, reports elevation statistics/CRS/vertical metadata as a report table,
  and drops a center point layer on the map.
- **Terrain Contours** tool: traces contours with `landnav-vector.contour_raster` and returns
  a WGS 84 GeoJSON line layer (`EPSG:4326`/`4269`/UTM 326xx/327xx input; coordinates are
  transformed to lon/lat) plus a contour report table.
- **Terrain Metric** tool: computes hillshade, slope, aspect, TRI, TPI or roughness with
  `landnav-terrain`, using the same geographic-degree→metre horizontal scale derivation as
  `landnav-kit`, and returns a statistics table plus up to 500 sampled point features.
- No hydrology/bloodsheds tools are included in this plugin.

## Architecture

```text
pure Blood packages in ../../packages/ (caps: [], no I/O):
  landnav-geo, landnav-raster, landnav-terrain, landnav-vector, landnav-build
        ↓
plugins/rustgis/ (FFI adapter only):
  package.blood   extern service Host/Alloc + Ffi symbols
  host.blood      RustGIS ABI: rustgis_alloc / rustgis_call, JSON request/reply, host.call/result
  tools.blood     command + tool handlers on the pure packages
        ↓
blood build plugins/rustgis --target wasm32-unknown-unknown --emit cdylib (BLOOD_CPU=-mno-simd128)
        ↓
scripts/patch_imports.py: env.host_call → rustgis.call, env.host_result → rustgis.result
        ↓
dist/blood-landnav/ + dist/blood-landnav-0.1.0.rgplugin
```

The post-link rewriter is needed because Blood 0.0.26 currently emits undefined `extern
service` imports in module `env`; RustGIS provides only `rustgis.call`, `rustgis.result` and
`rustgis.log`. The raw module also contains SIMD unless built with `BLOOD_CPU=-mno-simd128`,
so `scripts/package.py` sets that environment variable for RustGIS's wasmtime host.

## Build, package and verify

Requirements: Blood 0.0.26 on `PATH` (with the pinned local toolchain setup from the parent
repo's `AGENTS.md`), Python 3.11+, and the official `rustgis-cli` (verified against RustGIS
**0.11.0**).

```sh
cd /mnt/development/blood-landnav

# from repo root (the package is a workspace member)
python3 plugins/rustgis/scripts/package.py \
  --registry-build /home/raymondthurman/.cargo/git/checkouts/rustgis-plugins-*/efd5d07/scripts/build.py

# run all smoke checks against official rustgis-cli 0.11.0
python3 plugins/rustgis/scripts/smoke.py --strict
```

`scripts/package.py`:
- builds with `BLOOD_CPU=-mno-simd128`;
- rewrites imports deterministically to only `rustgis.call` and `rustgis.result`;
- validates manifest, required exports (`memory`, `rustgis_alloc`, `rustgis_call`), allowed
  imports and package layout (and optionally the official registry's `scripts/build.py`);
- writes `dist/blood-landnav/` (unpacked plugin folder), deterministic
  `dist/blood-landnav-0.1.0.rgplugin`, and `dist/blood-landnav.json`.

## Verified results

Recorded on this machine with official `rustgis-cli` / desktop **0.11.0**:

- Module: raw Blood WASM built from the pure core, **0.65 MB**, imports only
  `rustgis.call` + `rustgis.result`, exports `memory`, `rustgis_alloc`, `rustgis_call`
  (plus Blood runtime exports `blood_alloc`, `blood_free`, `__wasm_call_ctors`,
  `__blood_last_trap_ptr`).
- Official registry `scripts/build.py` manifest/module checks: **passed**.
- `scripts/smoke.py --strict`: **15/15 passed**:
  - plugin loads and `field-check` works on the built-in World Atlas `--sample`
    (`18°00′00.0″N 10°00′00.0″E`, MGRS `32QPE0586690471`, 4 layers);
  - `field-check` on the read-only official `landnav-maps` project
    `projects/stone_mountain_landnav.rgis`: 12 layers (1 raster, 11 vector, 3919 features),
    center MGRS `16SGC6451944487`, UTM 16N `764519.7 E 3744488.0 N`, grid convergence
    `1.5919°`;
  - terrain tools on the committed LandNav GeoTIFF fixture
    `tools/terrio-parity/fixtures/inputs/stone_mountain_64x64_float32.tif`:
    - inspect: 64×64, 4096 valid, elevation 267.668–512.924 m, mean 429.764 m;
    - contours at 25 m: 16 line features (WGS 84 GeoJSON);
    - metric modes: hillshade, slope, aspect, TRI, TPI, roughness all pass;
  - `terrain-inspect` on the real official DEM
    `landnav-maps/data/stone_mountain/dem_wgs84.tif`: 1546×1458, 2,254,068 valid,
    elevation 219.063–512.924 m, mean 285.787 m (in-module time ~7.8 s);
  - packaged `blood-landnav-0.1.0.rgplugin` installs with
    `rustgis-cli plugins install` and runs from the installed folder;
  - unknown command and malformed GeoTIFF inputs fail cleanly (the plugin returns
    `{"error": "..."}` in RustGIS's standard envelope).

## Permissions and sandbox

- `permissions: ["files"]` only: needed for the `file` tool parameters. No `edit`, no
  `network`, no process/SQL runtime.
- `field-check` uses only read-only `host.view` / `host.layers` and `host.notify`; tools do
  not call host commands, they only return layers/tables/messages.
- Inputs are limited to 6,000,000 cells per tool call (protects the 512 MB WASM memory);
  supported raster input is the classic single-band GeoTIFF subset of `landnav-raster`.

## Limitations

- No hydrology/bloodsheds, viewshed or raster-layer creation yet; results are GeoJSON
  layers/tables/messages (RustGIS currently has no general raster output from sandbox tools).
- Contours/metrics sample output is limited to WGS 84/NAD83 geographic or UTM 326xx/327xx
  rasters; other CRSs return an explicit error instead of guessing.
- The plugin is built from the sibling parent repository's pure packages (workspace member);
  it is not a standalone vendored repo.
- Raster writes/COG streaming, panels, ribbon tabs and translations are not implemented in
  this first plugin.
