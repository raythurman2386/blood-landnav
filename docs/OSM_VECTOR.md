# OSM, vector, contours and GeoPackage

This page covers `landnav-vector` and `landnav-osm`, both pure (`caps: []`) packages.
Full API listings are in [`packages/landnav-vector/README.md`](../packages/landnav-vector/README.md)
and [`packages/landnav-osm/README.md`](../packages/landnav-osm/README.md).

## `landnav-vector`

- **Contours**: `contour_raster(raster, ContourOptions)` and
  `contour_dem_grid(grid, transform, epsg, opts)` port terrio 0.15.0 / GDAL 3.13
  `gdal_contour` line generation: interval or fixed levels, offset (API only; CLI fixes 0),
  `1e-6` exact-level perturbation, nodata square subdivision, fixed saddle connectivity,
  segment merging and per-row emission order. Line features have sequential `id` (from 0),
  `elev`, and coordinates transformed to the raster CRS.
  - `ContourLayer` carries `layer_name`, `field_name`, optional `epsg`, features and bounds.
  - GeoJSON serializers: `contour_layer_geojson`, `polygon_layer_geojson` (compact, one
    feature per line).
- **Polygonize**: `polygonize_raster(raster, PolygonizeOptions)` matches `gdal_polygonize`:
  union-find labels, GDAL corner turn rule, 4- or 8-connectedness, nodata handling
  (`ignore_nodata`), simple exteriors and holes, closed rings. Used by hydro watersheds and
  analysis depression polygons.
- **GeoPackage writer**: pure SQLite 3 writer (`sqlite.blood`: 4096-byte pages, rollback
  journal, table B-trees, overflow pages, single-page indexes, multi-page `sqlite_master`,
  rootpage-0 virtual-table/trigger entries via `SqlSchemaEntry`/`write_sqlite_with_schema`).
  `contour_layer_gpkg(layer)` / `contour_gpkg(raster, opts)` write one contour line layer:
  `gpkg_spatial_ref_sys`, `gpkg_contents`, `gpkg_ogr_contents`, `gpkg_geometry_columns`,
  empty `gpkg_tile_matrix_set`/`gpkg_tile_matrix`, `gpkg_extensions` with the
  `gpkg_rtree_index` row, feature table with `fid`, `geom` (GPKG header + WKB LineString +
  XY envelope), `ID`, `ELEV`, `sqlite_sequence`, and the R-tree spatial index
  (`rtree.blood`): `rtree_<layer>_geom` virtual table, `_rowid`/`_node`/`_parent` shadow
  tables with a packed bottom-up tree of fixed 1228-byte nodes (max 51 cells, root nodeno 1,
  outward-rounded float32 bounds), OGR feature-count triggers, seven official R-tree
  maintenance triggers, and ten `gpkg_tile_matrix` constraint triggers. Empty layers emit
  an empty level-0 root node. SRS defaults to EPSG:4326 with WGS 84 WKT; other codes are
  stored with a `LOCAL_CS` fallback definition. The writer uses a fixed deterministic
  `gpkg_contents.last_change` timestamp (`2026-01-01T00:00:00.000Z`); packed R-tree node
  clustering/numbering is valid but differs from official STR packing (feature bounds and
  bbox query results match).

CLI:

```sh
landnav-kit contours <input.tif> --interval 20 --out contours20.gpkg
landnav-kit contours <input.tif> --levels 5,15,35 --out levels.gpkg \
  [--index-levels 100,200 --index-out index.gpkg] \
  [--field ELEV] [--layer contour] [--nodata V] [--ignore-nodata]
```

`--interval`/`-i` or `--levels`/`-fl` is required; `--out`/`-o` required;
`--index-levels` and `--index-out` must be paired; `--nodata` and `--ignore-nodata` cannot
be combined. Short aliases: `--field`/`-a`, `--layer`/`--nln`. Output is a Deflate-free
classic GPKG container (bytes written directly).

`tools/parity/contours.py` gates 72/72 unique current-config committed contour GPKGs in the
`landnav-maps` set (schema/features/attributes/geometry blobs exact; R-tree extension row,
shadow-table/trigger schema, packed tree validity, feature bounds and 8 bbox queries
validated; 80 config outputs, 3 unreferenced legacy maps files ignored). Package tests: 24
(11 contour, 6 polygonize, 7 GPKG/SQLite).

