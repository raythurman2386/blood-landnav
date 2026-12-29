# Benchmarks

Part of the [LandNav Field Kit documentation](../docs/README.md); overall validation and
caveats in [`docs/PARITY.md`](../docs/PARITY.md).

Two reproducible benchmark drivers live here:

- `full.js` — the full comparison matrix across **Blood native**, **Blood WASM + JS glue**,
  **map-core.js** (Node `vm`) and **native Rust** (`mgrs-convert 0.1.0` where it provides
  the operation, hand-written parity mirrors for DMS/G-M/measure/legacy UTM). Writes
  `bench/results.json` with raw trials, medians, checksums, sizes and startup/load timings.
- `bench.js` — the earlier quick WASM-vs-JS microbenchmark.

## Build and run

```sh
# Blood toolchain environment (absolute paths; HOME is overridden)
export PATH=/tmp/opencode/blood-toolchain:/tmp/opencode/clang-root/bin:$PATH
export LD_LIBRARY_PATH=/tmp/opencode/clang-root/usr/lib64
export BLOOD_CC=/tmp/opencode/clang-root/bin/clang
export HOME=/tmp/opencode/blood-home

# 1. Core artifact (if the core changed)
blood build adapters/landnav-geo-wasm --target wasm32-unknown-unknown --emit cdylib \
  -o adapters/landnav-geo-wasm/landnav_geo.wasm

# 2. Native Blood benchmark executable (regenerate main.blood if ops/inputs changed)
python3 bench/gen_native.py
blood build bench/native --release -o bench/native/bench-native

# 3. Rust benchmark (uses cargo's real HOME and does NOT inherit Blood's clang LD path)
env -u BLOOD_CC -u LD_LIBRARY_PATH HOME=/home/raymondthurman \
  PATH=/home/raymondthurman/.local/bin:/home/raymondthurman/.cargo/bin:/usr/local/bin:/usr/bin:/bin \
  cargo build --release --offline --manifest-path bench/rust-oracle/Cargo.toml

# 4. Run the full matrix (defaults to /mnt/development/landnav-maps/web/js/map-core.js)
node bench/full.js --out bench/results.json
# optional: LANDNAV_MAP_CORE=/path/to/map-core.js node bench/full.js
```

`blood bench bench/native -k bench_ --samples 5 --min-ms 20` also exercises Blood's built-in
`std.perf.Bencher` on two sample ops (`bench/native/bench_ops.blood`).

## Methodology

Same inputs across backends (8 real sheet centers, 4 DMS texts, 4 MGRS full references, etc.),
5,000 warmup iterations, 5 timed trials, checksum accumulated and `black_box`ed, **median
ns/op** as the headline, ops/s = 1e9 / ns_per_op. Native Blood uses `std.perf.now_ns()`
inside the executable; WASM/JS use `process.hrtime.bigint()` in Node v26.15.1 on linux/x64.
Raw trials, checksums, sizes and startup samples are in `bench/results.json`.

## Latest results

Node v26.15.1, linux/x64, 2026-12-22. Median ns/op (ops/s). `–` means the backend has no
equivalent (map-core.js only exposes 5 pure helpers).

