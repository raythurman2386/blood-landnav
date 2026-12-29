# CRS, datum grids and vertical datums (`landnav-geo`)

Pure-Blood (`caps: []`) horizontal/vertical datum transformation primitives added to the
`packages/landnav-geo` package: `datum_grid.blood`, `vertical_datum.blood` and `crs_policy.blood`, with
tests in `datum_tests.blood`. This page documents the API, sign/unit conventions, citations,
the raster/prep integration and remaining scope limits.

## Scope and status

Implemented and unit-tested in the pure core + host CLI:

- **NTv2 `.gsb`** horizontal shift-grid parser (little- and big-endian), subgrid selection by
  nesting depth/extent, bilinear interpolation, forward transform and inverse fixed-point
  iteration.
- **GTX** vertical-shift (geoid/height) grid parser (big-endian header + float32 grid),
  bilinear interpolation with GTX nodata handling, and explicit
  `h_ellipsoid = H_orthometric + N` conversion helpers.
- **CRS/datum policy layer** with explicit horizontal CRS, vertical CRS and grid descriptors;
  datum changes require a matching supplied grid and return typed `DatumError` values
  (`MissingGrid`, `Unsupported`, `OutOfBounds`, `NoData`, parser errors) instead of silently
  using a null transform; sub-metre claims are refused unless a grid with declared accuracy
  `< 1 m` backs the result (or the transform is an exact same-datum identity).
- Optional host CLI subcommands `landnav-kit geo datum` and `landnav-kit geo vertical`, with
  all parsing/validation in the pure modules.

**Wired into raster, warp and prep (implemented):**

- **`landnav-raster` metadata:** [[Raster]] carries explicit `vertical_epsg`,
  `vertical_citation` and `vertical_units` plus datum-grid provenance
  (`horizontal_grid`/`horizontal_method`/`horizontal_accuracy_m`,
  `vertical_grid`/`vertical_method`/`vertical_accuracy_m`). The GeoTIFF reader/writer
  round-trips GeoTIFF `VerticalCSTypeGeoKey` (4096), `VerticalCitationGeoKey` (4097),
  `VerticalUnitsGeoKey` (4099) and `GTCitationGeoKey` (1026)/GeoAsciiParams, plus
  `GDAL_METADATA` items `LANDNAV_HORIZONTAL_*` / `LANDNAV_VERTICAL_*`. GDAL 3.13 reads the
  result as a `COMPOUNDCRS` with the vertical EPSG code (for example EPSG:3855 EGM2008).
  `info`/`dump` expose the metadata fields when present (existing plain-raster JSON is
  unchanged).
- **Grid-backed horizontal warps:** `warp_nad83_to_wgs84_with_grid`,
  `suggested_nad83_to_wgs84_grid_with_grid` and `warp_geographic_to_utm_with_grid` perform
  the NAD83 <-> WGS 84 shift through `transform_horizontal` and fail explicitly (typed
  `OpError.Datum(...)`) for missing/mismatched/grid-out-of-coverage data; the output records
  grid name, method and declared accuracy. The legacy null/Hawaii functions remain available
  for parity fixtures but the CLI uses the grid path whenever `--grid` is supplied.
- **Pure vertical raster conversion:** `convert_raster_vertical` applies
  `transform_vertical` cell-by-cell on floating-point rasters (geographic or UTM), writes
  physical values with identity scale/offset, preserves masks/nodata, records the
  destination vertical datum and grid provenance, and fails on missing grids/out-of-grid/
  no-data instead of extrapolating. Integer rasters are refused because sub-metre geoid
  shifts would silently round.
- **Host CLI:** `landnav-kit warp-utm` / `warp-nad83` accept
  `--grid <file.gsb> [--grid-name N] [--grid-accuracy-m A] [--grid-from DATUM --grid-to DATUM]`
  (datum defaults come from the NTv2 `SYSTEM_F`/`SYSTEM_T` header; unknown headers require
  explicit flags). `landnav-kit vertical-convert <in.tif> <out.tif> --from <datum> --to <datum>`
  accepts `--grid`/`--src-grid`/`--dst-grid`, grid names and accuracy flags.
