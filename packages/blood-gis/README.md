# blood-gis

Pure-Blood GIS core foundation ("BloodGIS"): explicit CRS/vertical metadata, validated
geometry primitives, planar and geodesic measures, and a deterministic project/layer/feature
model. Part of the [LandNav Field Kit documentation](../../docs/README.md); plan, accuracy
charter and licensing audit in [`docs/BLOOD_GIS_PLAN.md`](../../docs/BLOOD_GIS_PLAN.md).

- **Boundary**: `caps: []`, no FFI, no filesystem/stdio/network access, no runtime
  dependencies (`verify` is test-only). Hosts own all I/O.
- **Tests**: 11 package tests (`blood_gis_tests.blood`), fixed analytic/published reference
  values, no external tools required.

## Modules

| File | Contents |
|---|---|
| `json.blood` | Ordered `JVal` DOM, strict JSON parser (surrogate pairs, duplicate-key rules), deterministic compact serializer |
| `types.blood` | `GisError` variants and human-readable messages |
| `crs.blood` | `HorizontalCrs`, `VerticalCrs` (`ellipsoidal`/`orthometric`/`unknown`), compound `Crs`, `wgs84_crs`, `projected_crs`, validation, exact-match checks, JSON |
| `geodesy.blood` | WGS 84 constants, Vincenty (1975) inverse, antimeridian-safe Chamberlain–Duquette spherical ring area (mean/authalic radius) |
| `geometry.blood` | `Point`, `BBox`, `Geometry` (`Point`/`LineString`/`Polygon`+holes), coordinate/ring/topology validation, self-intersection, planar/geodesic length/area, deterministic GeoJSON interop |
| `model.blood` | `Project`, `Layer`, `Feature`, `Field`/`FieldType`, `Attr`/`AttrValue`, `Provenance`, schema `blood-gis/0.1`, deterministic save/parse/validate, attribute filters and bbox selection |

## Accuracy rules enforced

- Explicit horizontal CRS (authority/code/name/kind/units/axes/datum) **and** explicit
  vertical CRS (kind/datum/geoid model) on every project/layer. Orthometric vertical CRS
  requires a non-empty geoid model; missing/contradictory metadata fails.
- No silent datum fallback: `require_same_crs` compares exact horizontal + vertical
  metadata; `CrsMismatch` and `VerticalDatumMismatch` are distinct errors.
- Planar measurements refuse geographic CRS (`PlanarMeasurementOnGeographic`); geodesic
  measurements require an explicit WGS 84 geographic CRS
  (`GeodesicMeasurementNeedsWgs84`).
- Every project/layer requires provenance/license (`source`, `license`, `attribution` non-
  empty; URL, acquisition date, checksum and processing fields present).
- Geometry validation: finite CRS-range coordinates, closed rings, minimum vertex counts,
  self-intersection (line/ring), hole containment and non-overlap; features validated
  against field types/nullability with unique ids and unique field names.

## API highlights

```blood
namespace blood_gis

// CRS and vertical policy
pub fn wgs84_crs() -> Crs
pub fn projected_crs(authority: str, code: u32, name: str, datum: str) -> Crs
pub fn validate_crs(c: Crs) fails { GisError }
pub fn require_same_crs(a: Crs, b: Crs) fails { GisError }
pub fn is_wgs84_geographic(c: Crs) -> bool

// Geometry + measures
pub fn validate_geometry(g: Geometry, crs: Crs) fails { GisError }
pub fn planar_length(g: Geometry, crs: Crs) -> f64 fails { GisError }
pub fn planar_area(g: Geometry, crs: Crs) -> f64 fails { GisError }
pub fn geodesic_length(g: Geometry, crs: Crs) -> f64 fails { GisError }
pub fn geodesic_area(g: Geometry, crs: Crs) -> f64 fails { GisError }
pub fn vincenty_inverse(lon1: f64, lat1: f64, lon2: f64, lat2: f64) -> GeodesicInverse fails { GisError }
pub fn spherical_ring_area_m2(ring: Vec<Point>, radius_m: f64) -> f64
pub fn geometry_to_geojson(g: Geometry) -> JVal
pub fn geometry_from_geojson(v: JVal) -> Geometry fails { GisError }
pub fn geometry_bbox(g: Geometry) -> BBox fails { GisError }

// Project model
pub fn project_save(p: Project) -> str fails { GisError }
pub fn project_parse(text: str) -> Project fails { GisError }
pub fn validate_project(p: Project) fails { GisError }
pub fn query_filter(l: Layer, field_name: str, op: FilterOp, value: AttrValue) -> Vec<Feature> fails { GisError }
pub fn select_bbox(l: Layer, bbox: BBox) -> Vec<Feature> fails { GisError }
```

