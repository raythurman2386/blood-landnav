# LandNav Studio

A native, pure-Blood desktop atelier for LandNav sheets: pick a place on the world
locator, watch a blood drop seed drainage, relief, UTM grid and declination, then
watch the cached field sheet ink in. No webview, no browser, no Rust UI runtime — the
window is the native `pkg/ui` toolkit over owned wgpu-native, driven by Blood app logic.

![LandNav Studio preview](docs/preview.jpg)

**Demo video:** [`docs/landnav-studio-demo.mp4`](docs/landnav-studio-demo.mp4) — a silent 17.5 s capture of the live native window: `CACHE` is switched off, Choctaw County builds on-demand from the blood drop through grid, ink and seal, then Badlands National Park is selected from the catalog and auto-builds on its own portrait sheet.

## Run it

From this directory:

```sh
./tools/run.sh
```

`run.sh` builds `./landnav-studio` on first use and opens a 1560×960 native window.
`ESC` quits. If a display is not available, render deterministic frames offscreen:

```sh
./tools/screenshot.sh artifacts/rapa-nui.png --site rapa_nui --at 6800
./tools/screenshot.sh artifacts/mid-build.png --site rapa_nui --at 3150
./tools/screenshot.sh artifacts/custom-pin.png --custom 38.5 -110.0 --at 6800
```

On this workstation the native UI headers/wgpu-native are not installed system-wide;
the checked-in scripts pick up the local sysroot wrapper at `/tmp/opencode/ui-cc` and
the pinned Blood toolchain at `/tmp/opencode/blood-toolchain` when present. With
Blood 0.0.26 on `PATH` plus system Clang and UI dev libraries, plain
`blood build landnav_studio.main -o landnav-studio` works without them.

## What you can do

- **Pick a location** — click the inset world map (Natural Earth 110m countries baked
  into the app, 177 country borders on a dark graticule with live catalog pins). A click
  near a pin snaps to that sheet; clicking open country drops an amber custom pin and
  starts a procedural field study. The nearest catalog sheet is offered as a one-click snap.
- **Search / browse** — type in the catalog search (matches title, region, country and
  slug) or scroll the 31-sheet index. Selecting starts the build automatically while
  `AUTO` is on.
- **Watch the build** — `BUILD SHEET` (or `REPLAY`) runs the 6.8-second blood
  cartography sequence in five strictly contiguous, non-overlapping steps. One step is
  active at a time, and its bar and percentage are exact elapsed-time fractions of that
  step's window:
  1. **Blood drop** (0.0–1.0 s) — the drop falls, bursts into pooled blood, shock rings,
     splatter streaks and ballistic droplets.
  2. **Hydrography** (1.0–2.4 s) — D8-style crimson reaches and tributaries draw on with
     partial-stroke tails.
  3. **Relief** (2.4–3.9 s) — nested index/intermediate contour loops and surveyed roads
     rise on the parchment sheet.
  4. **Grid + declination** (3.9–5.0 s) — the UTM grid draws, the neatline registers, and
     a true / grid / magnetic prong compass swings in using the sheet's stored
     convergence and declination.
  5. **Ink + proof** (5.0–6.8 s) — the real rendered sheet fades in under a red scanline,
     then a proof seal stamps home. The overall progress bar is elapsed / 6.8 s and the
     step log timestamps match the same windows.
- **Workbench modes (`1`–`4` or header pills)** — switch between:
  - **Atelier (`1`)**: 5-stage blood-cartography build sequence (driven directly by real
    `job_progress` while a live build is running), expandable live pipeline log, metadata
    grid, and `BUILD SHEET` / `REPLAY` / `AUTO` / `CACHE` controls.
  - **Analyze (`2`)**: real-time pure-Blood **Field Check** (MGRS 1 m reference, WGS 84
    DMS, UTM zone/E/N, grid convergence, G-M NATO mils for the sheet center or any clicked
    point on the sheet) plus one-click `landnav-kit` terrain (`hillshade`, `slope`, `aspect`,
    `tri`) and `viewshed` sandbox actions.
  - **Audit (`3`)**: instant pure-Blood **Geodetic Audit** (UTM center, grid convergence,
    G-M consistency, MGRS square) plus one-click `landnav-kit geo audit`, `verify`, and
    `provenance show`.
  - **Export (`4`)**: one-click `landnav-kit export science-pack | geolibre | field-pack`
    and `OPEN FOLDER` (writes only under the studio library, never `landnav-maps`).
- **Interactive sheet inspector** — scroll wheel or `+`/`-`/`0` zooms (`1.0×`–`3.5×`),
  left-drag pans when zoomed, and clicking anywhere on the sheet drops a tactical Field
  Check crosshair with live pure-Blood MGRS/DMS/convergence readout.
- **Persistent user library & click-to-build** — built sheets persist metadata in
  `$LANDNAV_STUDIO_LIBRARY/meta/*.txt`, reload automatically on launch, appear as emerald
  pins on the world locator, and can be filtered with `ALL | CAT | MY (N)`. Clicking open
  country on the world map shows live MGRS/convergence and a **BUILD SHEET HERE** button.