- **`landnav-prep` pipeline:** `prep.dem` accepts `horizontal_grid` (NTv2 path used wherever
  NAD83→WGS84 warping occurs), `horizontal_grid_name`, `horizontal_grid_accuracy_m`,
  `vertical` (target datum), `vertical_grid`, `vertical_out_grid`, grid names and accuracy
  fields. HGT/SRTM reads are tagged EGM96; USGS intermediates are tagged NAVD88; non-legacy
  `dem_source.json` supplies the source datum; `dem_wgs84.tif` is converted when `prep.dem.vertical`
  is set, and `dem_ft.tif` keeps the vertical datum with GeoTIFF vertical units changed to
  9002 (foot). `dem_nad83.tif` intermediates record NAVD88.

**Remaining limits** (documented, never silently approximated):

- This is **not** a full EPSG catalog (no 7,000-CRS table). Supported named datums are
  `WGS 84`, `NAD83`, `NAD83(HARN)`, `NAD83(2011)`, `NAD83(CSRS)`, `ETRS89`, `Other`, and
  vertical datums are ellipsoidal, `NAVD88`, `EGM96`, `EGM2008`, `Other`.
- Only NTv2 (`GS_TYPE` `SECONDS`, `MINUTES`, `DEGREES`) and GTX grids are parsed. GeoTIFF
  grid formats, NADCON5 `.b`, `.las`/`.los` grids, velocity/epoch/deformation models,
  time-dependent datums, NAD83↔WGS84 7-parameter Helmert fallbacks, and on-the-fly vertical
  datum combinations not represented by a supplied GTX grid are refused (`Unsupported` /
  `MissingGrid`), not approximated.
- Grid files are supplied by the host as bytes (`parse_ntv2` / `parse_gtx`) or explicit file
  paths in CLI/prep config; there is no grid download/caching or default grid search inside
  the kernel. Each CLI/prep operation reads the grid file(s) it is told to use.
- Derived analysis rasters (terrain/hydro/viewshed/science) do not yet copy `Raster`
  vertical/grid provenance fields; the DEM, ND/feet intermediates, warps and vertical
  conversions do.
- Horizontal grid warps preflight the raster center and fail early for missing/unsupported
  grids; a point that falls outside the grid during the warp loop becomes output nodata
  rather than an extrapolated value.

## API (`landnav_geo`)

### NTv2 horizontal grids (`datum_grid.blood`)

```blood
pub enum DatumError {
    MissingGrid, Unsupported, OutOfBounds, NoData, Truncated, BadHeader, BadEndian,
    BadSubgrid, BadDimensions, NonFinite, InvalidInput, NotConverged
}
pub fn DatumError.message(e: DatumError) -> str

pub struct Ntv2Node { pub lat_shift: f64, pub lon_shift: f64,
                      pub lat_accuracy: f64, pub lon_accuracy: f64 }
pub struct Ntv2Subgrid { pub name, parent, created, updated: str,
                         pub south, north, west, east, lat_inc, lon_inc: f64,
                         pub rows, cols: u64, pub depth: u32, pub nodes: Vec<Ntv2Node> }
pub struct Ntv2Grid { pub little_endian: bool, pub gs_type, version, system_from, system_to: str,
                      pub major_from, minor_from, major_to, minor_to: f64,
                      pub subgrids: Vec<Ntv2Subgrid> }
pub struct Ntv2Sample { pub north_arcsec, west_arcsec, east_arcsec: f64,
                        pub lat_accuracy_raw, lon_accuracy_raw: f64 }

pub fn parse_ntv2(bytes: [u8]) -> Ntv2Grid fails { DatumError }
pub fn ntv2_sample(g: Ntv2Grid, lat: f64, lon: f64) -> Ntv2Sample fails { DatumError }
pub fn ntv2_shift_east_north(grid: Ntv2Grid, lat: f64, lon: f64) -> (f64, f64) fails { DatumError }
pub fn ntv2_forward(grid: Ntv2Grid, lat: f64, lon: f64) -> LatLon fails { DatumError }
pub fn ntv2_inverse(grid: Ntv2Grid, lat: f64, lon: f64) -> LatLon fails { DatumError }
pub fn Ntv2Grid.find_subgrid(g: Ntv2Grid, lat: f64, lon: f64) -> Option<u64>
pub fn Ntv2Grid.sample / .forward / .inverse(...)
```