Coordinates use `Point { x, y }`: for geographic CRS `x=longitude`, `y=latitude` in degrees;
for projected CRS linear CRS units. Polygon rings are closed; `Polygon(exterior, holes)`.

## Reference values and limitations

- **Vincenty (1975) inverse** (`geodesy.blood`, WGS 84): Flinders Peak → Buninyong
  test line = **54,972.271 m** (test tolerance 2 mm); 1° latitude at equator = 110,574.388558 m,
  1° longitude at equator = 111,319.490793 m; antimeridian `(179°,0)→(-179°,0)` equals the
  direct `2°` separation. Longitude differences are wrapped. Non-convergent/near-antipodal
  pairs fail explicitly with `AntipodalOrNonConvergent`; coincident points return 0 m.
- **Chamberlain & Duquette (2007) spherical area**: antimeridian-safe (longitude steps
  wrapped). Mean-radius 1°×1° square at the equator = **12,363,718,145.179935 m²**
  (`spherical_ring_area_mean_m2`, matching `landnav-geo`); WGS 84 authalic-sphere value =
  **12,363,711,861.059435 m²**. `geodesic_area` is a spherical authalic approximation (not
  exact ellipsoidal geodesic polygon area; documented limitation, error well under 1%).
- **Planar measures** are shoelace / Euclidean in projected CRS units and reject geographic
  CRS; polygon perimeter includes holes.
- **GeoJSON interop** supports Point/LineString/Polygon with holes only; no Multi*,
  GeometryCollection, Z/M, CRS objects or FeatureCollection wrapper (project JSON is the
  deterministic layer/project document).
- **JSON** is a self-contained deterministic compact serializer; non-finite numbers are
  refused on parse and serialize as `null` only for raw `JVal.Float` if constructed
  directly. Project parsing validates schema `blood-gis/0.1` strictly.
- **No coordinate transforms, datum registry, geoid grids, spatial index, overlay/buffer**
  or file I/O yet; see phases 1–5 in [`docs/BLOOD_GIS_PLAN.md`](../../docs/BLOOD_GIS_PLAN.md).
- **Provenance** fields for project/layer are required in validation: `source`, `license`,
  `attribution` non-empty; `source_url`, `acquisition_date`, `checksum`, `processing` may be
  empty strings but must exist.

## Citations and license

Fresh MIT Blood code; algorithms implemented from published formulas:

- T. Vincenty, "Direct and Inverse Solutions of Geodesics on the Ellipsoid with Application
  of Nested Equations", *Survey Review* 23(176), 1975, 88–93.
- R. G. Chamberlain & W. H. Duquette, "Some Algorithms for Polygons on a Sphere", JPL
  Memorandum, 2007.

No GPL or third-party code is included. MIT license; see root `LICENSE`, `NOTICE`,
`THIRD_PARTY_NOTICES.md` and [`docs/BLOOD_GIS_PLAN.md`](../../docs/BLOOD_GIS_PLAN.md) for
the licensing audit.

## Validation

```sh
blood check
blood test .               # workspace: 287 tests (this package: 11)
blood lint blood-gis       # 0 findings
```
