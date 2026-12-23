# BloodGIS plan: pure-Blood GIS core foundation

**Status:** Phase 0 foundation implemented in [`packages/blood-gis`](../packages/blood-gis/README.md)
(`blood-gis`, `caps: []`, no FFI, no runtime dependencies). This page defines the architecture,
accuracy charter, licensing audit and phased roadmap for growing it from the existing LandNav
Field Kit vertical slice into a general, accuracy-first GIS project. Planned phases below are
not implemented unless explicitly marked as current.

## 1. Position in the workspace

The existing workspace is a terrio-compatible vertical slice for `landnav-maps` sheet
production (geodesy, raster/DEM prep, terrain/viewshed, hydro, OSM/contours, build/verify,
exports, QA). BloodGIS is a separate, general-purpose core foundation that those tools can
later stand on; it is intentionally **not** bound to any map sheet config, CLI command or
external binary.

```text
blood-gis (pure core, caps: [], no runtime deps)
├── json.blood      ordered JSON DOM, strict parser, deterministic compact serializer
├── types.blood     GisError + explicit failure messages
├── crs.blood       horizontal/vertical CRS descriptors, validation, no-fallback rules, JSON
├── geodesy.blood   Vincenty inverse (WGS 84) + antimeridian-safe spherical ring area
├── geometry.blood  Point/LineString/Polygon(holes), validation, planar/geodesic measures,
│                   self-intersection, bounds, deterministic GeoJSON interop
└── model.blood     Project/Layer/Feature/Field/AttrValue/Provenance, deterministic
                    save/parse/validate, attribute filters, bbox selection
```

Hosts own all I/O. The current `packages/landnav-kit` stays the only native host for the
LandNav pipeline; a future BloodGIS host (or new `landnav-kit` subcommands) should wire file
reads/writes, HTTP/curl, format codecs and process calls around this pure core. Existing pure
packages such as `landnav-raster`, `landnav-vector`, `landnav-osm`, `landnav-ingest` and
`landnav-export` remain independent, tested building blocks, not implicit dependencies of
`blood-gis`.

### Layered architecture (target)

1. **CRS and vertical policy** — horizontal CRS descriptor (authority/code/name/datum/kind/
   axis order/units), vertical CRS descriptor (kind/datum/geoid model), compound CRS,
   explicit compatibility checks. Phase 0 implements the descriptors and exact-match policy;
   registry, WKT/PROJJSON, datum-operation registry and geoid grids are later phases.
2. **Geometry and measurement** — validated Points, LineStrings, Polygons with holes,
   self-intersection/bounds/topology checks, planar and geodesic measures, deterministic
   GeoJSON. Phase 0 implements point/line/polygon with holes, planar measures on projected
   CRS, Vincenty WGS 84 length, antimeridian-safe spherical/authalic area and GeoJSON.
3. **Project/layer/feature model** — field schemas, typed attributes, layer CRS + vertical
   metadata, provenance/license, deterministic document save/parse/validate, attribute
   filters and bbox selection. Phase 0 implements all of this with schema `blood-gis/0.1`.
4. **Spatial predicates and indexing** — point-in-polygon, segment/polygon intersection,
   bbox queries (present), then a pure R-tree/STR index and nearest-neighbour queries.
5. **I/O through hosts** — pure codecs for GeoJSON/GeoPackage/GeoParquet/GeoTIFF/COG etc.;
   hosts supply byte buffers and file paths. Phase 0 has GeoJSON geometry/project JSON only
   and no file I/O.
6. **Validation and conformance** — reference-value tests, property/metamorphic tests,
   independent differential oracles (PROJ/GDAL/GEOS/GeographicLib/PostGIS) run externally in
   development/CI, never linked into the `caps: []` core.

## 2. Accuracy charter

These are hard rules for every BloodGIS module, host adapter and test.

### 2.1 Explicit CRS and vertical CRS

- Every layer and project stores an explicit horizontal CRS (`authority`, `code`, `name`,
  `kind`, `units`, `axis0`, `axis1`, `datum`) and an explicit vertical CRS (`authority`,
  `code`, `name`, `kind`, `datum`, `geoid_model`).
- Geographic horizontal CRS must be degree units with longitude, latitude axis order;
  projected CRS must use a declared linear unit (metre etc.). Missing or contradictory
  metadata is refused (`GisError.InvalidCrs`), never guessed.
