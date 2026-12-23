# Three-way build comparison: legacy Python vs pure Rust vs Blood + rustgis-cli

Command: `python3 tools/map-run/three_way.py --kit <landnav-kit> --all --render --out /tmp/opencode/three-way-all`

All 29 golden-fixture areas were built in isolated scratch dirs with a fresh copy of each prepared data directory; `landnav-maps` was read-only.

| Check | Result |
|---|---|
| Golden command fixtures | **29/29 exact** (Python, Rust, Blood) |
| Normalized command streams equal across all three | **29/29** |
| Saved `.rgis` project bytes identical across all three | **29/29** |
| Official audit + structural diff vs committed reference | **29/29 PASS** |
| 300 DPI layout PNG bytes identical across all three | **29/29** |

| Pipeline | Build total | Build median | Render total | Render median |
|---|---:|---:|---:|---:|
| Legacy Python | 207.53 s | 6509.4 ms | 39.34 s | 1066.4 ms |
| Pure Rust | 37.49 s | 743.0 ms | 39.30 s | 1070.6 ms |
| Pure Blood + rustgis-cli | 31.27 s | 614.6 ms | 39.24 s | 1028.6 ms |

Build speedup (total across 29 sheets): Python/Rust **5.54×**, Python/Blood **6.64×**, Rust/Blood **1.2×**.

Per-sheet details and SHA-256 hashes are in [`three_way_results.json`](three_way_results.json).
