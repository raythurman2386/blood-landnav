# Proposed additive viewer integration (not applied yet)

Status: **plan only**. No file under `/mnt/development/landnav-maps` has been modified. This
proposal follows the constraints: additive, no build step, fully local/offline, existing viewer
behavior preserved if WASM fails to load. Part of the
[LandNav Field Kit documentation](README.md).

## Assets to copy (2 new files)

- `landnav-maps/web/js/landnav_geo.js` <- copy of `adapters/landnav-geo-wasm/landnav_geo.js` (classic script;
  exposes `window.LandnavGeoWasm.create(...)`).
- `landnav-maps/web/js/landnav_geo.wasm` <- build artifact from
  `blood build adapters/landnav-geo-wasm --target wasm32-unknown-unknown --emit cdylib -o adapters/landnav-geo-wasm/landnav_geo.wasm`
  (current build: 208,488 bytes, 28 `lg_*` exports, zero imports; the ABI and JS bridge are
  unchanged from the original 114,620-byte spike module).

Why `web/js/`: `scripts/export_web.py copy_viewer_assets()` copies `web/css`, `web/js` and
`web/vendor` trees verbatim into `<bundle>/assets/...`, so no exporter change is required.
The WASM fetch path is relative to the page (`assets/js/landnav_geo.wasm` in `index.html`;
`../assets/js/landnav_geo.wasm` in `storymap/index.html`) and works with static hosting or
`python3 -m http.server`.

## Minimal viewer patch (proposal)

1. `web/index.html`: add one classic script after `map-core.js` and before `viewer.js`:
   ```html
   <script src="assets/js/landnav_geo.js"></script>
   ```
   Optionally add an additive `<section class="panel-section field-check" id="field-check">`
   in the sidebar (click-point report: UTM zone/easting/northing, MGRS square + 1 m reference,
   DMS pair, grid convergence and G-M text/mils from manifest notes) and toolbar/marker styles
   in `web/css/viewer.css`. Existing IDs/markup stay untouched.
2. `web/js/viewer.js`:
   - In `boot()`, after loading manifest, feature-detect
     `window.LandnavGeoWasm` and `WebAssembly`; call
     `geo = await LandnavGeoWasm.create(new URL('assets/js/landnav_geo.wasm', global.location.href).href)`.
     On any failure set `geo = null` and keep existing behavior (no toast needed; console.warn
     only).
   - Add a helper `projectPoint(lngLat)` using `geo.utmForward(lat, lon)` and
     `geo.mgrsAt(lat, lon, 5)` when `geo` is present, otherwise current `map-core` JS helpers.
   - `updateStatus`: when `geo` is loaded, use `geo.formatDmsPair(lon, lat)` for
     `#status-lonlat` (same string as today) and add MGRS in the tooltip/status:
     e.g. `UTM 17N 271,500E 4,193,500N · MGRS 17SKB7150093499`. Keep the current UTM string
     as fallback.
   - `map.on('click')`: when not measuring and `geo` is loaded, update the Field Check panel
     with UTM, MGRS (square + 5-digit), DMS, convergence and the sheet's G-M text/mils
     (`geo.gridConvergence`, `geo.formatGmText`, `geo.gmMils`).
   - `measureSummary()`: when `geo` is loaded use `geo.haversineMeters`, `geo.initialBearingDeg`
     and `geo.polygonAreaM2` (points already `[lon, lat]`), else current `core.*` calls. Values
     match to <1e-4 m / 1e-7 deg / 1e-3 m² (parity harness), so displayed numbers stay the same.
   - Keep `app` fields/`__landnavViewer` contract unchanged; optionally expose
     `app.geo = geo` and `app.fieldCheck` for tests.
3. `web/story.html` / `web/js/story.js`: leave untouched in the first integration (story map
   has no click-point/status panel).
4. Tests: extend `tests/test_web_export.py` `test_web_source_tree_is_buildless_and_pinned` and
   `test_required_files_and_html_wiring` to assert `js/landnav_geo.js`,
   `js/landnav_geo.wasm` and the script tag are present; add a Node smoke check (optional,
   mirrors `tools/parity/run_parity.js`) or Playwright click check.
5. Rebuild/verify only after approval:
   `python3 scripts/export_web.py <slug>` for the demo/bundles, then existing web tests.
   Published bundles/storefront artifacts are not touched by this blood-landnav work.

## Offline guarantee

`landnav_geo.js` is a classic script with no external URLs; `landnav_geo.wasm` is self-contained
(zero imports, zero network); the WASM is loaded only from the bundle's own `assets/js/`
directory. No new remote requests are introduced.

## Approval checklist

- [ ] Approve copying the two assets into `landnav-maps/web/js/`
- [ ] Approve the `index.html` script tag/sidebar panel markup and `viewer.js` edit
- [ ] Approve adding the web export test assertions
- [ ] Decide whether to commit the built `adapters/landnav-geo-wasm/landnav_geo.wasm` in `blood-landnav` and/or
      `landnav-maps` or rebuild it in CI/packaging