- Vertical kind is `ellipsoidal`, `orthometric` or explicit `unknown`. Orthometric heights
  require an explicit geoid model (e.g. `GEOID18`, `EGM2008`); `unknown` is allowed only as
  an explicit declaration and never treated as ellipsoidal/orthometric.
- BloodGIS phase 0 supports exact CRS equality only (`require_same_crs`). Layers whose
  horizontal CRS or vertical CRS/geoid differ from the project CRS are rejected with
  `GisError.CrsMismatch` or `GisError.VerticalDatumMismatch`.

### 2.2 No silent datum fallbacks

- No implicit "NAD83 = WGS 84", no identity fallback when a grid/geoid is absent, no
  "null transform" labelled as WGS 84. Any future datum operation must be named, versioned,
  cite its source grid/model and either succeed with the required resource or fail/refuse.
- Mixed vertical CRSs (e.g. NAVD88 orthometric + WGS 84 ellipsoidal + EGM2008/EGM96) must be
  refused by default in merge, overlay and raster comparison operations. Explicit conversion
  metadata (model name/version, epoch, source grid checksum) belongs in provenance.
- Geodesic functions only run on explicitly identified WGS 84 geographic CRS
  (`GeodesicMeasurementNeedsWgs84` otherwise); planar measures refuse geographic CRS
  (`PlanarMeasurementOnGeographic`) so degrees are never reported as metres.

### 2.3 Measurement clarity and published formulas

- **Planar length/area**: in projected CRS linear units; shoelace area (absolute exterior
  minus holes), perimeter including holes. Explicitly planar, no geodesic correction.
- **Ellipsoidal length**: Vincenty (1975) inverse on WGS 84, longitude differences wrapped
  to (-180, 180] for antimeridian safety. Documented limit: ~0.5 mm away from antipodal /
  near-antipodal pairs, where iteration may not converge; those pairs fail explicitly with
  `GisError.AntipodalOrNonConvergent` instead of returning a bad guess. Coincident points
  return distance 0. The cited test vector is Flinders Peak -> Buninyong 54,972.271 m.
- **Geodesic polygon area**: Chamberlain & Duquette (2007) spherical line integral with
  wrapped longitude steps (antimeridian-safe), evaluated on the WGS 84 authalic sphere
  (radius 6,371,007.1809 m) for `geodesic_area`; `spherical_ring_area_mean_m2` exposes the
  mean-radius variant matching `landnav-geo` for cross-checks. Limitation: this is a
  spherical-area approximation, not the exact ellipsoidal geodesic polygon algorithm
  (Karney 2013); expected error is well under 1% and is documented in the package README.
  Self-intersecting rings are undefined; use `validate_geometry` first.
- All coordinates and measurements must be finite; NaN/Infinity fail rather than serialize
  as null or propagate.

### 2.4 Provenance and license metadata

- Every project and every layer requires `source`, `license` and `attribution` (non-empty)
  plus `source_url`, `acquisition_date`, `checksum` and `processing` fields (may be empty
  strings when not applicable, but must be present in the document). Validation refuses
  incomplete provenance with `GisError.ProvenanceMissing`.
- Every saved layer/project must be reproducible from its own JSON document plus validated
  inputs; feature ids are unique per layer, field names unique per layer, layer names unique
  per project.
- Provenance must record vertical CRS/geoid, source snapshot/checksum, algorithm names and
  versions/parameters when outputs are derived. Datasets whose license cannot be determined
  are not admitted.

### 2.5 Validation and deterministic serialization

- Coordinates are validated against CRS bounds; rings must be closed (`RingNotClosed`),
  have >= 4 vertices (`TooFewPoints`), be non-degenerate and non-self-intersecting
  (`SelfIntersection`); holes must lie strictly inside the exterior and not intersect each
  other (`HoleOutsideExterior`); LineStrings reject consecutive duplicates and
  self-intersection.
- Attribute values must match schema types; null only when `nullable`; unknown or duplicate
  attributes fail (`UnknownField`, `DuplicateField`, `ValueTypeMismatch`).
- JSON is ordered and compact with fixed key insertion order; round-tripping
  `project_parse(project_save(p))` reserializes byte-identically. Error paths never emit
  partial documents.
- Tests use fixed published/analytic reference values and explicit failure cases; no test
  requires GDAL/PROJ/terrio or any external tool.

## 3. Licensing audit

