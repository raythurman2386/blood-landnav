# landnav-ingest

Pure-Blood (`caps: []`, no FFI, no runtime dependencies) ports of the `landnav-maps`
data-ingestion utilities:

- `materialize.blood` — project dataset → GeoJSON (`materialize_layer`,
  `materialize_geometry`, `attr_value`) and the pure GeoPackage writer used for contour
  layers (`gpkg_from_feature_collection`, SQLite container via `landnav-vector`:
  `gpkg_contents`, `gpkg_geometry_columns`, `gpkg_ogr_contents`, feature table, WKB
  `MultiLineString` geometry blobs with XY envelopes, and the R-tree extension:
  `gpkg_rtree_index` row, virtual/shadow tables, OGR feature-count/R-tree maintenance
  triggers and `gpkg_tile_matrix` constraint triggers).
- `arcgis.blood` — pure ArcGIS REST pagination logic: request parameter order, percent
  encoding, response validation (`error` key, `features` array sorted-key diagnostics),
  `exceededTransferLimit` top-level/`properties`, first-feature id/sha256 duplicate
  detection, page state machine and truncation/refinement errors. HTTP transport lives in
  `landnav-kit` via `curl`.
- `census.blood` + `census_geom.blood` — Thematic Census 2026 Statistical Grid: six-region
  bbox selection (all six regional SRS 100000 Albers WKT1 grids: AS, GUCNMI, HIMOI, PRUSVI,
  AK, CONUS), housing classes (`0`, `1-10`, `11-50`, `51-150`, `151+`), streaming-style
  ACLF pipe parser (drops `TOTAL`/other cells), config frame rect, regional Albers/WGS84-UTM
  reprojection (PROJ/terrio formulas + `landnav-geo` exact Transverse Mercator), polygon
  overlap with rotated cells, and GeoJSON output joining `GRID_ID`,
  `TOTAL_HOUSING`, `TOTAL_GROUP_QUARTERS`, `HU_CLASS`, `AREALAND`, `AREAWATER`,
  `STATEUSPS_LIST`, `STATEFP_LIST`, `CENTLAT`, `CENTLON`.
- `sqlite_reader.blood` — read-only SQLite 3 page reader for GeoPackages: header,
  `sqlite_master`, table scans, rowid B-tree lookups, overflow payload chains, rowid-alias
  columns, GPKG geometry decode (WKB Polygon/MultiPolygon) and R-tree node traversal.
- `json.blood` — compact serde-json-compatible UTF-8 serialization, SHA-256 hex, file-stem
  and debug-string helpers.

## CLI (`landnav-kit`)

```sh
landnav-kit materialize <area> <reference.rgis> <target-dir> [--root DIR] [--data-dir DIR]
landnav-kit fetch-arcgis <url> <W> <S> <E> <N> <out> [--root DIR]
landnav-kit census-grid [--root DIR] [--data-dir DIR] [--cache-dir DIR] <area>
```

## Tests / parity

`landnav_ingest_tests.blood` (7 tests) covers materialize conversion/GPKG encoding with
R-tree validation, ArcGIS URL/validation/pagination/duplicate/truncation logic, census
regions/classes/ACLF, rotated-cell overlap + Albers inverse/UTM, all six 2026 regional
Albers WKT1 definitions (GRS80 ellipsoid/parameter preservation, PROJ-verified
forward/inverse, non-Albers refusal), a synthetic regional HIMOI GPKG reprojection, the
CONUS synthetic GPKG+R-tree+ACLF join, and the ACLF-missing warning counter. The ZIP
reader/extractor (`landnav-export/zip.blood`) has a roundtrip/CRC test. Host parsing and
cache reuse are tested in `landnav-kit/data_cli_tests.blood`.

Committed parity gates (wired into `tools/verify_all.sh` when `landnav-maps` is present):
`tools/parity/materialize.py` matches official GeoJSON bytes and contour GPKG feature
rows/geometry blobs and R-tree extension/shadow tables/triggers/tree/bounds/bbox queries
exactly for `devils_tower`, `devils_tower_sheet`, `rapa_nui` and `stone_mountain` (plus
exit/stdout/file sets and DEM bytes); `tools/parity/arcgis.py` matches official local mock-server
request paths, queries, pagination/duplicate/truncation/error behavior and output bytes
(11 checks); `tools/parity/census.py` matches official feature count/order/properties/key order/
geometry structure exactly on `stone_mountain_thematic_prototype` (70076-byte official vs
70084-byte Blood file) with maximum coordinate difference `8.53e-14°` (~`9.5e-9 m`, within
the documented `1e-12°` tolerance) due to pure-Blood math vs glibc 1-ULP rounding, verifies
download-free symlink cache reuse, and runs a fixture-free synthetic HIMOI regional Albers
WKT probe (7 checks total). Development validation against official `landnav census-grid`
covered all six regions (AS, GUCNMI, HIMOI, PRUSVI, AK, CONUS; max ≤1.14e-13°, see
`docs/PARITY.md`).

## Limitations

- Census source CRS supports the six 2026 regional Albers WKT1 grids (AS, GUCNMI, HIMOI,
  PRUSVI, AK, CONUS; GRS80 parameters parsed from each GeoPackage's SRS 100000 WKT) and
  target CRS is WGS 84 UTM (`EPSG:326xx`/`327xx`). Non-Albers source WKT and target CRS
  outside WGS 84 UTM remain refused. Regional GPKG/ACLF fixtures are not committed; pure
  tests pin the six WKT strings, ellipsoid/parameters, round-trips and a synthetic HIMOI
  polygon reprojection.
- Contour/materialized GeoPackages include the R-tree extension/shadow tables/triggers and
  match official feature rows, WKB blobs, feature bounds and bbox query results, but
  container bytes differ from GDAL/terrio because of the fixed deterministic
  `gpkg_contents.last_change` timestamp (`2026-01-01T00:00:00.000Z`) and valid non-STR
  R-tree node clustering/numbering.
- `fetch-arcgis` transport maps network failures to `ArcGIS request failed: <url>: ...`
  (curl detail wording differs from ureq); application errors and pagination match.
- ACLF parsing scans the full text in memory; the 273 MB CONUS file runs in ~1.4 s total
  including the 2 GB GPKG read.
