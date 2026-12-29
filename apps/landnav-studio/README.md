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
- **Search a new location** — the `SEARCH A NEW LOCATION` field accepts a place
  name/address/landmark (OpenStreetMap Nominatim, closest relevance match) or a
  coordinate pair such as `36.15, -95.99`. `BUILD` launches the real pipeline in the
  background: geocode → half-km-aligned UTM detail-sheet plan → clean area config →
  `landnav prep` (cached DEM + OSM API + vector layers + contours) → DEM-range index
  contour levels → declination prongs → `landnav build` (RustGIS project) →
  `rustgis-cli` 250 DPI PNG export → 900×1200 preview JPEG. The small bar under the
  search box tracks this **data pipeline** by real phase progress; when it finishes,
  the new sheet is selected and the right-hand **BUILD SEQUENCE** bars replay the same
  6.8-second blood-cartography sequence as a catalog sheet. Library files live under
  `$LANDNAV_STUDIO_LIBRARY` or `~/.local/share/landnav-studio/library`
  (`areas/`, `data/`, `projects/`, `maps/`, `previews/`, `status/`); the canonical
  `landnav-maps` checkout is read-only and never modified. Network access is required
  for geocoding, DEM tiles and OSM data; failures appear in the status line and log.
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
| `main.blood` | Entry point, CLI/headless options, preview JPEG decode/upload, live and offscreen loops |
| `state.blood` | Studio model, messages, selection/pin/search logic, formatters, timeline, `ui.App` impl |
| `ui_draw.blood` | Declarative layout: header, locator, catalog, stage stack, build sequence, engine log, footer |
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
./tools/test.sh          # eight native model/timeline/cache/asset/new-sheet tests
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
