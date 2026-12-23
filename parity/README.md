# Parity harness

Part of the [LandNav Field Kit documentation](../docs/README.md); overall gates and
tolerances in [`docs/PARITY.md`](../docs/PARITY.md), geodetic conventions in
[`docs/GEODETIC.md`](../docs/GEODETIC.md).

- `extract_fixtures.py` — reads `/mnt/development/landnav-maps` (areas, `landnav geo`,
  `map-core.js`) and the Rust `oracle-rs` crate; writes `fixtures/{sheets,edge_cases,js_cases}.json`.
  `fixtures/` also holds the committed `sheets.json`, `edge_cases.json` and `js_cases.json`
  snapshots used by tests/parity without external checkouts.
- `oracle-rs/` — tiny Rust oracle using `mgrs-convert 0.1.0` and the `src/geo.rs` convergence
  recipe (`Cargo.lock` pinned).
- `extract_js_oracle.js` — evaluates `web/js/map-core.js` in a Node `vm` sandbox.
- `generate_blood_parity.py` — writes root `parity_tests.blood` from the fixtures.
- `run_parity.js` — loads `landnav_geo.wasm` through `wasm/landnav_geo.js` and checks every
  fixture group with explicit tolerances; exits 1 on failure. Current result: **4,050/4,050**
  judged checks passed (0 failed).
- `stress.js` — deterministic randomized stress against the Rust oracle, map-core.js and
  compact-DMS/mils references; `--points/--segments/--polygons/--format/--zone-cases` scale it.
- `accuracy_proj.js` — optional independent PROJ `cs2cs` check of convergence, UTM forward
  and UTM inverse on all sheet centers; skips cleanly if `cs2cs` is unavailable.
- `declination_svg.js` — compares the WASM `declinationSvg` output against
  `landnav-maps/scripts/declination_*.svg`; current result **28/28 exact**; skips cleanly if
  the `landnav-maps` checkout is absent (`--wasm`/`--landnav-maps` override paths).
- `build_commands.py` — `landnav-kit build` command-stream parity gate: 29/29 committed
  `*_commands.txt` fixtures byte-exact; `--all-configs` also compares 33/33 area configs
  against the official `landnav` binary (`--kit`, `--root`, `--via-env` options).
- `refresh.sh` — rebuild oracle, regenerate fixtures + `parity_tests.blood`, rebuild WASM,
  run parity.

The fixtures are committed snapshots so `node parity/run_parity.js` and `blood test .` work
without a `landnav-maps` checkout or Rust toolchain. `build_commands.py` and
`declination_svg.js` need `landnav-maps`; `accuracy_proj.js` needs PROJ.