This repository is **MIT** (`LICENSE`). All integrated or adapted code must be compatible
with MIT redistribution and must keep copyright/license notices in `NOTICE`,
`THIRD_PARTY_NOTICES.md` and `LICENSES/` (see `AGENTS.md`).

### 3.1 Allowed to integrate, borrow or reimplement (with notices/citations)

| Source / kind | License / status | What may be used | Obligation |
|---|---|---|---|
| Our own new Blood code | MIT | all of `blood-gis` | SPDX header, MIT `LICENSE` |
| MIT / Apache-2.0 / BSD-2/3-Clause code | permissive | code/adaptations after review | preserve copyright + license text; add to `THIRD_PARTY_NOTICES.md`, `LICENSES/`, `NOTICE`; avoid Apache patent/notice conflicts and check trademark clauses |
| Public-domain / U.S. Government works | e.g. NOAA/NCEI WMM coefficients, USGS/Census data | data tables/models after verifying status | attribution and provenance in `NOTICE`/layer metadata |
| MIT-licensed `terrio` / `terrio-crs` | MIT (contains unrelated MPL-2.0/Apache-2.0 parts) | behavior references/algorithms for permissively licensed pieces; use as external oracle | keep `LICENSES/terrio-MIT.txt` and notices if adapting; do not pull MPL/Apache pieces without their notices; prefer oracle-only |
| MIT-licensed `landnav-maps` reference | MIT | behavior parity reference | preserve notices where adapted |
| MIT-style GDAL / PROJ | MIT-style | behavior/formulas behind existing modules, external differential oracle | keep `GDAL-MIT.txt`, `PROJ-MIT.txt`, notices |
| `world_magnetic_model` | MIT OR Apache-2.0 | WMM evaluation reference | notices in `LICENSES/` (selected MIT) |
| `mgrs-convert` | MIT OR Apache-2.0 | MGRS behavior/oracle | notices in `LICENSES/` (selected MIT) |
| Published algorithms/papers | facts/formulas; implement fresh code | Vincenty 1975; Chamberlain & Duquette 2007; Karney 2011/2013; Snyder; Barnes/Priority-Flood etc. | cite paper/DOI in module docs and package README; do not copy GPL implementation text |

BloodGIS phase 0 was written fresh in Blood and implements the published Vincenty (1975) and
Chamberlain–Duquette (2007) formulas with citations; no third-party source was copied into
`packages/blood-gis`.

### 3.2 Explicitly excluded / constrained (do not copy into this MIT repo)

- **`richdem-rs` is GPL-3.0-only.** Do not copy, translate, link or embed its code in this MIT
  repository or binaries. If used at all, run it only as an external, separately installed
  test oracle; implement any algorithm from the published paper in fresh Blood code with
  citation and independent validation.
- **`lidar-rs` is MIT but links `richdem` (GPL-3.0).** Do not redistribute binaries or link
  the GPL part; check obligations before using any component.
- **`whitebox-wasm` / `geolibre-rust`** are dual MIT/Apache-2.0 with vendored Whitebox
  crates and large tool sets. Do not assume per-tool validation; if borrowing code, audit
  actual vendored licenses/notices (and any copyleft dependencies) first; otherwise benchmark
  and cite as external reference. Tool counts (733–1,060) are not accuracy evidence.
- **`terrio` / `terrio-crs`** are MIT overall but include third-party MPL-2.0/Apache-2.0 and
  GDAL/PROJ/PDAL-derived components. Do not copy those parts without preserving their
  notices and checking MPL file-level copyleft obligations; keep the pure `caps: []` kernel
  free of large vendored code.
- **OpenGeos ecosystem projects** have mixed licenses; check each repository's `LICENSE` and
  `NOTICE` before use. `GeoLibre`/`RustGIS`/catalogs/`geoai` are not dependencies of
  BloodGIS. External data catalog entries retain their own dataset licenses and must be
  recorded in layer provenance.
- **Any GPL/AGPL/LGPL-only code or data** must not enter this repository. LGPL-only code
  requires legal review and is excluded by default.
- **Unclear or unlicensed snippets/datasets** are rejected; record a decision in this audit
  before adding anything new.

## 4. Phased roadmap from the current repo to BloodGIS

### Phase 0 — Foundation (current, implemented)

- New pure package `packages/blood-gis` wired into `workspace.blood`, linted by CI and
  `tools/verify_all.sh`, documented in package README and this plan.