| op | Blood native | Blood WASM (glue) | JS map-core | Rust native |
|---|---:|---:|---:|---:|
| utm_forward | 186.8 (5,353,437/s) | 686.6 (1,456,477/s) | – | 90.9 (10,998,116/s) |
| utm_forward_js | 52.2 (19,152,406/s) | 558.8 (1,789,572/s) | 2106.0 (474,830/s) | 51.0 (19,607,958/s) |
| utm_inverse | 283.3 (3,529,669/s) | 795.9 (1,256,446/s) | – | 163.6 (6,111,040/s) |
| mgrs_square | 240.7 (4,155,400/s) | 518.6 (1,928,114/s) | – | 149.5 (6,690,810/s) |
| mgrs_at_5 | 267.7 (3,735,536/s) | 564.7 (1,770,937/s) | – | 172.6 (5,792,199/s) |
| mgrs_from_utm | 370.9 (2,696,243/s) | 699.5 (1,429,599/s) | – | 247.6 (4,038,855/s) |
| parse_mgrs | 42.3 (23,656,450/s) | 2134.8 (468,429/s) | – | 22.9 (43,647,423/s) |
| normalize_mgrs | 100.1 (9,989,688/s) | 404.4 (2,472,518/s) | – | 63.9 (15,650,283/s) |
| mgrs_to_utm | 48.6 (20,561,295/s) | 630.1 (1,586,977/s) | – | 24.5 (40,889,009/s) |
| mgrs_to_latlon | 334.7 (2,987,745/s) | 933.9 (1,070,737/s) | – | 205.8 (4,858,241/s) |
| normalize_mgrs_square | 90.2 (11,087,915/s) | 333.0 (3,002,808/s) | – | 49.1 (20,374,234/s) |
| grid_convergence | 493.0 (2,028,228/s) | 966.4 (1,034,753/s) | – | 295.3 (3,386,854/s) |
| format_dms_pair | 177.5 (5,632,585/s) | 519.0 (1,926,646/s) | 954.3 (1,047,886/s) | 345.3 (2,895,745/s) |
| format_dms | 82.2 (12,170,263/s) | 394.4 (2,535,602/s) | – | 151.9 (6,582,484/s) |
| format_dms_short | 46.3 (21,583,886/s) | 284.9 (3,510,279/s) | – | 50.2 (19,935,560/s) |
| parse_dms | 17.3 (57,735,387/s) | 527.1 (1,897,016/s) | – | 13.1 (76,521,398/s) |
| parse_degrees | 11.5 (86,998,886/s) | 457.3 (2,186,845/s) | – | 9.1 (110,402,816/s) |
| parse_latlon_dms | 28.3 (35,362,192/s) | 637.1 (1,569,629/s) | – | 22.8 (43,932,330/s) |
| gm_angle | 1.5 (658,700,779/s) | 6.8 (146,121,924/s) | – | 1.4 (705,691,401/s) |
| gm_mils | 4.1 (245,802,311/s) | 12.7 (78,764,035/s) | – | 2.7 (372,729,611/s) |
| convergence_mils | 3.1 (327,556,332/s) | 10.6 (94,201,431/s) | – | 2.4 (413,561,509/s) |
| format_gm_text | 64.6 (15,487,507/s) | 343.0 (2,915,180/s) | – | 125.9 (7,940,923/s) |
| format_gm_angle | 28.9 (34,640,072/s) | 234.0 (4,273,384/s) | – | 66.7 (14,995,442/s) |
| haversine_m | 45.0 (22,202,171/s) | 63.0 (15,862,916/s) | 1286.7 (777,167/s) | 29.1 (34,352,515/s) |
| initial_bearing_deg | 59.6 (16,769,340/s) | 88.6 (11,292,029/s) | 1186.5 (842,820/s) | 41.6 (24,013,011/s) |
| polygon_area_m2 | 63.6 (15,715,457/s) | 182.3 (5,484,639/s) | 2447.5 (408,583/s) | 25.9 (38,545,419/s) |
| path_length_m | 141.5 (7,064,799/s) | 271.3 (3,685,821/s) | – | 74.6 (13,412,348/s) |

### Sizes and startup/load

| artifact | bytes | startup/load |
|---|---:|---|
| Blood native exe (`bench/native/bench-native`) | 297,912 | spawn median 1.75 ms (min 1.10); full matrix wall 1540 ms |
| Blood WASM (`landnav_geo.wasm`) | 114,620 | first compile+instantiate 18.84 ms; cached in-process median 0.24 ms |

> **Artifact note:** the sizes/load timings above are from the committed `bench/results.json`
> run, which predates the WMM declination and declination-SVG additions. The current
> `adapters/landnav-geo-wasm/landnav_geo.wasm` is **186,930 bytes** (28 `lg_*` exports, 0 imports) and
> `adapters/landnav-geo-wasm/landnav_geo.js` is **12,100 bytes**; rerun `node bench/full.js` to refresh the matrix
> for the current artifacts.
| WASM glue (`adapters/landnav-geo-wasm/landnav_geo.js`) | 11,697 | require 0.011 ms |
| JS `map-core.js` | 46,423 | first `vm` load+eval 1.34 ms; later median 0.33 ms |
| Rust native exe (`bench/rust-oracle/target/...`) | 459,928 | spawn median 1.69 ms (min 1.07); full matrix wall 1192 ms |

### Caveats

- Rust rows for `utm_forward`, `utm_inverse`, `mgrs_square`, `mgrs_at_5`, `mgrs_from_utm`,
  `parse_mgrs`, `normalize_mgrs`, `mgrs_to_utm`, `mgrs_to_latlon` and `grid_convergence` use
  `mgrs-convert 0.1.0` directly; `utm_forward_js`, DMS/G-M/measure rows are hand-written Rust
  mirrors included so every Blood op has a native Rust column.
- WASM rows include JS glue/marshalling (object creation, UTF-8 encode/decode, and for
  `polygon_area_m2`/`path_length_m` a wasm buffer alloc/copy/free per call). That is why
  `parse_mgrs` is ~2.1 µs in WASM (three parses + object) versus 42 ns native.
- JS `map-core.js` runs in a Node `vm` sandbox; it has no inverse UTM, MGRS, DMS parser,
  G-M/mils or convergence helpers, hence `–`.
- Blood `polygon_area_m2`/`path_length_m` accept `Vec<LatLon>` by value, so native Blood and
  the Rust mirror allocate a 4-point vector per call; JS uses a prebuilt array.
- String checksums differ in units: Blood/Rust sum UTF-8 byte lengths, JS `formatDMS` uses
  UTF-16 code units; checksums prove the loops ran, not cross-language string equality.
