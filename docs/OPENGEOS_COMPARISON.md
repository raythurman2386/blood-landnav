# OpenGeos comparison: scientific accuracy and capability audit

**Date:** 2026-12-23  
**Scope:** Open Geospatial Solutions (`opengeos`) flagship geospatial stack vs. the Blood
LandNav Field Kit (`landnav-*`, `landnav-kit`, WASM adapters, prep/QA/export pipeline).  
**Purpose:** identify where our tools are already strong, where OpenGeos is ahead, and which
gaps must be closed before calling the toolchain *scientifically complete* rather than a
cartographic field-kit vertical slice.

## 1. What “OpenGeos” is

Open Geospatial Solutions is an open-source umbrella organization (MIT-oriented, with
mixed-license components) spanning GIS applications, pure-Rust geospatial libraries, data
catalogs, Python/GeoAI tools, and QGIS/MapLibre plugins.

Most relevant to the Field Kit:

| Project | Role | Notable scale / claims |
|---|---|---|
| [`terrio`](https://github.com/opengeos/terrio) | Pure-Rust raster/vector/point-cloud I/O, CRS engine, GDAL-style ops | GeoTIFF/COG, BigTIFF, JPEG 2000, Zarr, netCDF/HDF5, GeoParquet, LAS/LAZ/COPC, 7,917-EPSG CRS tests, vertical datums and datum grids, conformance suites against GDAL/PROJ/PDAL |
| [`terrio-crs`](https://github.com/opengeos/terrio/tree/main/crates/terrio-crs) | Standalone CRS/transformation engine | EPSG/ESRI/IAU tables, PROJJSON, datum operations, coordinate epochs, NTv2/GTX/GeoTIFF grids, warnings/errors |
| [`richdem-rs`](https://github.com/opengeos/richdem-rs) | Pure-Rust port of RichDEM | Priority-Flood variants, breaching (Lindsay 2016), flat resolution, D8/D4/Rho8/Rho4/D∞/Quinn/Holmgren/Freeman/MFD, depression hierarchy, Fill-Spill-Merge, curvature/SPI/CTI/surface area; benchmarked vs C++ RichDEM with max-abs-diff tables; **GPL-3.0-only** |
| [`lidar-rs`](https://github.com/opengeos/lidar-rs) | Nested depression delineation, hydro-conditioning, LiDAR gridding, inundation | Depression hierarchies, watershed/catchment compression, Fill-Spill-Merge routing, SCS-CN runoff, rating curves, LAS/LAZ/COPC, CSF/PMF/SMRF ground classification, federal data downloads (3DEP, WBD, NHD, NWI, roads, NOAA Atlas 14) |
| [`whitebox-wasm`](https://github.com/opengeos/whitebox-wasm) / [`geolibre-rust`](https://github.com/opengeos/geolibre-rust) | Whitebox Next Gen tools compiled to WASM, plus GeoLibre tools | 733 Whitebox tools in `whitebox-wasm`; GeoLibre reports 1,060+ WASI tools across vector (313), raster (256), remote sensing (154), hydrology (100), terrain (99), LiDAR (65), conversion (49), network (26), projection (4) |
| [`GeoLibre`](https://github.com/opengeos/GeoLibre) / [`RustGIS`](https://github.com/opengeos/RustGIS) | Cloud-native GIS app / pure-Rust desktop GIS | Desktop/web/mobile/Jupyter; local-first; 1,000+ processing tools; scriptable command surface |
| [`geospatial-data-catalogs`](https://github.com/opengeos/geospatial-data-catalogs) and related catalogs | Open dataset discovery | AWS, Earth Engine, Planetary Computer, NASA CMR, STAC Index; Maxar/Planet footprints |
| `geoai`, `GeoAgent`, `segment-geospatial`, `HyperCoast` | AI/ML, agentic and hyperspectral tooling | Adjacent to the Field Kit’s deterministic cartographic scope, but part of the broader “scientific toolset” expectation |

OpenGeos is an **ecosystem**, not a single library. It should be compared to the whole
`blood-landnav` toolkit, not to one package.

## 2. Executive assessment

**Where Blood LandNav is already strong or differentiated**

- **Strict purity and determinism:** every core package is `caps: []`, no FFI, no runtime
  dependencies; only thin hosts own I/O/process. This is a stronger auditability/supply-chain
  story than the OpenGeos stacks, which depend on large Rust/Python/WASM ecosystems.
- **Land-nav-specific geodesy:** WGS 84 UTM/UPS, MGRS (from/to, precision, cell centers),
  DMS parsing/formatting, grid convergence, G–M angle/mils, and WMM2020/WMM2025 magnetic
  declination **including uncertainty** and declination SVG prongs are purpose-built. OpenGeos
  does not present an equivalent first-party geomagnetic model module among its flagship
  projects.
- **End-to-end field product parity:** exact build-command streams, sheet geometry
  (`detail`/`full`/`county`), prep stages, contour/OSM parity, science packs, GeoLibre 0.2.0
  export, field packs, provenance/license registry, `verify`, `qa`, and `summarize` are
  parity-gated against `landnav-maps` and terrio 0.15.0.
- **Validation culture:** 294 tests, 45 terrio parity fixtures, PROJ 9.9.1 geodetic accuracy
  checks, 28/28 declination SVG parity, a real 10,812×10,812 USGS 3DEP COG decoded with
  0 pixel diffs, and deterministic build/fixture gates. The terrio-compatible subset is
  unusually well pinned for its size.
- **Provenance/licensing:** the embedded source registry and commercial-use publish gate
  already follow the OpenGeos *geospatial-data-catalogs* idea, but go further into
  per-sheet provenance, license class and attribution generation.
- **Pure-Blood WASM:** geodetic and terrain/viewshed WASM modules have zero imports and no
  GDAL/PROJ dependency, matching the “runs anywhere, no native libraries” OpenGeos goal.

**Where OpenGeos is materially ahead**

1. **Coordinate systems, datums, geoid/vertical transformations and datum grids.**
2. **Independent conformance breadth and published error metrics** across formats and ops.
3. **Raster/vector/point-cloud format and cloud-native I/O breadth** (COG lazy reads,
   BigTIFF, multi-band, overviews/masks, GeoParquet, Zarr, netCDF/HDF5, LAS/LAZ/COPC).
4. **Hydrology algorithm breadth and physics** (breaching, multiple flow-direction methods,
   depression hierarchies, Fill-Spill-Merge, hydro-conditioning, inundation/rating curves).
5. **Terrain/viewshed and LiDAR tool breadth** (100s of Whitebox/GeoLibre tools, LiDAR
   ground classification, DEM/DSM/CHM, nested depressions).
6. **Authoritative data acquisition and catalogs** (3DEP/1 m LiDAR, WBD, NHD, NWI, NLCD/
   land cover, NOAA Atlas 14, STAC/cloud catalogs).
7. **Scientific packaging:** Zenodo DOIs, `CITATION.cff`, explicit publications/citations,
   conformance reports, benchmark scripts and documented tolerances.

## 3. Capability comparison

| Area | Blood LandNav today | OpenGeos reference | Assessment |
|---|---|---|---|
| **Geodesy / projections** | WGS 84 UTM/UPS, MGRS, DMS, convergence, G–M, WMM2025 + 1σ; PROJ-compatible exact TM; pure NTv2/GTX grid engine + CRS/vertical policy wired into grid-backed raster warp, `vertical-convert`, GeoTIFF vertical/compound keys and `prep` config; legacy NAD83↔WGS84 null/Hawaii kept for parity; six Census Albers grids → UTM; **no general EPSG catalog, auto-downloaded geoid models or time-dependent datums** | `terrio-crs`: EPSG v13.108, ESRI, IAU; 89/117 PROJ conformance methods (28 explicitly refused); all 7,917 EPSG CRSs GDAL 3.13 transforms from/to WGS84 within **1 cm**; 99% between CRSs within **1 m**; NTv2/GTX/GeoTIFF grids, vertical CRSs/geoid models, coordinate epochs; 727/732 PROJ height points over 604 pairs; 31k geographic CRS chains | **Major gap** for sub-metre/scientific positioning. Our specialized land-nav math is strong; global datum/vertical handling is not. |
| **Raster I/O** | Classic single-band GeoTIFF (Uncompressed/Deflate/LZW, predictor 1/2/3, PixelIsPoint), HGT, VRT/mosaic helpers, strict subset parity; **no BigTIFF, multi-band, overviews, COG lazy reads, JPEG/WebP/JPEG-XL/LERC/ZSTD, masks, scale/offset, Zarr/netCDF/HDF5** | `terrio`: COG read/write + range reads, BigTIFF, JPEG 2000/XL, LERC, ZSTD, masks, overviews (area-matched valid-area overviews), multidimensional/netCDF/HDF5/GeoZarr, STAC, point clouds; conformance vs GDAL 3.13 | **Major gap** in interoperability and large/remote workflows. Our subset is accurate and well-tested for LandNav prep, not general scientific raster I/O. |
| **Terrain metrics** | Hillshade, slope, aspect, TRI, TPI, roughness, science hillshade/curvature/TPI/SPI/CTI/fill depth; Horn/ZeVenbergen–Thorne; parity vs terrio/GDAL | `richdem-rs`: slope/aspect, total/plan/profile curvature, SPI/CTI, surface area, perimeter, multiple flow accumulation; Whitebox/GeoLibre ~99 terrain tools incl. geomorphometry, filters | **Partial**: core derivative suite is sound and parity-pinned, but breadth and geomorphometric options are narrower. |
| **Viewshed** | Single-observer NORMAL/DEM/GROUND + cumulative; observer/target heights, max distance, curvature coefficient; GDAL Wang edge recurrence; parity vs terrio 0.15 | `terrio` viewshed/cumulative viewshed validated against GDAL 3.13 on 15 real-USGS cases (exact except 1e-8-pixel geotransform allowance); Whitebox/GeoLibre viewshed tools | **Partial/near-parity**, but our test oracle stops at terrio 0.15; need independent GDAL 3.13 + richer validation and explicit nodata semantics. |
| **Hydrology** | Priority-Flood + 1e-4 m epsilon, D8 steepest descent, Strahler streams, watershed labeling + sliver BFS merge, TWI/HAND, buffer warp, stats; official Rust parity | `richdem-rs`: Priority-Flood (Barnes/Zhou/Wei, +epsilon), breaching (Lindsay complete/selective/constrained), flat resolution, D8/D4/Rho8/Rho4/D∞/Quinn/Holmgren/Freeman/MFD, depression hierarchy, Fill-Spill-Merge; C++ RichDEM golden fixtures + benchmark max-diff. `lidar-rs`: nested depressions, hydro-conditioning/culverts, SCS-CN, rating curves, inundation mass balance | **Significant gap** for scientific hydrology. D8+fill is adequate for cartographic streams, not for flow-path/accumulation/inundation decisions. |
| **Vector/topology** | Contours, polygonize, compact GeoJSON, pure SQLite/GPKG writer with R-tree; OSM vectorization; no general overlay/buffer/dissolve/validity/repair; area formula is a naive antimeridian planar sum | `terrio`: GeoParquet/FlatGeobuf/PMTiles/MVT, topology ops (buffer/overlay/dissolve/validity/repair/clean/simplify/coverage), SQL subset, streaming large layers, GPKG validation/repack, spatial indexing; validated vs GDAL/GEOS/JTS | **Major gap** for vector analysis/topology; our GPKG writer is narrow but valid for its purpose. |
| **LiDAR/point clouds** | None | `terrio` LAS/LAZ/COPC/EPT/PLY/E57, tiling, PDAL-style filters (SMRF, CSF, PMF, outlier, HAG), `lidar-rs` ground classification, DTM/DSM/CHM, nested depressions | **Out of scope today**; important if “scientific terrain” includes modern 1 m LiDAR rather than 10–30 m DEMs. |
| **Remote sensing / AI** | None (deterministic cartography only) | GeoAI, segment-geospatial, HyperCoast, geoai-rs, Earth Engine/STAC tooling | Legitimately **out of scope** for this toolkit; should be stated explicitly, not implied. |
| **Data acquisition** | USGS 3DEP, Copernicus GLO-30/90, SRTM, OSM API/Overpass, Census grid, ArcGIS fetch; local caches; `curl` host fetches | Broad catalogs (AWS/EE/Planetary Computer/STAC), `lidar-rs` federal download suite (3DEP 1/10/30 m DEMs + LiDAR point clouds, WBD, NHD, NWI, roads, NOAA Atlas 14), Cloud-native streaming | **Partial**: DEMs + OSM are adequate for sheet art; authoritative hydro/land-cover/wetlands/LiDAR are missing. |
| **Provenance / reproducibility** | Source registry, license classes + commercial gate, sheet/delivery catalog, provenance JSON, deterministic ZIP/checksums, portabilize, build fixtures, parity gates | `PROCESSING_HISTORY` preservation, CRS/grid versions, published conformance reports, benchmarks, Zenodo DOIs, `CITATION.cff`, explicit algorithm publications/credits | **Different strengths.** Our license/provenance gate is strong; we lack standardized output metadata, citations/DOIs and independent conformance publication. |
| **Platform / runtime** | Pure Blood `caps: []`, deterministic, 294 tests, native CLI + zero-import WASM; tiny dependency surface | Rust + Python + JS/WASM + Tauri/MapLibre/DuckDB; very large ecosystem, much broader reach, heavier supply chain | **Our advantage** in auditability and purity; **their advantage** in reach and interoperability. |

## 4. What we should absolutely have (prioritized)

These are ordered by scientific risk. The first four are non-negotiable if outputs are
presented as scientific rather than illustrative cartography.

### P0 — correctness blockers

1. **Vertical datum/geoid awareness and transformation**
   - **Now:** explicit vertical CRS metadata (`vertical_epsg`/citation/units) and GTX
     conversion are implemented in `landnav-raster`/`landnav-kit vertical-convert`/`prep`
     (`prep.dem.vertical*`), with source tags for SRTM/USGS/Copernicus and typed refusal on
     missing/out-of-grid grids; configs still do not auto-download geoid grids, and mixed
     source DEMs without explicit conversion remain a user responsibility.
   - **Need:** represent horizontal + vertical CRS explicitly (compound CRS), apply a geoid
     model (e.g. EGM2008/PROJ grids, NAVD88 via VERTCON/grid) or refuse unsupported vertical
     transformations; record vertical CRS, geoid model name/version, epoch and conversion in
     every raster/sidecar. See terrio-crs roadmap: PROJ grids, compound CRS (`EPSG:4326+5773`),
     vertical transforms, 727/732 PROJ height checks.
   - **Acceptance:** NAVD88↔EGM2008/ellipsoid test within 1 cm of PROJ/GDAL with same grids;
     mismatched vertical CRS merge is refused by default.

2. **Horizontal datum grid shifts / general CRS policy**
   - **Now:** pure NTv2 grid engine + CRS policy is wired into `warp-nad83 --grid`,
     `warp-utm --grid` and `prep.dem.horizontal_grid`, requiring an explicit matching grid
     with declared accuracy; legacy null/Hawaii paths remain the default only when no grid is
     supplied. Still no EPSG catalog, GeoTIFF grids/NADCON5 or automatic grid acquisition.
   - **Need:** a datum-operation registry that either performs the correct grid transformation
     (NADCON5/NTv2/GTX) or clearly marks/refuses non-metre-accurate fallbacks. Don’t silently
     call a null transform “WGS 84”. Use terrio-crs/GDAL/PROJ results as acceptance oracle
     (1 cm from/to WGS 84; <1 m pairwise).
   - **Acceptance:** CONUS NAD83(2011)→WGS 84(ITRF) point set within 1 cm of PROJ; refusal or
     explicit warning when a needed grid is absent.

3. **Valid masks and nodata correctness end-to-end**
   - **Now:** explicit valid masks, internal GeoTIFF mask IFDs, band scale/offset,
     NaN/numeric-nodata/mask holes across warp/terrain/viewshed/hydro/analysis/prep;
     viewshed treats numeric nodata as transparent holes by default (legacy elevation mode
     is explicit opt-in). External `.msk` sidecars and gap-fill remain future work.
   - **Need:** mask-aware `Raster` (internal mask / `.msk` / NaN / nodata), scale/offset
     unpacking, propagate masks through warp/terrain/viewshed/hydro; **nodata cells must
     never act as barriers, valleys or 0 m**. Document/allow GDAL-compatible legacy behavior
     only as an explicit opt-in.
   - **Acceptance:** tests with holes, NaN, numeric nodata sentinels, scale/offset rasters;
     nodata never contributes to gradients/flow/visibility; parity with GDAL mask reads
     (`read_window_f64` style) on real USGS/Sentinel rasters.

4. **Independent conformance and uncertainty reporting**
   - **Now:** `tools/scientific-conformance/` provides an independent 56-check analytic/
     differential harness (54 PASS, 0 FAIL, 2 SKIP) plus 148 real/synthetic PROJ datum-grid
     checks and a raster/prep integration gate; uncertainty budgets/tolerances are published
     in `docs/SCIENTIFIC_CONFORMANCE.md` and `docs/CRS_DATUM.md`. Hydrology still lacks an
     independent flow-accumulation oracle (richdem convention SKIP).
   - **Need:** CI conformance suite against **independent** references: GDAL 3.13, PROJ 9.x,
     C++ RichDEM / Whitebox / GRASS/richdem-rs, with max/RMS errors and documented tolerances
     per op; analytic test surfaces (planes, cones, pits, saddle, ridge, single-cell spikes);
     property/metamorphic tests (rotation/translation invariance, monotone threshold changes,
     mass conservation); fuzzing for binary parsers; published conformance table. OpenGeos’
     terrio/richdem-rs sets the bar with reproducible benchmark scripts and max-abs-diff
     tables.
   - **Acceptance:** every numerical op has at least one independent oracle + analytic test;
     CI publishes a conformance report with tolerances and known differences.

### P1 — needed for a credible scientific toolkit

5. **Output metadata/provenance standard**
   - Every GeoTIFF/GeoJSON/GPKG should carry: full WKT/PROJ CRS, vertical CRS/geoid model,
     units, source IDs + acquisition/snapshot dates + checksums, algorithm names/versions/
     parameters, software version, processing history/timestamps, license/attribution.
   - Add a machine-readable STAC-like item/sidecar (and `CITATION.cff`/DOI + algorithm
     references). Preserve `PROCESSING_HISTORY` on read/write like terrio.
   - Our existing `dem_source.json`, hydro/terrain stats and provenance registry are good
     seed data—promote them into a uniform metadata contract.

6. **Hydrology methods, hydro-conditioning and validation**
   - For map streams D8+epsilon is acceptable only when documented; add optional D∞/MFD
     (and/or breaching) and validate against independent implementations and authoritative
     hydrography (NHD/WBD where available).
   - If flood/inundation/ponding is ever claimed, depression hierarchy + Fill-Spill-Merge +
     mass-balance/rating-curve tests are required (see richdem-rs/lidar-rs).
   - Always report threshold/buffer sensitivity (e.g. 0.2 vs 0.5 vs 1.0 km²) and never
     present OSM-derived streams as authoritative drainage.

7. **Authoritative data adapters and versioning**
   - Prefer authoritative datasets for science: USGS 3DEP DEM/LiDAR, NHD flowlines, WBD
     watersheds, NWI wetlands, NLCD/WorldCover land cover, NOAA Atlas 14 rainfall, Census
     TIGER; keep OpenStreetMap for culture/roads with explicit fitness caveats.
   - Add checksums, snapshot dates, retry/fallback provenance, and cache invalidation keyed by
     source version + query hash (we already hash OSM queries; extend to DEM/land cover).

8. **Geodesic measurement and vector topology**
   - Replace/document naive antimeridian polygon area; expose ellipsoidal area/length
     (Karney) and CRS-aware planar vs geodesic modes. Add polygon validity/repair and basic
     overlay/buffer/dissolve if vector analysis is in scope; validate like terrio vs GEOS/JTS.

9. **Raster/format interoperability for real scientific inputs**
   - At least: COG lazy range reads/writes, BigTIFF, multi-band, overviews, masks,
     scale/offset, JPEG/WebP/ZSTD/LERC; if remote sensing is in scope add Zarr/netCDF/HDF5/
     GeoParquet/FlatGeobuf/STAC. Otherwise state clearly that the kernel is a LandNav sheet
     subset and use terrio for anything outside it.

10. **Viewshed/terrain verification expansion**
    - Pin viewshed against GDAL 3.13 (not only terrio 0.15) on real USGS DEMs, including
      nodata holes, curvature/refraction values, observer height datum (ground vs DEM),
      max-distance crop, cumulative spacing; document Earth-curvature/refraction formula.
    - Add slope/aspect/curvature conventions (units, Horn vs Zevenbergen–Thorne, edge/nodata
      policy) to machine-readable output metadata.

### P2 — scope expansions (only if the product claims full geospatial science)

11. **LiDAR/point cloud pipeline** — LAS/LAZ/COPC reading, ground classification, DTM/DSM/CHM,
    breaklines/hydro-conditioning; OpenGeos `lidar-rs`/`terrio` are the reference.
12. **Remote sensing / multidimensional / AI** — multi-band spectral indices, Zarr/netCDF,
    STAC time cubes, GeoAI segmentation/classification. This is a different product; do not
    claim it implicitly.
13. **Broad tool count** — OpenGeos’ 733–1,060 tools are breadth, not per-tool proof of
    accuracy. Prefer a smaller, independently validated, cited set over matching tool counts.

## 5. Licensing and implementation cautions

- **`richdem-rs` is GPL-3.0-only.** Do not copy or link its code into this MIT repository.
  Use C++ RichDEM/richdem-rs only as an external test oracle, or implement algorithms from
  the published papers with fresh Blood code and citations.
- **`lidar-rs` is MIT but links `richdem` GPL-3.0**; check obligations before redistributing
  binaries.
- `terrio` is MIT with third-party/MPL/Apache components and derived GDAL/PROJ/PDAL code;
  preserve `NOTICE`/`LICENSE-THIRD-PARTY` if borrowing code or data. Prefer using terrio as a
  host-side cross-check/oracle rather than embedding it into the pure `caps: []` kernel.
- `whitebox-wasm` is dual MIT/Apache-2.0 with vendored Whitebox crates. Again, benchmark and
  cite; don’t assume per-tool scientific validation because a tool exists.

## 6. Recommended sequence

1. **Correctness guardrails (small, immediate):**
   - Add mask/nodata validity to `Raster`/`DemGrid`; make viewshed refuse or mask nodata by
     default (explicit legacy flag for GDAL parity).
   - Add vertical datum metadata + explicit refusal when mixing datums or when a needed
     geoid/grid is absent.
   - Add `CITATION.cff`; expand each output’s JSON sidecar to include CRS WKT/vertical CRS,
     sources, dates, checksums, algorithm versions and parameters.
2. **Conformance harness v2:**
   - Standalone differential tests vs GDAL 3.13, PROJ 9.x, C++ RichDEM/Whitebox on real
     fixtures; publish max/RMS error tables; add fuzzing and analytic DEM suite.
3. **Datum/geoid engine:**
   - Pure-Blood grid reader (NTv2/GTX/GeoTIFF) + bilinear interpolation + vertical CRS
     composition; start with CONUS NAVD88/NAD83 and global EGM2008/EGM96, benchmarked vs
     PROJ/GDAL. Add explicit unsupported-operation errors.
4. **Hydrology upgrade:**
   - Add breaching and D∞/MFD options with independent validation; keep D8+fill as a
     documented cartographic default; add NHD/WBD cross-checks where available.
5. **Interoperability/data:**
   - COG lazy window reads, masks/overviews/BigTIFF, multi-band; authoritative data adapters
     (NHD/WBD/NWI/NLCD/3DEP LiDAR) with versioned snapshot metadata; STAC/catalog integration.

## 7. Sources

Accessed 2026-12-23:

- OpenGeos organization and project index: <https://opengeos.org/> and
  <https://github.com/opengeos>
- `terrio` README, conformance and ROADMAP:
  <https://github.com/opengeos/terrio>,
  <https://raw.githubusercontent.com/opengeos/terrio/main/ROADMAP.md>
- `terrio-crs` README:
  <https://raw.githubusercontent.com/opengeos/terrio/main/crates/terrio-crs/README.md>
- `richdem-rs` README (algorithms, golden tests, C++ parity and benchmarks, GPL-3.0):
  <https://github.com/opengeos/richdem-rs>
- `lidar-rs` README (nested depressions, inundation, LiDAR, federal downloads):
  <https://github.com/opengeos/lidar-rs>
- `geolibre-rust` README (WASI tools, catalogs, tool categories):
  <https://github.com/opengeos/geolibre-rust>
- `whitebox-wasm` README (733 tools, GeoTIFF/COG, limits):
  <https://github.com/opengeos/whitebox-wasm>
- `GeoLibre`, `RustGIS`, `geospatial-data-catalogs`:
  <https://github.com/opengeos/GeoLibre>,
  <https://github.com/opengeos/RustGIS>,
  <https://github.com/opengeos/geospatial-data-catalogs>
- Local Blood LandNav docs: `docs/ARCHITECTURE.md`, `docs/GEODETIC.md`,
  `docs/RASTER.md`, `docs/TERRAIN.md`, `docs/PREP.md`, `docs/PARITY.md`,
  `docs/QA.md`.