### GTX and vertical conversions (`datum_grid.blood`, `vertical_datum.blood`)

```blood
pub struct GtxGrid { pub lat_origin, lon_origin, lat_step, lon_step: f64,
                     pub rows, cols: u64, pub values: Vec<f32> }
pub fn parse_gtx(bytes: [u8]) -> GtxGrid fails { DatumError }
pub fn gtx_is_nodata(v: f32) -> bool
pub fn gtx_sample(g: GtxGrid, lat: f64, lon: f64) -> f64 fails { DatumError }
pub fn GtxGrid.sample(g: GtxGrid, lat: f64, lon: f64) -> f64 fails { DatumError }

pub fn geoid_undulation_m(grid: GtxGrid, lat: f64, lon: f64) -> f64 fails { DatumError }
pub fn orthometric_from_ellipsoidal(grid: GtxGrid, lat: f64, lon: f64,
                                    ellipsoidal_h: f64) -> f64 fails { DatumError }
pub fn ellipsoidal_from_orthometric(grid: GtxGrid, lat: f64, lon: f64,
                                    orthometric_h: f64) -> f64 fails { DatumError }
```

### CRS policy layer (`crs_policy.blood`)

```blood
pub enum HorizontalDatum { Wgs84, Nad83, Nad83Harn, Nad83_2011, Nad83Csrs, Etrs89, Other }
pub enum VerticalDatum { Ellipsoidal, Navd88, Egm96, Egm2008, Other }
pub enum GridKind { Ntv2, Gtx, GeoTiff }
pub struct HorizontalCrs { pub datum: HorizontalDatum, pub epsg: Option<u32> }
pub struct VerticalCrs   { pub datum: VerticalDatum, pub epsg: Option<u32> }
pub struct GridDescriptor { pub kind: GridKind, pub name: str,
                            pub source_horizontal: Option<HorizontalDatum>,
                            pub target_horizontal: Option<HorizontalDatum>,
                            pub vertical: Option<VerticalDatum>,
                            pub accuracy_m: Option<f64> }

pub fn GridDescriptor.ntv2(name, source, target, accuracy_m) -> GridDescriptor
pub fn GridDescriptor.geoid(name, vertical, accuracy_m) -> GridDescriptor
pub fn HorizontalCrs.wgs84/nad83/nad83_harn/nad83_2011/nad83_csrs/etrs89/other() -> HorizontalCrs
pub fn VerticalCrs.ellipsoidal/navd88/egm96/egm2008/other() -> VerticalCrs
pub fn submetre_claim(identity: bool, accuracy_m: Option<f64>) -> bool

pub fn transform_horizontal(src: HorizontalCrs, dst: HorizontalCrs,
    grid_desc: Option<GridDescriptor>, grid: Option<Ntv2Grid>,
    lat: f64, lon: f64) -> HorizontalResult fails { DatumError }

pub fn transform_vertical(src: VerticalCrs, dst: VerticalCrs,
    src_desc: Option<GridDescriptor>, src_grid: Option<GtxGrid>,
    dst_desc: Option<GridDescriptor>, dst_grid: Option<GtxGrid>,
    lat: f64, lon: f64, height: f64) -> VerticalResult fails { DatumError }
```

`HorizontalResult` reports `lat`, `lon`, `north_shift_arcsec`, `east_shift_arcsec`,
`used_grid`, `method` (`identity`, `ntv2-forward`, `ntv2-inverse`), `grid_name`,
`accuracy_m`, `submetre_claim`. `VerticalResult` reports `height`,
`src_undulation_m`/`dst_undulation_m`, `used_grid`, `method`, `accuracy_m`,
`submetre_claim`.

Policy rules:

- Same horizontal/vertical datum → exact identity (`used_grid = false`, `submetre_claim =
  true`).
