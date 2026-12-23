# landnav-prep

Part of the [LandNav Field Kit documentation](../../docs/README.md); subsystem page in
[`docs/PREP.md`](../../docs/PREP.md).

Pure-Blood orchestration planning for the `landnav-maps` prep stage (`src/prep.rs`,
`scripts/prep_area.py`). `caps: []`, no I/O.

- `prep.blood` — `PrepOptions` parsing (`prep.bbox`, `units`, contour interval/levels/layer
  filenames, `prep.dem`/sea/legacy, `prep.osm`), `StageMask`/`parse_only`, `PrepPlan`
  (`make_plan` resolves config-gated hydro/terrain/viewshed/science/census plus standalone
  `--only` defaults), offline DEM source planning (`sea_mode_for`, `plan_dem_offline`,
  `dem_source_json_for`, `srtm_cache_names`) and `prepare_hydro` (shared UTM warp +
  `landnav-hydro` compute/output builders using configured layer filenames).
- `landnav_prep_tests.blood` — pinned parsing/planning/DEM planning and tiny hydro tests
  (5 tests).

The native host `packages/landnav-kit/prep_run.blood` wires these to cached files via
`landnav-kit prep`:

```text
landnav-kit prep <slug> --root <landnav-maps> [--data-dir IN] [--out-dir OUT] \
  [--only dem,contours,osm,hydro,terrain,viewshed,science,census|all] \
  [--science|--with-science] [--skip-existing] [--force] [--skip-osm] [--in-place]
landnav-kit prep --config <area.json> [--root DIR] [--data-dir IN] [--out-dir OUT] ...
```

Stages: `dem`, `contours`, `osm`, `census`, `hydro`, `terrain`, `viewshed`, `science` (see
[`docs/PREP.md`](../../docs/PREP.md) for gating/outputs). All inputs are cached local files;
no live network fetching occurs, and the host refuses implicit writes to `<root>/data`
(require `--out-dir`, `--in-place`, or `--data-dir`). `--skip-existing` and `--force` are
mutually exclusive; `--in-place` and `--out-dir` are mutually exclusive. Census raw grid
generation is not implemented offline (only cached `census_housing.geojson` is copied when
`prep.census_grid` is enabled).

Limitations: planning/host orchestration only; no external parity gate script yet;
analysis stages inherit package limits (UTM, north-up, no nodata inside frame, etc.).
`--force` is accepted for explicit overwrite semantics (default overwrite behavior).

```sh
blood test .               # workspace: 223 tests (this package: 5)
blood lint landnav-prep
```
