# landnav-prep

Part of the [LandNav Field Kit documentation](../../docs/README.md); subsystem page in
[`docs/PREP.md`](../../docs/PREP.md).

Pure-Blood orchestration planning for the `landnav-maps` prep stage (`src/prep.rs`,
`scripts/prep_area.py`). `caps: []`, no I/O.

- `prep.blood` — `PrepOptions` parsing (`prep.bbox`, `units`, contour interval/levels/layer
  filenames, `prep.dem`/sea/legacy plus `horizontal_grid*` and `vertical*` datum/geoid grid
  options, `prep.osm`), `StageMask`/`parse_only`, `PrepPlan`
  (`make_plan` resolves config-gated hydro/terrain/viewshed/science/census plus standalone
  `--only` defaults), offline DEM source planning (`sea_mode_for`, `plan_dem_offline`,
  `dem_source_json_for`, `srtm_cache_names`) and `prepare_hydro` (shared UTM warp +
  `landnav-hydro` compute/output builders using configured layer filenames; supports the
  Blood `prep.hydro.buffer_km` buffered warp with frame-cropped rasters/clipped vectors and
  optional `prep.hydro.intermediates` rasters).
- `landnav_prep_tests.blood` — pinned parsing/planning/DEM planning, datum grid config parsing
  and tiny hydro tests (6 tests) plus `mask_tests.blood` (1 test) for mask propagation
  through buffered hydro warp/crop/outputs: 7 total.

The native host `packages/landnav-kit/prep_run.blood` wires these to cached files via
`landnav-kit prep`:

```text
landnav-kit prep <slug> --root <landnav-maps> [--data-dir IN] [--out-dir OUT] \
  [--only dem,contours,osm,hydro,terrain,viewshed,science,census|all] \
  [--science|--with-science] [--skip-existing] [--force] [--skip-osm] [--in-place]
landnav-kit prep --config <area.json> [--root DIR] [--data-dir IN] [--out-dir OUT] ...
```

Stages: `dem`, `contours`, `osm`, `census`, `hydro`, `terrain`, `viewshed`, `science` (see
[`docs/PREP.md`](../../docs/PREP.md) for gating/outputs). Inputs are cache-first local files;
when a required raw DEM/OSM source is absent, the host (`prep_run.blood`/`http_host.blood`)
fetches it live with `curl` into `--out-dir` (never `<root>/data`), while the pure package
performs no network or filesystem I/O. The host refuses implicit writes to `<root>/data`
(require `--out-dir`, `--in-place`, or `--data-dir`). `--skip-existing` and `--force` are
mutually exclusive; `--in-place` and `--out-dir` are mutually exclusive; `--skip-osm` forces
cached OSM only. Census raw grid generation is the separate `landnav-kit census-grid`
command (this prep stage only copies cached `census_housing.geojson` when
`prep.census_grid` is enabled).

Limitations: planning/host orchestration only; committed gates `tools/parity/prep.py`,
`tools/parity/live_prep.py` and `tools/parity/analyses.py` validate prep orchestration, deterministic
mock-HTTP live fetch and fresh official analysis outputs (see
[`docs/PREP.md`](../../docs/PREP.md)); analysis stages inherit package limits (UTM,
north-up, etc.). Band scale/offset and explicit valid-pixel masks/nodata/NaN holes
propagate through the warp, buffered hydro run, frame crop and outputs; hydro treats holes
as open drains and never routes flow through them. Live transport requires `curl` and uses host
process capability; raw Copernicus/SRTM/USGS formats were validated in development (raw
tile fixtures are not committed). `--force` is accepted for explicit overwrite semantics
(default overwrite behavior).

```sh
blood test .               # workspace: 294 tests (this package: 7)
blood lint landnav-prep
```