- Different horizontal datums → matching NTv2 descriptor + grid required. Missing grid or
  descriptor: `MissingGrid`; wrong `GridKind`, datum pair or unsupported datum: `Unsupported`;
  outside/coverage gap: `OutOfBounds`. Descriptor `source -> target` selects forward; swapped
  descriptor selects inverse.
- Ellipsoidal ↔ orthometric vertical → matching GTX grid required (`MissingGrid` if absent,
  `Unsupported` if descriptor kind/vertical datum mismatches). Orthometric A ↔ orthometric B
  requires both grids and uses `H_B = H_A + N_A - N_B`.
- `accuracy_m` is only set from a grid descriptor when a grid was actually used. Unknown
  (`None`) or `>= 1 m` accuracy never sets `submetre_claim`; a missing grid never returns a
  successful result at all.

IDs in convenience constructors: `WGS 84` EPSG:4326, `NAD83` EPSG:4269, `NAD83(HARN)`
EPSG:4152, `NAD83(2011)` EPSG:6318, `ETRS89` EPSG:4258; vertical `NAVD88` EPSG:5703, `EGM96`
EPSG:5773, `EGM2008` EPSG:3855 (ellipsoidal vertical has no single EPSG code here, so
`None`). These are descriptive tags; callers may override/omit them.

## Raster, warp and prep API (`landnav-raster`, `landnav-prep`)

```blood
// Metadata/provenance helpers on landnav-raster.Raster
pub fn set_vertical_datum(r: Raster, name: str) -> Raster
pub fn copy_crs_metadata(dst: Raster, src: Raster) -> Raster
pub fn copy_vertical_metadata(dst: Raster, src: Raster) -> Raster
pub fn Raster.vertical_crs(r: Raster) -> Option<landnav_geo.VerticalCrs>
pub fn Raster.horizontal_datum(r: Raster) -> Option<landnav_geo.HorizontalDatum>

// Grid-backed horizontal warps (fail OpError; OpError.Datum carries DatumError)
pub fn warp_nad83_to_wgs84_with_grid(src: Raster, resampling: Resampling,
    error_threshold: f64, desc: GridDescriptor, grid: Ntv2Grid) -> Raster fails { OpError }
pub fn suggested_nad83_to_wgs84_grid_with_grid(src: Raster,
    desc: GridDescriptor, grid: Ntv2Grid) -> (GeoTransform, u64, u64) fails { OpError }
pub fn warp_geographic_to_utm_with_grid(src: Raster, dst_epsg: u32,
    xmin, ymin, xmax, ymax, resolution: f64, resampling: Resampling,
    error_threshold: f64, desc: GridDescriptor, grid: Ntv2Grid) -> Raster fails { OpError }

// Vertical conversion (height = physical raw*scale+offset; output scale=1 offset=0)
pub fn convert_raster_vertical(src: Raster,
    src_crs: VerticalCrs, dst_crs: VerticalCrs,
    src_desc: Option<GridDescriptor>, src_grid: Option<GtxGrid>,
    dst_desc: Option<GridDescriptor>, dst_grid: Option<GtxGrid>) -> Raster fails { OpError }
```

The pure CRS policy helpers also include `horizontal_datum_from_name`,
`vertical_datum_from_name`, `horizontal_datum_from_epsg`, `vertical_datum_from_epsg`,
`HorizontalDatum.epsg`, `VerticalDatum.epsg`, `VerticalDatum.citation` and
`VerticalCrs.of_datum`, used by the host CLI and prep config parsing.

CLI examples:

```sh
# NAD83 -> WGS84 and NAD83 geographic -> UTM with an NTv2 grid
landnav-kit warp-nad83 dem_nad83.tif dem_wgs84.tif --grid us_noaa_NAD83_2011_to_WGS84.gsb \
  --grid-name "NAD83(2011) to WGS84" --grid-accuracy-m 0.02
landnav-kit warp-utm dem_nad83.tif dem_utm.tif 32617 200000 4150000 300000 4250000 10 \
  --bilinear --grid us_noaa_NAD83_2011_to_WGS84.gsb

# Vertical datum conversion (GTX geoid grid)
landnav-kit vertical-convert dem_wgs84.tif dem_egm2008.tif \
  --from NAVD88 --to EGM2008 --grid navd88.gtx --grid-name "NAVD88 geoid" --accuracy-m 0.05
landnav-kit vertical-convert dem_egm2008.tif dem_ellipsoidal.tif \
  --from EGM2008 --to ellipsoidal --grid egm2008.gtx --accuracy-m 0.05
```