- Implemented: explicit CRS/vertical descriptors and validation, no-fallback compatibility
  checks, ordered JSON DOM/parser/serializer, geometry primitives with validation and
  self-intersection/bounds/topology checks, planar measures, Vincenty inverse, antimeridian-
  safe spherical/authalic area, deterministic GeoJSON, project/layer/feature model with
  schemas/attributes/provenance, deterministic save/parse/validate, attribute filters and
  bbox selection.
- Acceptance: `blood check`, workspace tests (old + 11 new), `blood lint blood-gis` clean.

### Phase 1 — CRS registry and explicit transformations (next)

- Pure WKT1/WKT2/PROJJSON parse/serialize for the descriptor model; small curated CRS
  registry (WGS 84, NAD83(2011), UTM zones, UPS, common regional Albers/Lambert, compound
  geographic+vertical CRS) embedded as permissive data.
- Datum-operation registry with explicit operations and refusal when a grid/model is
  missing; no identity fallback labelled WGS 84.
- Pure readers for NTv2/GTX/GeoTIFF grids + bilinear interpolation, starting with CONUS
  NAD83(2011)<->WGS84(ITRF) and NAVD88/geoid EGM2008/EGM96/EGM84 grid metadata; numeric
  validation against PROJ/GDAL external oracles within documented tolerances.
- Acceptance: explicit operation reachable for each supported pair; mismatched pair refused
  with actionable error; conformance table committed.

### Phase 2 — Host I/O adapters and formats

- Pure GeoJSON FeatureCollection/Project read/write; GeoPackage read/write for points,
  lines, polygons and schema/provenance metadata (reuse/coordinate with `landnav-ingest`/
  `landnav-vector` SQLite/GPKG writers, keeping them decoupled).
- Host boundary: a thin host capability package (or `landnav-kit` subcommands) owns files,
  paths, stdio, HTTP via `curl` and checksumming; core takes bytes/strings only.
- Optional raster/vector I/O interfaces designed so formats (FlatGeobuf, GeoParquet, COG,
  GeoTIFF single/multi-band) plug in as pure codecs behind host-provided byte ranges.
- Acceptance: round-trip tests on committed small fixtures; no runtime deps; explicit
  unsupported-feature errors.

### Phase 3 — Spatial predicates, validity and indexing

- Robust segment/ring predicates, point-in-polygon with boundary semantics, polygon-polygon
  overlap/containment, bbox index (pure R-tree/STR), spatial join/selection.
- Validity checker and repair helpers (self-intersection, duplicate/collinear vertex
  cleanup, hole nesting) with deterministic reporting; overlay/buffer/dissolve later.
- Property/metamorphic tests (rotation/translation, antimeridian split/merge, monotonic
  queries) and differential checks vs GEOS/JTS/PostGIS external oracles.
- Acceptance: deterministic index/query tests; invalid geometry repair cases documented.

### Phase 4 — Measurement and geodesic upgrade

- Exact ellipsoidal geodesic polygon area/direct/inverse (Karney 2013 series) with explicit
  convergence/antipodal handling, plus optional great-ellipse/rhumb helpers.
- Vertical/geoid conversion once Phase 1 grids exist; explicit vertical CRS propagation
  through every layer/feature/derived product.
- Validate against GeographicLib/PROJ/GDAL on published point/line/polygon suites; publish
  max/RMS error thresholds.
- Acceptance: replace spherical approximation where exactness is required while keeping the
  documented formula tests; no regression in `caps: []` purity.

### Phase 5 — Scientific raster/vector conformance and catalogue

- Mask/validity propagation, scale/offset, multi-band/multi-dimensional support through
  optional pure codecs; authoritative source adapters with snapshot/checksum/license
  metadata; STAC-like sidecar and processing history.
- Published conformance report, citation metadata (`CITATION.cff`, algorithm references),
  fuzzing for JSON/binary parsers, property tests for every numeric operation.
- Acceptance: every numeric/geometric op has analytic + reference tests and documented
  tolerance; independent oracle runs are reproducible scripts (not runtime dependencies).

### Non-goals / guardrails

- Do not edit `/mnt/development/landnav-maps`; keep the existing LandNav pipeline parity
  gates intact while adding BloodGIS.
- Do not add GPL code, opaque binaries, network calls or runtime dependencies to the pure
  core. Do not claim planned features in README/docs as available.
- Prefer a small, independently validated, cited set of algorithms over matching external
  tool counts.