Limits: write-only GeoPackage for contour lines only; no GPKG/GeoJSON/Shapefile reader, no
polygon/tile GPKG output, no generic SQLite read/update beyond the writer primitives.
R-tree is emitted with valid packed nodes; node clustering and container bytes differ from
GDAL/terrio, and `gpkg_contents.last_change` is the fixed deterministic timestamp above
rather than the current time. Classic single-band raster input only; `landnav-kit contours`
writes GPKG (GeoJSON is library-only).

## `landnav-osm`

Pure parser/planner/vectorizer matching the `landnav-maps` Rust OSM pipeline. No network or
filesystem capability; `landnav-kit` owns reads/writes, `osm` cache commands, and the live
Overpass/core-API fetchers used by `prep` (`http_host.blood`, `prep_run.blood`, via host
`curl`).

- **JSON**: ordered `JVal`/`JField` DOM, strict `jval_parse`, accessors, Python-compatible
  number formatting, `repr`/`str`/truthiness and `py_dumps` (spaces + `ensure_ascii`).
- **XML**: `parse_osm_xml` scans OSM `<node>/<way>/<nd>/<tag>` data in document order,
  decodes XML attributes/entities (named and numeric), and updates duplicate ids in place.
  `merge_parsed_documents`/`merge_xml_documents`/`OsmAccumulator` preserve first-insertion
  order.
- **Planning**: endpoints (`api.openstreetmap.org` core API, three Overpass fallbacks),
  tile keys/filenames, `five_by_five_tiles`, recursive `split_tile` (SW, SE, NW, NE order),
  URL encoding and SHA-1; config `prep.bbox`/`military_extra`/`veg_tags`/`split_queries`/
  `railway`/`sites` handling; `osm_groups` in canonical order (lines, water, veg, buildings,
  places, peaks, optional sites); `overpass_query`/`overpass_part_filename`/
  `plan_overpass`; `plan_fetch`; `plan_core_collect` with cache/oversize/split ops (max split
  depth 5 for core API, 12 in the import-cache host walk); Overpass reply dedupe and cache
  JSON builders.
- **Vectorization**: `is_military` (tag key starts with `military`, or value contains
  `barracks`/configured `military_extra` substrings), `build_lines_layers` (five layers:
  `roads_major`, `roads_local`, `trails`, `streams`, `railway`), `build_area_layer`
  (`veg`→`forest`, `water`, `buildings` polygons; `places`, `peaks`, `sites` points with
  official center/averaging rules), `vectorize_caches`/`vectorize_single`.

CLI:

```sh
# Cache -> GeoJSON
landnav-kit osm vectorize --root <landnav-maps> <slug> [--out <dir>]
landnav-kit osm vectorize --area <data-dir> --config <area.json> [--out <dir>]

# osm_api_*.xml tiles -> os_*.json caches
landnav-kit osm import-cache --root <landnav-maps> <slug> [--out <dir>]
landnav-kit osm import-cache --area <data-dir> --config <area.json> [--out <dir>]
```

`osm vectorize` always writes the five line GeoJSONs, then present area caches in order
`veg`, `water`, `buildings`, `places`, `peaks`, `sites` (default output = area directory).
`osm import-cache` determines a root tile from cached leaf XML or config bbox, walks 5×5
tiles/splits, merges nodes/ways, and writes the seven `os_*.json` caches, preserving existing
valid caches.

Committed gate `tools/parity/osm.py` validates 244/244 committed `os_*.json` caches byte-exact
and 388/388 vectorized GeoJSON layers exact: 382 byte-exact and 6 `sites.geojson` files
differ only within 1e-12° (≤2 ULP in Python-compensated averaged `sites` points; observed
max 1.42e-14°). Tests: 12.

Limits: the pure `landnav-osm` package performs no network fetch (plans/URLs only); live
Overpass/core-API acquisition lives in host `landnav-kit` (`prep` with `prep.osm` modes
`core_api|overpass|overpass+core_api`, retries/endpoint fallback/splitting/cache reuse via
`curl`), with deterministic mock-HTTP coverage in `tools/parity/live_prep.py`. `import-cache`
reads local XML caches only; XML scanner is OSM-specific, not a full XML/DTD parser; JSON
cache parser expects `{"elements": [...]}`; GeoJSON output is compact and no input
GeoJSON/OSM reader exists. `tools/parity/prep.py` additionally checks XML-only cache replay for
four areas and cache/vector behavior in `tools/verify_all.sh`.

```sh
blood test .         # workspace: 295 tests (vector 24, osm 12)
blood lint landnav-vector
blood lint landnav-osm
```