`prep.dem` config keys:

```json
{
  "prep": {
    "dem": {
      "kind": "auto",
      "horizontal_grid": "/grids/nad83_to_wgs84.gsb",
      "horizontal_grid_name": "NAD83 to WGS84",
      "horizontal_grid_accuracy_m": 0.02,
      "vertical": "EGM2008",
      "vertical_grid": "/grids/source_or_target.gtx",
      "vertical_grid_name": "source/target geoid",
      "vertical_grid_accuracy_m": 0.05,
      "vertical_out_grid": "/grids/second_orthometric.gtx",
      "vertical_out_grid_name": "second geoid",
      "vertical_out_grid_accuracy_m": 0.05
    }
  }
}
```

For ellipsoidal -> orthometric, the grid is taken from `vertical_out_grid` falling back to
`vertical_grid`; for orthometric -> ellipsoidal from `vertical_grid`; orthometric A ->
orthometric B requires both `vertical_grid` (source) and `vertical_out_grid` (target).
`vertical` also accepts `vertical_datum` as an alias.

## Format conventions and authoritative references

### NTv2 (`.gsb`)

Reference format descriptions (implementation written from these specifications and
cross-checked against PROJ, not copied from GPL code):

- Natural Resources Canada, *NTv2 Developer's Guide* / NTv2 file-format documentation
  (11 overview records and 11 subgrid records of 16 bytes each, 8-byte key + 8-byte value;
  `GS_COUNT` × 16-byte node records).
- Esri `ntv2-file-routines` README summary of the NTv2 binary/ASCII format:
  <https://github.com/Esri/ntv2-file-routines> (notes `GS_TYPE` `SECONDS`/`MINUTES`/`DEGREES`,
  positive-west longitudes, south→north rows and east→west columns, two shift values plus two
  accuracy values per node).
- PROJ 9.x `src/grids.cpp` NTv2/GTX readers and `hgridshift`/`vgridshift` transformations
  (interoperability oracle only).

Conventions implemented:

- Overview keys: `NUM_OREC`, `NUM_SREC`, `NUM_FILE`, `GS_TYPE`, `VERSION`, `SYSTEM_F`/
  `DATUM_F`, `SYSTEM_T`/`DATUM_T`, `MAJOR_F`, `MINOR_F`, `MAJOR_T`, `MINOR_T`.
- Subgrid keys: `SUB_NAME`/`SUBNAME`, `PARENT`, `CREATED`, `UPDATED`, `S_LAT`, `N_LAT`,
  `E_LONG`, `W_LONG`, `LAT_INC`, `LONG_INC`, `GS_COUNT`.
- **Longitudes and longitude shifts are positive-west** in the file (the Canadian origin
  convention): for a grid over 20°E..21°E, `W_LONG` is numerically `-20*3600` and `E_LONG` is
  `-21*3600`, and a positive longitude-shift value moves target coordinates west. Latitude is
  positive-north. Our parser converts bounds to east-positive degrees (`west < east`) and
  stores node shift values in arcseconds; `Ntv2Sample` exposes both the native
  `west_arcsec` and the east-positive convenience `east_arcsec = -west_arcsec`.
  `ntv2_forward` adds `north_arcsec/3600` to latitude and `east_arcsec/3600` to east-positive
  longitude (equivalently subtracts the positive-west value), matching PROJ/PROJ `cs2cs`
  `+nadgrids`.
- Nodes are stored row-major south→north, and east→west within each row; the parser
  normalizes internal arrays to west→east, south→north.
- `GS_TYPE` applies to header bounds/increments and shift values: `SECONDS` (×1), `MINUTES`
  (×60 to arcseconds) and `DEGREES` (×3600). Unknown units fail `Unsupported`. PROJ currently
  only accepts `SECONDS`; `MINUTES`/`DEGREES` follow the published format description and are
  unit-tested synthetically.
