# landnav-kit-wasm

Thin C-ABI / WebAssembly adapter over the pure kernels `landnav-raster`, `landnav-terrain`,
`landnav-viewshed` and `landnav-geo` metadata helpers. Package manifest: `caps: []`,
`ffi: Ffi { symbols: ["lk_*"] }`. This package (together with `adapters/landnav-geo-wasm` and the RustGIS plugin adapter)
is one of the only FFI packages in the workspace; the core packages remain `caps: []`
and FFI-free. It has no filesystem/stdio capability: TIFF bytes go in and GeoTIFF bytes
come out in caller-owned memory.

## Exports (`exports.blood`)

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

- `lk_terrain` modes: `0` hillshade, `1` slope, `2` aspect, `3` TRI, `4` TPI, `5` roughness.
- `flags`: bit 0 compute edges (hillshade/slope/aspect/TRI), bit 1 slope percent, bit 2 aspect
  trigonometric, bit 3 aspect zero-for-flat, bit 4 ZevenbergenThorne gradient, bit 5 TRI
  Wilson, bit 6 hillshade combined.
- `scale = 0` derives horizontal scale automatically: WGS 84 ellipsoid at centre latitude for
  geographic EPSG 4000..4999, 1 for projected rasters.
- `lk_viewshed` is NORMAL mode only; world observer coordinates; when `md > 0` it reproduces
  terrio's maximum-distance crop rectangle and shifted geotransform.
- Status codes: `-1` invalid input TIFF/raster, `-2` output buffer too small, `-3` bad
  mode/flags/options, `-4` unsupported CRS or rotated/south-up geometry, `-5` computation
  failed. Success returns the output byte count.
- Outputs preserve input CRS/geotransform and use terrio nodata conventions (hillshade Byte
  nodata 0; slope/TRI/TPI/roughness/Aspect Float32 nodata -9999, except Aspect zero-for-flat
  has no nodata; viewshed Byte no nodata) and are **uncompressed** classic GeoTIFFs so the
  offline browser demo can render them without inflate code.

The committed `demo/landnav_kit.wasm` is **307,097 bytes**, **0 imports**, exports
`memory`, `__wasm_call_ctors`, `blood_alloc`, `blood_free`, `__blood_last_trap_ptr`, and the
10 `lk_*` functions above. (`adapters/landnav-geo-wasm` separately exports 28 `lg_*` geodetic functions; see
[`docs/GEODETIC.md`](../../docs/GEODETIC.md).)

## Build

```sh
export PATH=/tmp/opencode/blood-toolchain:/tmp/opencode/clang-root/bin:$PATH
export LD_LIBRARY_PATH=/tmp/opencode/clang-root/usr/lib64
export BLOOD_CC=/tmp/opencode/clang-root/bin/clang
export HOME=/tmp/opencode/blood-home

blood build adapters/landnav-kit-wasm --target wasm32-unknown-unknown --emit cdylib \
  -o demo/landnav_kit.wasm
```

The JS glue is [`demo/landnav_kit.js`](../../demo/landnav_kit.js) (classic script exposing
`window.LandnavKitWasm.create`); see [`demo/README.md`](../../demo/README.md) for the JS API
and the offline demo.

## Tests and parity

- `landnav_kit_wasm_tests.blood` (4 tests): ABI version/info, terrain metadata/nodata output
  conventions, zero-for-flat nodata removal + status codes, viewshed crop/visibility.
- `node demo/smoke.js --strict` loads the committed module, verifies glue behavior and
  generates all **45/45** terrio parity outputs with strict comparison. Both the native CLI
  and this WASM adapter pass 45/45.

## Limitations

- Only terrain/viewshed/info exports are in this adapter; geodetic math is in `adapters/landnav-geo-wasm/`
  (`landnav_geo.wasm`, 28 `lg_*` exports), and build/vector/OSM/hydro/verify are native-host
  only (no WASM exports yet).
- Input parsing is classic single-band GeoTIFF through `landnav-raster`; output is always
  uncompressed classic GeoTIFF. BigTIFF/multi-band/compressed output is not available.
- `lk_viewshed` is NORMAL single-observer only (not DEM/GROUND/ACCUM) and rejects geographic,
  rotated or south-up rasters with `-4`.
- `lk_terrain` arithmetic is the GDAL 3.12 kernel; `--kernel-version 3.13` is not exposed.

```sh
blood test .               # workspace: 294 tests (this package: 4)
blood lint landnav-kit-wasm
```
