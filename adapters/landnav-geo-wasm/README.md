# landnav-geo-wasm

Thin C-ABI / WebAssembly adapter (`landnav-geo.wasm`) over the pure
[`landnav-geo`](../../packages/landnav-geo/README.md) package. Package manifest:
`caps: []`, `ffi: Ffi { symbols: ["lg_*"] }`; this adapter (together with
[`adapters/landnav-kit-wasm`](../landnav-kit-wasm/README.md) and the RustGIS plugin adapter)
is one of the only packages that declares FFI. It has no filesystem/stdio capability:
numbers and caller-owned byte buffers cross the ABI.

## Layout

| File | Contents |
|---|---|
| `package.blood` | Adapter package manifest (`name: "landnav-geo.wasm"`, path dep on `landnav-geo`) |
| `exports.blood` | 28 `@export("lg_*")` C-ABI functions: UTM/UPS forward/inverse, MGRS, DMS, convergence, G-M/mils, measure, datum/declination SVG and ABI version |
| `landnav_geo.js` | Zero-build JS glue (`window.LandnavGeoWasm` / CommonJS `create`) owning allocation, memory growth and UTF-8/struct decoding |
| `landnav_geo.wasm` | Committed `wasm32-unknown-unknown` build artifact (186,930 B, 0 imports, 28 `lg_*` exports) |

Build the committed module from the repository root:

```sh
blood build adapters/landnav-geo-wasm --target wasm32-unknown-unknown --emit cdylib \
  -o adapters/landnav-geo-wasm/landnav_geo.wasm
```

Parity (geodetic `4,050/4,050` checks, PROJ accuracy, `28/28` declination SVG) is driven by
[`tools/parity/`](../../tools/parity/README.md). The core package contains only pure `.blood`
modules and tests; see [`docs/GEODETIC.md`](../../docs/GEODETIC.md) for the public API.