- Numbers are machine- and Node-version-dependent; use `bench/full.js` to reproduce on your
  host. First WASM compile is ~80× slower than the cached in-process repeat.


## Map-making pipeline comparison

`bench/map_pipeline.py` now measures the **same full process** through all three
pipelines on the same map, from raw source caches to the final 300 DPI sheet:

```
declination -> prep -> build -> 300 DPI rustgis-cli layout.export
```

Clean-benchmark controls (see `methodology` and `environment` in
[`map_pipeline_results.json`](map_pipeline_results.json)):

- fresh isolated checkout per pipeline per trial (`areas/`, `.py` scripts, raw
  source caches only — no prepared DEM, contours, GeoJSON, `os_*.json` caches or
  seeded project);
- no network: `rapa_nui` is benchmarked from its raw SRTM `.hgt`/`.hgt.gz` and
  25 OSM core-API XML tiles (27 files, 42,108,915 B);
- 1 discarded warm-up round + **6 measured trials**; pipeline order rotated
  through all six permutations of Python/Rust/Blood;
- every stage timed with wall clock and GNU `/usr/bin/time` (peak RSS and
  CPU user/sys); `SOURCE_DATE_EPOCH` fixed for deterministic ImageMagick date
  chunks;
- outputs verified after every trial (declination SVG + PNG pixel content,
  vector/cache files, 119 normalized commands vs golden fixture, semantic and
  byte project equality, rendered PNG equality, and `landnav verify-pipeline`).

Latest medians on `rapa_nui` (Python 3.13.18, Rust release binary, Blood native
kit; AMD Ryzen 5 7640HS, 12 CPUs, Linux 7.3; full raw trials, RSS/CPU and tool
hashes in [`map_pipeline_results.json`](map_pipeline_results.json)):

| Stage | Legacy Python | Canonical Rust | Blood | Fastest |
|---|---:|---:|---:|---:|
| declination | 0.0959 s | 0.0615 s | 0.0606 s | Blood / Rust (~1.6× Python) |
| prep (DEM + contours + OSM) | 7.9731 s | 7.6919 s | 7.7272 s | Rust ≈ Blood ≈ Python |
| build | 5.2091 s | 0.2578 s | 0.2437 s | Blood (~21.4× Python) |
| render (300 DPI) | 0.6308 s | 0.6437 s | 0.6308 s | same `rustgis-cli` renderer |
| **total** | **13.9095 s** | **8.6550 s** | **8.6613 s** | **Rust ≈ Blood (1.61× faster than Python)** |

Total CPU time (user+sys medians): Python **6.475 s**, Rust **2.010 s**, Blood
**2.025 s**. Peak RSS is dominated by the shared `rustgis-cli` render stage
(~242 MB) for all three; prep peak RSS is Python 50.4 MB, Rust 60.7 MB, Blood
190.0 MB.

Equivalence checks passed in **all 6/6 trials**:

- declination SVG exact and PNG pixel-content identical to the repo artwork;
- prepared GeoJSON and `os_*.json` caches byte-identical across all three and
  to `landnav-maps/data/rapa_nui`;
- all 119 normalized build commands match the golden fixture;
- project semantic hash matches the committed project; project bytes equal
  across Python/Rust/Blood under the fixed `SOURCE_DATE_EPOCH`;
- rendered 300 DPI PNG is byte-identical across all three pipelines and equals
  `landnav-maps/maps/rapa_nui_full.png` (SHA-256
  `1dc0e97b2385f186d85cf5e6cbfeb6c6deb48dc39ebaa47f46fa90a3ad6a002d`);
- `landnav verify-pipeline --area rapa_nui --project ...` passes for every
  pipeline output.

Interpretation: on this raw-source sheet, prep dominates (~7.7 s) and is nearly
identical across implementations; the big implementation gap is **build**
(Python 5.21 s because `cartography.py` repeatedly spawns `rustgis-cli
map.convertPosition`; Rust and Blood emit the same 119 commands in ~0.25 s).
Blood matches Rust end-to-end, with higher prep memory use (190 MB vs 61 MB).
`rapa_nui` was chosen because it has complete raw source caches so all three
pipelines can run the same from-scratch offline process; results are specific to
this machine/toolchain.

Run:

```sh
python3 bench/map_pipeline.py --slug rapa_nui --trials 6 --warmup 1 \
  --kit /tmp/opencode/bin/landnav-kit --out bench/map_pipeline_results.json
```

## Three-way build comparison

[`three_way_results.md`](three_way_results.md) and
[`three_way_results.json`](three_way_results.json) record the 29-sheet comparison run by
[`tools/map-run/three_way.py`](../tools/map-run/three_way.py): legacy Python, pure Rust, and
Blood + rustgis-cli produced identical command streams, byte-identical `.rgis` projects, passing
audits/structural diffs, and byte-identical 300 DPI layout PNGs on all 29 golden-fixture areas.
Build time totals: Python 207.53 s, Rust 37.49 s, Blood 31.27 s (6.64x faster than Python).
