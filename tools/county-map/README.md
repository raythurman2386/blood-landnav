# County map planner and validator

Tools for keeping county-sized LandNav sheets correct for any county extent.
The Blood `county` sheet profile takes `frame_size_km: [width_km, height_km]`
and derives the page, frame position, collar, page orientation, corner labels
and grid alignment.

**Scope:** `sheet_profile: "county"` is a Blood extension. Canonical
`landnav-maps` Python and Rust validation currently accepts only `detail` and
`full`, so county configs are not portable to those pipelines. The generated
config also targets US county sheets using UTM and USGS 3DEP/NAVD88 notes.

## Planning

```bash
python3 tools/county-map/plan_county.py plan \
  --boundary boundaries/<county>.geojson \
  --name "<County Name>" --scale 100000 --margin-km 0.5
```

Use `--zone N` or `--south` to override the automatic UTM zone/hemisphere.

What the planner guarantees:

- **UTM zone/hemisphere** selected from the boundary's geographic mean;
  WGS 84 UTM forward/inverse math is pure Python and was verified against PROJ
  9.9.1 `cs2cs` to sub-millimetre forward and <1e-8° inverse differences on
  sample CONUS/European points (not an automated test). Norway/Svalbard UTM
  exceptions and antimeridian-crossing counties are not handled automatically;
  pass `--zone`/`--south` for those cases.
- **Frame edges always sit on the half-kilometre grid** (`n + 0.5` km), so
  1 km grid lines never coincide with the neatline and edge labels stay clean.
- **Every boundary vertex is inside the frame** with at least `margin_km`
  clearance (computed from the actual projected polygon vertices, not just a
  lon/lat bbox). Densify very sparse boundaries beforehand if exact segment
  containment is required.
- **Frame size and scale are exact in UTM grid kilometres:** frame km =
  frame mm × scale / 1,000,000. The page is derived from the frame; a minimum
  400 mm page width lets the collar stay free of collisions for small counties,
  and the frame is centred horizontally when the page is wider than the frame.
  Page orientation is derived as `portrait` when the page is taller than wide.
- **Prep bbox covers the full UTM frame**, including edge curvature, while
  snapping to 1° DEM tile seams where possible so a frame just inside a seam
  does not pull in an unnecessary extra DEM tile.
- **RustGIS 8192-pixel map-frame limit:** reports `max_safe_dpi` and
  `recommended_dpi`. Exporting above `max_safe_dpi` clips the right side of the
  map frame; the validator fails that render.
- **Size-aware mode:** counties that fit a practical single sheet at 1:100,000
  return a `single` plan; oversized counties return an `atlas` plan of
  1:50,000 portrait full sheets (22 × 28 km, 480 × 640 mm page) with a computed
  row/column grid whose union covers every county vertex and whose sheet edges
  are all half-km aligned. Atlas planning is currently planning-only;
  `write-config` supports single-sheet plans.

`write-config` can emit a single-sheet `areas/<slug>.json`, querying the BGS
WMM service for the centre and the Blood CLI for MGRS/convergence. It requires
network access for the WMM query. Pass `--date YYYY-MM-DD` to pin the WMM
reference date (default: January 1 of the current year); the exact date is
stored in `declination.date` and its year in `declination.year`. Run
`declination` and `prep`/`build` afterward as usual.

```bash
python3 tools/county-map/plan_county.py write-config \
  --boundary boundaries/<county>.geojson --slug <slug> \
  --name "<County Name>" --title "<TITLE>" --subtitle "<SUBTITLE>" \
  --interval 20 --index-levels 100,200 \
  --kit /path/to/landnav-kit --out areas/<slug>.json
```

## Validation

```bash
python3 tools/county-map/plan_county.py validate \
  --config areas/<slug>.json --root . \
  --boundary boundaries/<county>.geojson \
  --kit /path/to/landnav-kit \
  --png maps/<slug>_full.png --dpi 250
```

Checks: zone/CRS consistency, `county` profile + `frame_size_km`, half-km frame
edges, UTM inverse centre, county-inside-frame margin, corner DMS precision
(≤ 0.06″), prep bbox covering the frame, layer files present/non-empty, Blood
`geo audit`, Blood `verify` (accepting the single expected `hillshade off` failure when
`relief.transparency < 100`), MGRS centre square, convergence and G-M angle consistency,
render dimensions vs page mm/DPI, and no blank columns/rows inside the rendered map frame.

The final render check requires **Pillow** (for example `/usr/bin/python3` on
this host; the default `python3` may not have it). Passing `--png` without
Pillow, or without `--dpi`, fails validation rather than silently skipping the
check. This check catches both data gaps and the RustGIS 8192-pixel clipping
problem; never ship a `full.png` that fails it.

## Tests

```bash
python3 -m unittest discover -s tools/county-map -p 'test_*.py' -v
```

Five unit tests cover UTM round-trips, DMS round-trips, single-plan invariants
across county sizes, automatic atlas switching, and a Choctaw regression check
when the adjacent `choctaw-county-map` fixture is present (skipped otherwise).
