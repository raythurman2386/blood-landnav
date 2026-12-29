# WASM feasibility spike (recorded on Blood 0.0.19; project toolchain now 0.0.26)

Part of the [LandNav Field Kit documentation](README.md). This page records the original
feasibility spike; current artifact sizes and API details are in
[`../README.md`](../README.md), [`GEODETIC.md`](GEODETIC.md),
[`../adapters/landnav-geo-wasm/README.md`](../adapters/landnav-geo-wasm/README.md) and
[`../adapters/landnav-kit-wasm/README.md`](../adapters/landnav-kit-wasm/README.md).

Environment used (historical spike; all commands from `/tmp/opencode/landnav-spike`):

```sh
export PATH=/tmp/opencode/blood-toolchain:/tmp/opencode/clang-root/bin:$PATH
export LD_LIBRARY_PATH=/tmp/opencode/clang-root/usr/lib64
export BLOOD_CC=/tmp/opencode/clang-root/bin/clang
export HOME=/tmp/opencode/blood-home
blood --version   # blood 0.0.19 (#5e13f0cd, store vintage #c0ae8ad1)
```

## Findings

1. **`f64` math works** natively and in `wasm32-unknown-unknown`: `std.f64.sin/cos/tan/asin/atan2/
   sqrt/hypot/floor/round/round_ties_even`, `ln/exp/sinh/cosh/pow`, and pure fixed-point float
   formatting (`push_f64`, `fmt_f64_fixed`) all compile and run identically in both targets.
   `std.f64.sin` is a pure-Blood implementation (no libm import), so the WASM module has no
   imports.
2. **`caps: []` + `@export` needs an `ffi` manifest row.** Blood refused to build/test a
   package that names an exported C symbol without declaring it (`a package that names C symbol
   lg_sin_deg must declare the ffi it writes: ffi: Ffi { symbols: ["lg_sin_deg"] }`). The
   declaration does not add capabilities, but to keep the core genuinely FFI-free the repo uses
   a separate `adapters/landnav-geo-wasm` package (`landnav-geo.wasm`) with
   `ffi: Ffi { symbols: ["lg_*"] }` that depends on the pure core; the core
   `packages/landnav-geo` package has `caps: []`, no `ffi`, no `@export`.
3. **Package naming.** `name: "landnav-geo"` is accepted by `blood check` / `blood lint` /
   `blood build`; the Blood namespace is the underscore form `landnav_geo`. The wasm adapter
   package is named `landnav-geo.wasm` (dotted child) and builds with
   `blood build adapters/landnav-geo-wasm --target wasm32-unknown-unknown --emit cdylib -o adapters/landnav-geo-wasm/landnav_geo.wasm`.
   The root `workspace.blood` lists the `packages/*`, `adapters/*`, `plugins/rustgis` and
   `bench/native` members, so all path dependencies resolve while keeping capabilities separate.
4. **Minimal spike.** A 27,809-byte module exported `lg_sin_deg(f64) -> f64`,
   `lg_haversine(4*f64) -> f64`, and `lg_fmt(mut [u8], f64) -> i32`. Node instantiated it with
   `WebAssembly.Module.imports` = `[]` and produced:
   - `lg_sin_deg(30)` = `0.49999999999999994`
   - `lg_haversine(0,0,0,1)` = `111195.0802335329`
   - `lg_fmt` writing `12.35` into `blood_alloc(64, 16)` and returning `5`
5. **Slice ABI.** Exported `[f64]` / `mut [f64]` / `mut [u8]` parameters arrive in JS as
   `(ptr, len)` pairs where `len` is the element count (`e.lg_sum_slice(p, 4)` summed four
   `f64`s; `e.lg_write_slice(p, 4)` wrote two `f64`s into the memory view). `f64` args/results
   are plain JS numbers; `i64`/`u64` would become BigInt, so the adapter returns `i32` for mils
   counts and `f64` for coordinates. Strings are returned via caller-owned `mut [u8]` output
   buffers (return byte count, negative status for errors), avoiding any pointer/length packing
   or wasm-side allocation; JS uses `blood_alloc`/`blood_free` for scratch and rebuilds typed
   array views after every call because memory can grow.

## Result

`landnav_geo.wasm` (the full core + adapter) as currently committed: **185,525 bytes**,
**0 imports**, exports: `memory`, `__wasm_call_ctors`, `blood_alloc`, `blood_free`,
`__blood_last_trap_ptr`, and **28** `lg_*` functions (`lg_abi_version`, UTM/UPS
forward/inverse/legacy forward, MGRS at/square/from-UTM/normalize-square/normalize/parse/
to-UTM/to-latlon, DMS format/pair/short/parse/parse_latlon/parse_degrees, grid convergence,
G-M text/angle/mils/convergence-mils, declination SVG, haversine, bearing, polygon area,
path length). The original spike's 27/114,620 B module predated WMM/declination SVG; current
JS glue `adapters/landnav-geo-wasm/landnav_geo.js` is 12,095 bytes.