- Endianness: both little- and big-endian files are accepted; `NUM_OREC`/`NUM_SREC` are read
  in both byte orders and exactly one plausible interpretation (11..4096) is required;
  otherwise `BadEndian`/`BadHeader`. Truncated inputs return `Truncated`, malformed metadata
  returns `BadSubgrid`/`BadHeader`/`NonFinite`.
- Subgrid selection: all subgrids containing the point are considered with a small tolerance
  (`(lat_inc + lon_inc) * 1e-5` degrees); the deepest child wins, ties broken by smaller cell
  area, matching NTv2 parent/child nesting and PROJ `gridAt`. Parent cycles are rejected.
- Bilinear interpolation inside the containing subgrid uses the four surrounding nodes; exact
  west/south/east/north boundaries are inclusive (clamped to the last cell), with the same
  ~1e-4-cell boundary tolerance as PROJ. Points in a missing tile/coverage gap or outside all
  subgrids return `OutOfBounds`; there is no extrapolation or null fallback.
- Forward transform evaluates the grid at the source point. Inverse solves
  `source + shift(source) = target` with fixed-point iteration (24 iterations, 1e-12° /
  1e-13° residuals) seeded from one backward step; failure returns `NotConverged`.
- The node accuracy fields are parsed and bilinearly interpolated as raw values
  (`lat_accuracy`, `lon_accuracy` on nodes; `lat_accuracy_raw`, `lon_accuracy_raw` on
  samples). They are frequently `-1` or `0` in real grids and are **not** used as a policy
  accuracy claim; accuracy must come from the explicit `GridDescriptor.accuracy_m`.

### GTX vertical grids

- NOAA/NOS VDatum GTX format (as used for EGM96/EGM2008/NAVD88 geoid/height grids) and
  PROJ 9.x `src/grids.cpp` GTX reader conventions (interoperability oracle only).
- 40-byte big-endian header: float64 `lat_origin`, `lon_origin`, `lat_step`, `lon_step`, then
  int32 `rows`, `cols`; followed by big-endian float32 values, row-major south→north and
  west→east. Origins/step are checked finite and in range; `lon_origin >= 180` is shifted by
  −360° like PROJ; dimensions must be positive and match the byte length (`Truncated` if
  short, `BadDimensions` if invalid).
- GTX nodata: non-finite, `|v| > 1000`, or the official `-88.8888f` sentinel (matching PROJ's
  `isNodata`). Like PROJ's vertical interpolation, nodata taps are excluded and remaining
  bilinear weights renormalized; all four taps nodata returns `NoData`; outside
  `[west, east] × [south, north]` returns `OutOfBounds`. Exact east/north edges clamp to the
  last cell.
- **Height convention:** grid values are geoid undulation `N` in metres, positive where the
  geoid lies outside the ellipsoid (EGM96/EGM2008 convention). `h = H + N`, so
  `orthometric_from_ellipsoidal` returns `H = h - N` and `ellipsoidal_from_orthometric`
  returns `h = H + N`. This matches PROJ `cct +proj=vgridshift +grids=file.gtx` forward
  (`z -= grid_value`, ellipsoidal → orthometric) and inverse (`z += grid_value`), validated
  against `cct` 9.9.1.

## CLI (`landnav-kit`)

```text
landnav-kit geo datum <grid.gsb> <lat> <lon> [--inverse]
landnav-kit geo vertical <grid.gtx> <lat> <lon> <height_m> [--inverse]
```

- `geo datum` reads the `.gsb` file with host `.Fs`, parses with `landnav_geo.parse_ntv2`,
  applies `ntv2_forward` (or `ntv2_inverse` with `--inverse`) and prints JSON:
  `{kind, direction, in_lat, in_lon, lat, lon, north_shift_arcsec, east_shift_arcsec, gs_type,
  little_endian, subgrids}`.
