# landnav-viewshed

Pure-Blood (`caps: []`, no FFI, no runtime dependencies) single-observer and cumulative
viewsheds using GDAL's Wang (2000) edge recurrence, ported from terrio 0.15.0 and GDAL
3.13.3. It intentionally defines its own `DemGrid`/`TerrainError` contract in `types.blood`
(identical shape to `landnav-terrain`) so the two packages stay independent.

## Public API

```blood
// types.blood
pub struct DemGrid { cols, rows, cell_x, cell_y, values, nodata, mask: Option<Vec<bool>> }
pub enum ViewshedMode { Normal, Dem, Ground, Cumulative }
pub fn ViewshedMode.parse(text: str) -> Option<ViewshedMode>  // NORMAL/DEM/GROUND/ACCUM, case-insensitive
pub struct ViewshedOptions {
    pub observer_x: f64, pub observer_y: f64,
    pub observer_height: f64, pub target_height: f64,
    pub max_distance: f64, pub curvature_coefficient: Option<f64>,
    pub out_of_range: u8,
    pub nodata_as_elevation: bool = false,  // explicit legacy/compat switch
}
pub fn ViewshedOptions.default() -> ViewshedOptions

// viewshed.blood
pub fn viewshed(g: DemGrid, o: ViewshedOptions) -> DemGrid fails { TerrainError }
pub fn viewshed_mode(g: DemGrid, o: ViewshedOptions, mode: ViewshedMode) -> DemGrid fails { TerrainError }
pub fn viewshed_cumulative(g: DemGrid, o: ViewshedOptions, observer_spacing: u64) -> DemGrid fails { TerrainError }
```

Defaults: observer at local `(0, 0)`, observer height 2, target height 0, unlimited
distance (0), GDAL default curvature coefficient (0.85714), out-of-range value 0, NORMAL mode.

## Semantics

- The grid is a north-up projected DEM in metres; columns run east (`cell_x > 0`), rows run
  south (`cell_y > 0`). Observer coordinates are relative to the DEM's top-left outer corner
  in metres with north-positive `y` (the first pixel centre has negative `y`), snapped to the
  containing pixel by truncation toward zero as in GDAL. The kit CLI translates world
  coordinates (`--ox/--oy`) into these local coordinates.
- NORMAL output cells are `0` invisible, `255` visible, or `out_of_range` outside
  `max_distance`. DEM/GROUND return minimum visible elevation/height. ACCUM/cumulative
  returns scaled Byte visibility `0..255`; observer coordinates are ignored, spacing must be
  positive, `max_distance` must be 0 and curvature is disabled (matching GDAL).
- Scientific default respects invalid holes: numeric `nodata`, non-finite samples (NaN/Inf)
  and explicit `mask == false` cells are invalid. They never act as elevation blockers or
  visible cells; the Wang recurrence skips invalid predecessors (renormalising among valid
  ones), observers on invalid cells fail `BadOptions`, cumulative mode skips observers on
  holes, and outputs carry a valid-pixel `mask` plus the nodata/NaN sentinel at holes.
  All-non-finite input fails `NonFinite`; other all-invalid input fails `NoValidCells`.
- Legacy GDAL/terrio "numeric nodata as ordinary elevation" behavior is available only with
  `ViewshedOptions.nodata_as_elevation = true` (explicit compat switch; non-finite samples
  still fail `NonFinite`; legacy does not synthesize hole masks). The returned grid always
  keeps input dimensions and nodata field, plus a mask when input had one or holes exist,
  and is **never cropped** to the radius box; `landnav-kit` and `landnav-analysis` own the
  `--md` crop rectangle and shifted geotransform.

## Tests and parity

16 tests: 11 behavior/property tests (`viewshed_tests.blood`), 4 hole/legacy tests
(`mask_tests.blood`) and one embedded terrio CLI parity test (`viewshed_parity_tests.blood`)
covering NORMAL, `--md 35`, GROUND, DEM, ACCUM 4 and `--cc 1 --tz 5` on an 11×9 EPSG:32617
grid. Parity fixtures contain no invalid cells, so the scientific default remains bit-exact
against terrio; legacy nodata-as-elevation is pinned by the explicit compat option test.

All four viewshed cases in `tools/terrio-parity` pass strict mode (Byte values exact) through
both the native CLI and the WASM demo, including the `--md 120` crop case
(`utm_obstacle_32x32_int16__viewshed_normal_md120`, 17×25 output, origin `4000280`). A
projected viewshed with observer `(500045, 4000155)` also matches terrio exactly in the
`tools/map-run/run_map.py` preflight.

## Limitations

- Projected north-up single-band DEMs only; geographic/unknown CRS and rotated or south-up
  transforms are rejected by the host CLI (`-4` in the WASM adapter).
- Cumulative mode requires `max_distance == 0`, positive spacing and ignores observer
  coordinates/curvature, matching GDAL/terrio.
- No visibility horizon output, obstruction map, or refraction/atmosphere tuning beyond the
  single curvature coefficient; no I/O or file encoding in this package.

```sh
blood test .               # workspace: 286 tests (this package: 16)
blood lint landnav-viewshed
```
