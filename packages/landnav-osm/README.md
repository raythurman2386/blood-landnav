# landnav-osm

Pure-Blood (`caps: []`, no FFI, no runtime dependencies) port of the `landnav-maps` OSM
pipeline: OSM XML parsing, cache/Overpass/core-API planning, XML merge and cache
filtering/building, military filtering, and byte-compatible GeoJSON vectorization. No network
or filesystem access lives here; planning returns URLs/plans and the `landnav-kit` host
reads/writes cache files.

## Layout

| File | Contents |
|---|---|
| `types.blood` | `OsmError` and `OsmError.message` |
| `json.blood` | Ordered `JVal`/`JField` DOM + strict parser `jval_parse`, accessors/updates (`jget`, `jget_str/f64/bool`, `jset`, `jtruthy`), Python-compatible number/`repr`/JSON formatting (`py_float_str`, `rust_f64_str`, `fixed6`, `py_repr`, `jpy_str`, `py_dumps`) |
| `xml.blood` | `XmlNodeData`, `XmlWayData`, `ParsedXml` (first-insertion ordered, duplicate ids replaced in place), `parse_osm_xml` with XML attribute/entity decoding |
| `cache.blood` | Endpoint/tag/split constants; `Tile`, `tile_key`, `tile_filename`, `tile_api_url`, `five_by_five_tiles`, `split_tile`; URL encoding and `sha1_hex`; `config_bbox`, `config_military_extra`; `GroupSpec`, `OverpassPart`, `OverpassLayerPlan`, `OverpassPlan`, `overpass_bbox`, `osm_groups`, `overpass_query`, `overpass_part_filename`, `plan_overpass`, `config_osm_mode`, `standard_cache_names`, `all_caches_present`; `FetchPlan`/`plan_fetch`; `CoreOp`/`CorePlan`/`plan_core_collect`; `OsmAccumulator`, `merge_parsed_documents`, `merge_xml_documents`; `CacheSets`/`filter_caches`, `CacheFile`/`build_cache_files`, `cache_ok_value/text`, `parse_cache_elements`, `dedupe_overpass_replies`, `overpass_part_json`, `overpass_cache_json` |
| `vectorize.blood` | `GeoLayer { name, content }`, `is_military`, `build_lines_layers` (`roads_major`, `roads_local`, `trails`, `streams`, `railway`), `build_area_layer` (`veg` → `forest`, `water`, `buildings`, `places`, `peaks`, `sites`), `vectorize_caches`, `vectorize_single` |
| Tests | `landnav_osm_tests.blood` (12 tests) covering JSON, XML, merge, tile/fetch/Overpass plans, core split planning, dedupe and vectorization |

## CLI (`landnav-kit`)

```sh
# Cache JSON -> GeoJSON layers (os_*.json -> *.geojson)
landnav-kit osm vectorize --root /mnt/development/landnav-maps rapa_nui [--out DIR]
landnav-kit osm vectorize --area data/rapa_nui --config areas/rapa_nui.json [--out DIR]

# Merge osm_api_*.xml tiles -> os_*.json caches
landnav-kit osm import-cache --root /mnt/development/landnav-maps rapa_nui [--out DIR]
landnav-kit osm import-cache --area data/rapa_nui --config areas/rapa_nui.json [--out DIR]
```

`osm vectorize` always emits the five line layers from `os_lines.json` (possibly empty), then
area layers present in the data directory in canonical order `veg`, `water`, `buildings`,
`places`, `peaks`, `sites`. `osm import-cache` walks the 5×5 tile grid (recursively splitting
tiles up to depth 12 when leaf XML caches exist), merges nodes/ways in document order, and
writes the seven `os_*.json` caches; existing valid cache files are preserved unless they are
malformed/missing.

## Parity and limitations

- Verified against `landnav-maps`: 195/195 `os_*.json` cache files byte-exact; 305/311
  committed GeoJSONs byte-exact, with the remaining six differing only by ≤2 ULP in
  Python-compensated averaged `sites` points (recorded in [`AGENTS.md`](../../AGENTS.md)).
- Planning/URL/query functions match the canonical Python/Rust ordering and hashing
  (Overpass part filenames `os_<name>_<i>_<sha1-10>.json`), but this package performs no
  network requests and does not implement the actual fetch/download loop; `import-cache`
  reads local cached XML only.
- XML parser covers OSM `<node>/<way>/<nd>/<tag>` data and common entities/numeric references;
  it is not a general XML parser (no DTDs/namespaces/comments semantics beyond scanning).
- GeoJSON output is compact Python-style JSON; no GeoJSON/OSM reader beyond the cache parser.

```sh
blood test .               # workspace: 223 tests (this package: 12)
blood lint landnav-osm
```
