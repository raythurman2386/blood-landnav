# LandNav Studio

A native, pure-Blood desktop atelier for LandNav sheets: pick a place on the world
locator, watch a blood drop seed drainage, relief, UTM grid and declination, then
watch the cached field sheet ink in. No webview, no browser, no Rust UI runtime — the
window is the native `pkg/ui` toolkit over owned wgpu-native, driven by Blood app logic.

![LandNav Studio preview](docs/preview.jpg)

**Demo video:** [`docs/landnav-studio-demo.mp4`](docs/landnav-studio-demo.mp4) — a silent 16.5 s capture of the live native window: Choctaw County builds from the blood drop through grid, ink and seal, then Badlands National Park is selected from the catalog and auto-builds on its own portrait sheet.

## Run it

From this directory:

```sh
./tools/run.sh
```

`run.sh` builds `./landnav-studio` on first use and opens a 1560×960 native window.
`ESC` quits. If a display is not available, render deterministic frames offscreen:

```sh
./tools/screenshot.sh artifacts/rapa-nui.png --site rapa_nui --at 6200
./tools/screenshot.sh artifacts/mid-build.png --site rapa_nui --at 2900
./tools/screenshot.sh artifacts/custom-pin.png --custom 38.5 -110.0 --at 6200
```

On this workstation the native UI headers/wgpu-native are not installed system-wide;
the checked-in scripts pick up the local sysroot wrapper at `/tmp/opencode/ui-cc` and
the pinned Blood toolchain at `/tmp/opencode/blood-toolchain` when present. With
Blood 0.0.19 on `PATH` plus system Clang and UI dev libraries, plain
`blood build landnav_studio.main -o landnav-studio` works without them.

## What you can do

- **Pick a location** — click the world locator. A click near a catalog pin snaps to
  that sheet; clicking open country drops an amber custom pin and starts a procedural
  field study. The nearest catalog sheet is offered as a one-click snap.
- **Search / browse** — type in the catalog search (matches title, region, country and
  slug) or scroll the 31-sheet index. Selecting starts the build automatically while
  `AUTO` is on.
- **Watch the build** — `BUILD SHEET` (or `REPLAY`) runs the six-second blood
  cartography sequence:
  1. **Blood drop** (0.0 s) — the drop falls, bursts into pooled blood, shock rings,
     splatter streaks and ballistic droplets.
  2. **Hydrography** (0.7 s) — D8-style crimson reaches and tributaries draw on with
     partial-stroke tails.
  3. **Relief** (2.0 s) — nine nested index/intermediate contour loops rise on the
     parchment sheet.
  4. **Grid + declination** (3.5 s) — the UTM grid draws, the neatline registers, and
     a true / grid / magnetic prong compass swings in using the sheet's stored
     convergence and declination.
  5. **Ink + proof** (4.6 s) — the cached rendered sheet fades in under a red scanline,
     then a proof seal stamps home.
- **Toggles** — `AUTO` controls replay-on-select; `CACHE` switches between the real
  cached sheet and the procedural ink field study. The engine panel shows live log
  lines, stage progress, frame metadata, MGRS square, CRS and DEM source.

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
wide Choctaw sheet) JPEG previews, and simplifies Natural Earth 110m land outlines
(public domain) for the locator. The app itself never invokes Python: all runtime UI,
state, animation, image decode and asset loading are Blood.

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
| `studio_tests.blood` | Model, timeline, formatting and preview-decode tests |
| `docs/landnav-studio-demo.mp4` | Captured live-app demo (1560×960, 30 fps, H.264) |
| `vendor/blood/` | Vendored Blood 0.0.19 UI/image subset (MIT; see `vendor/blood/VENDORED.md`) |
| `tools/` | Build/run/screenshot/test wrappers and the asset generator |

## Tests and checks

```sh
./tools/test.sh          # six native model/timeline/asset tests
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