- **Pre-build options & cancelable pure-Blood pipeline** — configure `DETAIL/FULL/COUNTY`,
  `20 m / 40 m / 100 m / 40 ft`, `RELIEF OFF / 35`, and `BASE / +HYDRO / +TERRAIN /
  +VIEWSHED / +ALL` before clicking `BUILD`, cancel in-flight jobs (`CANCEL`), or retry
  failed builds (`RETRY`). `tools/location_build.py` runs **`landnav-kit`** first for
  `geo`, `prep`, `declination`, and `build` (no Rust `landnav` binary required), emitting
  `label_profile: "cartographic"` configs.
- **Keyboard shortcuts** — `↑`/`↓` step through sheets, `Enter` builds/replays, `1`–`4`
  switch modes, `+`/`-`/`0` zoom/reset, `Esc` quits.
- **Toggles** — `AUTO` controls replay-on-select. `CACHE ON` preloads the real sheet
  preview as soon as a location is selected. `CACHE OFF` defers the JPEG decode/upload
  until just before the ink stage (or immediately when the sheet is already finished),
  so the image still loads on time and fades in exactly like the cached path; previews
  are never hidden. Custom pins and missing previews fall back to procedural ink. The
  engine panel shows live log lines, stage progress, frame metadata, MGRS square, CRS
  and DEM source.

Default selection is **Choctaw County, Oklahoma** (the latest field build); the rest
of the catalog is the 30 non-prototype `landnav-maps` sheets, including the full
Devils Tower sheet and the Göbekli Tepe adventure overlay.

## Catalog and previews

`catalog.blood`, `world_data.blood` and `assets/previews/*.jpg` are generated assets:

```sh
LANDNAV_MAPS_ROOT=/path/to/landnav-maps \
LANDNAV_CHOCTAW_ROOT=/path/to/choctaw-county-map \
python3 tools/gen_assets.py
```

The generator reads the read-only `landnav-maps` area configs and X-post sheets plus
the Choctaw field build, writes catalog metadata and 900×1200 (or 1200×630 for the
wide Choctaw sheet) JPEG previews, bakes the 1264×712 Natural Earth 110m country map
(`assets/world_map.png`, public domain, from the checked-in
`tools/ne_110m_admin_0_countries.geojson`), and keeps simplified land outlines as a
vector fallback. The app itself never invokes Python: all runtime UI, state,
animation, image decode and asset loading are Blood.

The **Build sequence** is a deterministic native reenactment over those checked-in
previews (the cached-sheet showcase path). For a custom pin, the same sequence draws
procedural contours, drainage, grid and compass on parchment instead. Live shelling
out to the full `landnav prep/build` + `rustgis-cli` export pipeline is intentionally
left as the next backend hook; nothing in the UI claims a fresh render when it is
showing cached or procedural ink.

## Layout

| File | Role |
| --- | --- |
| `main.blood` | Entry point, CLI/headless options, persistent user library loader, job/cancel/kit-action runner, live/offscreen loops |
| `state.blood` | Studio model, modes, user library, sheet inspector, build options, messages, timeline, `ui.App` impl |
| `geo_field.blood` | Pure-Blood real-time WGS 84 UTM forward/inverse, MGRS 1 m, DMS, grid convergence, NATO mils, and sheet geodetic audit |
| `panels.blood` | Workbench right-hand panels for Analyze, Audit, and Export modes plus `landnav-kit` output console |
| `ui_draw.blood` | Declarative layout: header mode switcher, locator, tabs/catalog, interactive stage, build sequence, footer |
| `paint.blood` | Canvas painters: world locator, parchment map, blueprint grid, compass, blood FX and seal |
| `catalog.blood` / `world_data.blood` | Generated catalog and locator geometry |
| `assets/previews/` | Checked-in cached sheet previews |
| `assets/world_map.png` | Baked 1264×712 Natural Earth 110m country locator (transparent overlay pins drawn live) |
| `studio_tests.blood` | Model, timeline, formatting and preview-decode tests |
| `docs/landnav-studio-demo.mp4` | Captured live-app demo with `CACHE OFF` + auto-replay (1560×960, 30 fps, H.264) |
| `vendor/blood/` | Vendored Blood 0.0.26 UI/image/color/gpu/motion subset (MIT; see `vendor/blood/VENDORED.md`) |
| `tools/` | Build/run/screenshot/test wrappers, the asset generator, and `location_build.py` (geocode + clean config + full data/build/render pipeline) |

## Tests and checks

```sh
./tools/test.sh          # ten native model/geodesy/library/timeline/asset tests
./tools/build.sh         # blood build landnav_studio.main -o landnav-studio
```

Headless frame options:

```text
--site SLUG           start on a catalog slug (e.g. rapa_nui, stone_mountain)
--custom LAT LON      start on a custom field pin
--at MS               hold the build timeline at MS for a deterministic frame
--query TEXT          prefill the catalog search
--no-cache            force procedural ink instead of cached preview JPEGs
--headless-render PNG offscreen native wgpu frame (the shell saves PNG on close)
```

The root `blood-landnav` workspace and all core `landnav-*` packages are untouched
and remain `caps: []`. This app is its own standalone workspace with its own
`package.lock` (zero external package fetches), so its UI/FFI dependencies never
enter the core workspace or CI.
