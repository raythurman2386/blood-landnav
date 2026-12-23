# LandNav Field Kit — offline WebAssembly demo

Part of the [LandNav Field Kit documentation](../docs/README.md); kit adapter details in
[`packages/landnav-kit-wasm/README.md`](../packages/landnav-kit-wasm/README.md).

A zero-build, fully offline browser demo of the pure-Blood LandNav field kernel
(`landnav-raster`, `landnav-terrain`, `landnav-viewshed`, `landnav-geo`) running as a
freestanding `wasm32-unknown-unknown` module (`landnav_kit.wasm`, **0 imports**).

## Run the demo

From this `demo/` directory:

```sh
python3 -m http.server 8000
# open http://localhost:8000/
```

- No CDN, no external fonts/scripts/images, no build step, no network requests beyond the
  local files served from this directory (`landnav_kit.wasm`, `samples/*.tif`).
- Load a `.tif` by dropping it on the page, clicking **Browse .tif**, or using either bundled
  offline sample:
  - **Stone Mountain** — EPSG:4326, Float32, 64×64 geographic DEM;
  - **UTM obstacle** — EPSG:32617, Int16, 32×32 projected DEM with a wall/pass and hill.
- Pick a tool (**Hillshade, Slope, Aspect, TRI, TPI, Roughness, Viewshed**). Selecting a tool
  runs it immediately with the current options; tweak options and press **Run analysis** to
  re-run. Results render on the canvas with a color ramp/legend, metadata, compute ms, output
  size, and a **Download GeoTIFF** button.
- For the geographic sample, **Viewshed** is disabled with an explanation (viewshed requires
  a projected, north-up DEM in metres). Terrain tools derive the geographic horizontal scale
  from WGS 84 and the raster centre latitude, matching terrio/GDAL.
- The projected sample's viewshed observer defaults to the fixture observer
  `(500045, 4000155, oz=2, tz=0, md=0)`. Other projected DEMs default to the raster centre.
- Convenience deep link: `?sample=utm_obstacle_32x32_int16&tool=viewshed` or
  `?sample=stone_mountain_64x64_float32&tool=hillshade` loads and runs immediately.
- If you open `index.html` via `file://`, browsers block fetching the WASM; the page shows a
  message with the local-server hint instead.

## Files

| File | Purpose |
|---|---|
| `index.html`, `style.css`, `app.js` | Offline demo UI (classic scripts, no dependencies). |
| `landnav_kit.js` | Classic-script WASM glue (`window.LandnavKitWasm.create`) + pure-JS classic-TIFF metadata parser and uncompressed raster decoder used to render results. |
| `landnav_kit.wasm` | Built adapter artifact (`landnav-kit-wasm` package, 341,599 bytes, 0 imports, 10 `lk_*` exports). |
| `samples/` | Copies of the two real/synthetic fixture inputs for offline use. |
| `smoke.js` | Node smoke + terrio-parity runner. |

## JS API (`demo/landnav_kit.js`)

```js
const kit = await LandnavKitWasm.create('landnav_kit.wasm'); // URL/string, Response, ArrayBuffer, typed array, Promise

const meta = kit.info(tiffBytes);                             // calls lk_info; JSON metadata object

const hill = kit.hillshade(tiffBytes, {
  azimuth: 315, altitude: 45, zFactor: 1, scale: 0,           // scale 0 = derive from CRS (terrio/GDAL rule)
  computeEdges: false, combined: false, alg: 'Horn'            // or 'ZevenbergenThorne'
});
const slope = kit.slope(tiffBytes, { percent: false, computeEdges: false, scale: 0, alg: 'Horn' });
const aspect = kit.aspect(tiffBytes, { zeroForFlat: false, trigonometric: false, computeEdges: false, alg: 'Horn' });
const tri = kit.tri(tiffBytes, { alg: 'Riley', computeEdges: false }); // or 'Wilson'
const tpi = kit.tpi(tiffBytes, { radius: 1 });
const rough = kit.roughness(tiffBytes);
const vs = kit.viewshed(tiffBytes, {
  ox: 500045, oy: 4000155, oz: 2, tz: 0, md: 0                   // world coords, m heights, max distance (0 = unlimited)
});
// Each returns an independent Uint8Array containing an uncompressed classic GeoTIFF.

const tiff = kit.decodeTiff(outBytes); // { metadata, values: Float64Array } for uncompressed outputs
const rawMeta = kit.parseTiff(inBytes); // metadata only; works for compressed classic inputs too
kit.terrain(tiffBytes, { mode: 0, /* + hillshade options */ }); // generic lk_terrain wrapper
kit.abiVersion();                      // numeric ABI version
kit.destroy();
```