- `geo vertical` reads the `.gtx` file, parses with `landnav_geo.parse_gtx`, applies
  ellipsoidal → orthometric (`H = h - N`) by default or orthometric → ellipsoidal
  (`h = H + N`) with `--inverse`, and prints JSON:
  `{kind, direction, lat, lon, input_height_m, height_m, geoid_undulation_m}`.
- Parse/interpolation failures print `error: datum error: <message>` and exit 1; `--help`
  prints the top-level usage hint. The CLI commands are one-shot validation/transform tools,
  not grid download/config management.

## Tests and validation

```sh
blood check
blood test . -k "NTv2|GTX|CRS" --show-output   # 10 pure datum/CRS tests, no external files
blood test .                                   # workspace: 295 tests
blood lint landnav-geo
blood lint landnav-raster
blood lint landnav-prep
blood lint landnav_kit
blood build landnav_kit.main -o /tmp/opencode/bin/landnav-kit
python3 tools/parity/crs_datum.py --kit /tmp/opencode/bin/landnav-kit [--skip-real | --fetch-real]
python3 tools/parity/crs_raster.py --kit /tmp/opencode/bin/landnav-kit
```

Pure tests (`datum_tests.blood`) use synthetic in-memory bytes built by the test file and
cover: big- and little-endian NTv2 equality, positive-west node/header ordering, identity and
constant-shift grids, bilinear interior points, exact boundary clamping, inverse round-trip,
`MINUTES`/`DEGREES` scaling, nested root/child selection, disjoint tile coverage gap,
parent-cycle rejection, malformed/truncated/bad-count/inverted-bounds inputs, GTX row order
and bilinear values, 0..360 origins, nodata renormalization/all-nodata/out-of-bounds,
`h = H + N` height convention, and CRS policy identity/`MissingGrid`/`Unsupported`/
`OutOfBounds`/sub-metre-claim rules. No test requires files on disk.

`tools/parity/crs_datum.py` is the optional PROJ interoperability gate (stdlib Python; skips cleanly
when `landnav-kit` or PROJ `cct` is absent). It generates big-/little-endian and nested NTv2
grids plus a GTX grid, compares forward and inverse values against PROJ `cct`
`+proj=hgridshift` / `+proj=vgridshift` (synthetic tolerances 2e-9° and 2e-4 m), and scans
standard PROJ data directories or `--grid-dir` for real `.gsb`/`.gtx` grids. Real grids are
checked at 3×3 interior points with tighter tolerances (NTv2 1e-7°, GTX 1e-5 m).

The pinned optional real-grid run (`--fetch-real`) downloads six published PROJ test-data
grids (SHA-256 pinned in the script): `ntv2_0_downsampled.gsb` (Canada NAD27/NAD83),
`BETA2007.gsb` (Germany DHDN/ETRS89), `ntf_r93.gsb` (France NTF/RGF93),
`egm96_15_downsampled.gtx` (NOAA EGM96), and PROJ's big/little-endian `test_hgrid_*.gsb`.
Result on this environment (PROJ 9.9.1 `cct`, GDAL 3.13.4): **148/148 comparisons passed**
(40 synthetic + 6 real grids × 9 points × forward/inverse = 108 real comparisons; 54 real
interior sample points). The measured real-grid maximum differences were ~3×10⁻⁸° for the
synthetic test HGRID (float32 node quantization) and ~3×10⁻¹¹° for BETA2007/ntf_r93/ntv2_0,
with EGM96 heights within ~2×10⁻⁹ m. Without network or installed grids, `--skip-real` still
passes the 40 synthetic comparisons; `--grid-dir DIR` checks any local published grids.

`tools/parity/crs_raster.py` is the pure-Python integration gate for the host wiring (17 checks):
synthetic grid + GeoTIFF fixtures exercise `warp-nad83 --grid`/`warp-utm --grid` frame
shifts (also compared to PROJ when `cct` is available) and provenance, `vertical-convert`
forward/inverse heights and metadata, GDAL `COMPOUNDCRS` recognition (when `gdalinfo` is
installed), missing-grid refusal, and `prep --only dem` consuming NTv2 + GTX config options
and writing source/converted vertical metadata (8/8 converted DEM cells match `100 + N`
within 3 mm).
