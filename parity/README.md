# Parity harness

- `extract_fixtures.py` — reads `/mnt/development/landnav-maps` (areas, `landnav geo`,
  `map-core.js`) and the Rust `oracle-rs` crate; writes `fixtures/{sheets,edge_cases,js_cases}.json`.
- `oracle-rs/` — tiny Rust oracle using `mgrs-convert 0.1.0` and the `src/geo.rs` convergence
  recipe (`Cargo.lock` pinned).
- `extract_js_oracle.js` — evaluates `web/js/map-core.js` in a Node `vm` sandbox.
- `generate_blood_parity.py` — writes root `parity_tests.blood` from the fixtures.
- `run_parity.js` — loads `landnav_geo.wasm` through `wasm/landnav_geo.js` and checks every
  fixture group with explicit tolerances; exits 1 on failure.
- `stress.js` — deterministic randomized stress against the Rust oracle, map-core.js and
  compact-DMS/mils references; `--points/--segments/--polygons/--format/--zone-cases` scale it.
- `accuracy_proj.js` — optional independent PROJ `cs2cs` check of convergence, UTM forward
  and UTM inverse on all sheet centers.
- `refresh.sh` — rebuild oracle, regenerate fixtures + `parity_tests.blood`, rebuild WASM,
  run parity.

The fixtures are committed snapshots so `node parity/run_parity.js` and `blood test .` work
without a `landnav-maps` checkout or Rust toolchain.