The created object also exposes `exports` (raw WASM exports) and `statusMessages`.

All error paths throw/reject `LandnavKitError` with `.status` matching the WASM status codes:
`-1` invalid input, `-2` output buffer too small, `-3` bad options, `-4` unsupported CRS or
raster geometry, `-5` computation failure. The glue copies input bytes into `blood_alloc`
scratch, allocates an output buffer estimated from the TIFF header, retries with a doubled
buffer on `-2`, and always frees both allocations.

## Exports and WASM ABI (`packages/landnav-kit-wasm/exports.blood`)

`@export` C-ABI functions (slices are `(ptr, len)` pairs from JS):

```text
lk_abi_version() -> u32
lk_terrain(input, mode, flags, az, alt, z_factor, scale, radius, out) -> i32
lk_hillshade(input, az, alt, z_factor, scale, flags, out) -> i32
lk_slope(input, scale, flags, out) -> i32
lk_aspect(input, flags, out) -> i32
lk_tri(input, flags, out) -> i32
lk_tpi(input, radius, out) -> i32
lk_roughness(input, out) -> i32
lk_viewshed(input, ox, oy, oz, tz, md, out) -> i32
lk_info(input, out) -> i32
```

Terrain `mode`: `0 hillshade, 1 slope, 2 aspect, 3 TRI, 4 TPI, 5 roughness`.
`flags`: bit 0 compute edges (hillshade/slope/aspect/TRI), bit 1 slope percent, bit 2 aspect
trigonometric, bit 3 aspect zero-for-flat, bit 4 ZevenbergenThorne gradient, bit 5 TRI Wilson,
bit 6 hillshade combined. `scale = 0` derives horizontal scale automatically (WGS 84 at centre
latitude for geographic EPSG 4000..4999; 1 for projected). Outputs preserve input CRS and
geotransform, use terrio nodata/type conventions (hillshade Byte nodata 0; slope/TRI/TPI/
roughness/Aspect Float32 nodata -9999 except Aspect zero-for-flat with no nodata; viewshed
Byte no nodata), and are written as uncompressed classic GeoTIFFs so the browser can render
them without inflate code.

`lk_viewshed` is NORMAL mode only. When `md > 0`, it reproduces terrio's maximum-distance
output crop rectangle and shifted geotransform; pixels outside the radius are 0. Geographic/
unknown CRS and rotated or south-up transforms return `-4`. Numeric nodata elevations are
treated as ordinary elevations, matching GDAL/terrio viewshed.

## Build the WASM from Blood

Requirements: Blood 0.0.19 and the environment in the repo README/AGENTS:

```sh
export PATH=/tmp/opencode/blood-toolchain:/tmp/opencode/clang-root/bin:$PATH
export LD_LIBRARY_PATH=/tmp/opencode/clang-root/usr/lib64
export BLOOD_CC=/tmp/opencode/clang-root/bin/clang
export HOME=/tmp/opencode/blood-home

cd /mnt/development/blood-landnav
blood build packages/landnav-kit-wasm --target wasm32-unknown-unknown --emit cdylib -o demo/landnav_kit.wasm
```

Blood 0.0.19 resolves path dependencies only between workspace members. The root
`workspace.blood` lists the geo/wasm members, `bench/native`, and all `packages/*`
members (`landnav-raster`, `landnav-terrain`, `landnav-viewshed`, `landnav-build`,
`landnav-vector`, `landnav-osm`, `landnav-hydro`, `landnav-analysis`, `landnav-kit`,
`landnav-kit-wasm`, `landnav-verify`), so the build command above works directly from the
repository root.

## Smoke + terrio parity

```sh
cd /mnt/development/blood-landnav
node demo/smoke.js                  # 45 fixture outputs + compare.py report (exit 0 unless crash)
node demo/smoke.js --strict         # exit 1 on any compare.py mismatch
node demo/smoke.js --out /tmp/out   # write outputs elsewhere
```

The script loads `demo/landnav_kit.wasm` through `demo/landnav_kit.js`, verifies the glue's
`info`/`parseTiff`, invalid-input (`-1`), output-too-small (`-2`) handling, then generates all
45 terrio-parity fixture outputs into `/tmp/opencode/landnav-kit-smoke` and compares them with
`tools/terrio-parity/compare.py`.

Current result: **45/45 cases pass** (strict mode exits 0). All terrain metrics, viewshed
fixtures including `--md 120` cropping, and the Float32 aspect path (`aspect_f32`) match terrio
0.15.0 within the documented tolerances (aspect fixtures are bit-identical).
