# landnav-vector

Pure-Blood (`caps: []`, no FFI, no runtime dependencies) vector output helpers matching
terrio 0.15.0 / GDAL: marching-squares contour extraction, 4/8-connected raster
polygonization, compact GeoJSON serialization, and a pure SQLite 3 / GeoPackage writer.
Hosts own file I/O; all functions take/return values and bytes.

## Layout

| File | Contents |
|---|---|
| `types.blood` | `Vec2`, `LineFeature`, `ContourLayer`, `PolygonFeature`, `PolygonLayer`, `ContourOptions` (interval/offset/levels/field/layer/nodata/ignore_nodata), `PolygonizeOptions` (field/layer/connectedness8/ignore_nodata), `VectorError` |
| `contour.blood` | `contour_raster(r, opts) -> ContourLayer` and `contour_dem_grid(g, transform, epsg, opts) -> ContourLayer`: terrio/GDAL line generation, 1e-6 exact-level perturbation, nodata square subdivision, fixed saddle connectivity, segment merge and per-row emission order |
| `polygonize.blood` | `polygonize_raster(r, opts) -> PolygonLayer`: union-find region labels, pixel-corner boundary tracing with GDAL's turn rule (4- or 8-connected), exterior/hole ring classification |
| `geojson.blood` | `polygon_layer_geojson(layer) -> str`, `contour_layer_geojson(layer) -> str` (compact feature collections) |
| `gpkg.blood` | `contour_layer_gpkg(layer) -> Vec<u8>`, `contour_gpkg(r, opts) -> Vec<u8>`: write-only GeoPackage for contour line layers (`fid`, `geom`, `ID`, `ELEV`); SRS table with WGS 84/4326 and fallback `LOCAL_CS` for other EPSG codes; empty `gpkg_extensions` (no RTree) |
| `sqlite.blood` | General pure SQLite 3 writer: `SqlValue`, `SqlIndex`, `SqlTable`, `push_varint`, `encode_record`, `write_sqlite` (4096-byte pages, rollback journal, table B-trees, overflow chains, single-page indexes, `sqlite_master`) |
| Tests | `contour_tests.blood` (11), `polygonize_tests.blood` (6), `gpkg_tests.blood` (4): 21 tests total |

## Parity

- Contour/polygonize output is pinned to terrio/GDAL semantics in the pure tests.
- `landnav-kit contours` uses `contour_gpkg`; committed `parity/contours.py` gates 58/58
  unique current-config contour GeoPackages in the `landnav-maps` working set (schema,
  features, attributes and geometry blobs exact; 66 config outputs, 3 unreferenced legacy
  files ignored). The CLI also supports a second index-level GeoPackage via
  `--index-levels`/`--index-out`.
- Hydro/analysis use `polygonize_raster` for watershed/depression polygons; see
  [`docs/OSM_VECTOR.md`](../../docs/OSM_VECTOR.md).

## CLI

```sh
landnav-kit contours <input.tif> --interval 20 --out contours20.gpkg
landnav-kit contours <input.tif> --levels 5,15,35 --out levels.gpkg \
  [--index-levels 100,200 --index-out index.gpkg] [--field ELEV] [--layer contour] \
  [--nodata V] [--ignore-nodata]
```

`--interval`/`-i` or `--levels`/`-fl` is required; `--out`/`-o` is required; `--index-levels`
and `--index-out` must be given together; `--nodata` and `--ignore-nodata` are mutually
exclusive. GeoJSON output is available through the library serializers; the CLI writes GPKG.

## Limitations

- GeoPackage support is **write-only** and only for contour line layers; there is no GPKG
  reader, polygon/tile table output, RTree spatial index, attribute beyond `ID`/`ELEV`, or
  general-purpose SQLite database API beyond the writer primitives reused by `gpkg.blood`.
- GeoJSON is compact output only; there is no GeoJSON/GeoPackage/Shapefile reader.
- `ContourOptions.offset` exists in the API, but the kit CLI fixes it to 0 and does not expose
  `--offset`; `--field` affects the GeoJSON property name while the GPKG writer uses the fixed
  `ID`/`ELEV` columns.
- Classic single-band rasters only (through `landnav-raster`); non-finite/nodata handling
  follows terrio/GDAL flags.

```sh
blood test .               # workspace: 239 tests (this package: 21)
blood lint landnav-vector
```
