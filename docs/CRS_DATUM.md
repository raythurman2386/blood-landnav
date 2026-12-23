# CRS, datum grids and vertical datums (`landnav-geo`)

Pure-Blood (`caps: []`) horizontal/vertical datum transformation primitives added to the root
`landnav-geo` package: `datum_grid.blood`, `vertical_datum.blood` and `crs_policy.blood`, with
tests in `datum_tests.blood`. This page documents the API, sign/unit conventions, citations,
scope and what is **not yet wired** into the raster/prep pipeline.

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

**Not yet wired** (documented limitations, not silently claimed):

- `packages/landnav-raster/warp.blood` and `packages/landnav-prep` still use their existing
  NAD83→WGS 84 null-outside-Hawaii / Hawaii-Helmert subset; they do not load NTv2/GTX grids or
  change GeoTIFF metadata/vertical CRS tags. No DEM prep output applies geoid shifts yet.
- This is **not** a full EPSG catalog (no 7,000-CRS table). Supported named datums are
  `WGS 84`, `NAD83`, `NAD83(HARN)`, `NAD83(2011)`, `NAD83(CSRS)`, `ETRS89`, `Other`, and
  vertical datums are ellipsoidal, `NAVD88`, `EGM96`, `EGM2008`, `Other`.
- Only NTv2 (`GS_TYPE` `SECONDS`, `MINUTES`, `DEGREES`) and GTX grids are parsed. GeoTIFF
  grid formats, NADCON5 `.b`, `.las`/`.los` grids, velocity/epoch/deformation models,
  time-dependent datums, NAD83↔WGS84 7-parameter Helmert fallbacks, and on-the-fly vertical
  datum combinations not represented by a supplied GTX grid are refused (`Unsupported` /
  `MissingGrid`), not approximated.
- Grid files are supplied by the host as bytes (`parse_ntv2` / `parse_gtx`); the pure package
  has no file or network I/O. Each CLI call reads one grid file; there is no grid download or
  caching yet.
- No raster, vector, or GeoTIFF metadata integration: this is the pure transformation engine
  and policy gate that a future raster/prep integration should call.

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
blood test . -k "NTv2|GTX|CRS" --show-output   # 9 new pure tests, no external files
blood test .                                   # workspace: 286 tests
blood lint landnav-geo
blood lint landnav_kit
blood build landnav_kit.main -o /tmp/opencode/bin/landnav-kit
python3 parity/crs_datum.py --kit /tmp/opencode/bin/landnav-kit [--skip-real]
```

Pure tests (`datum_tests.blood`) use synthetic in-memory bytes built by the test file and
cover: big- and little-endian NTv2 equality, positive-west node/header ordering, identity and
constant-shift grids, bilinear interior points, exact boundary clamping, inverse round-trip,
`MINUTES`/`DEGREES` scaling, nested root/child selection, disjoint tile coverage gap,
parent-cycle rejection, malformed/truncated/bad-count/inverted-bounds inputs, GTX row order
and bilinear values, 0..360 origins, nodata renormalization/all-nodata/out-of-bounds,
`h = H + N` height convention, and CRS policy identity/`MissingGrid`/`Unsupported`/
`OutOfBounds`/sub-metre-claim rules. No test requires files on disk.

`parity/crs_datum.py` is the optional PROJ interoperability gate (stdlib Python; skips cleanly
when `landnav-kit` or PROJ `cct` is absent). It generates big-/little-endian and nested NTv2
grids plus a GTX grid, compares forward and inverse values against PROJ `cct`
`+proj=hgridshift` / `+proj=vgridshift` (tolerances 2e-9° and 2e-4 m), and scans standard PROJ
data directories or `--grid-dir` for real `.gsb`/`.gtx` grids and cross-checks their interior
center points when PROJ can read them. On this environment PROJ 9.9.1 `cct`/`cs2cs` exist under
`/home/raymondthurman/.local/bin` (GDAL 3.13.4 installed nearby) but no published PROJ grid
files are installed under `/usr/share/proj`; the synthetic cross-check passes 40 comparisons
(big/little-endian NTv2 + nested subgrid + GTX, forward and inverse), and sampled ad-hoc
`cs2cs` NAD27→NAD83 values match the same synthetic grid to its printed 1e-10° precision.
