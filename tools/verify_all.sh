#!/usr/bin/env bash
# Full local verification for the Blood LandNav Field Kit workspace.
# Run from anywhere with the Blood 0.0.29 toolchain on PATH (see README/AGENTS):
#   export PATH=/tmp/opencode/blood-toolchain:/tmp/opencode/clang-root/bin:$PATH
#   export LD_LIBRARY_PATH=/tmp/opencode/clang-root/usr/lib64
#   export BLOOD_CC=/tmp/opencode/clang-root/bin/clang
#   export HOME=/tmp/opencode/blood-home
# Optional:
#   LANDNAV_MAPS_ROOT=/path/to/landnav-maps   # skipped cleanly when areas/ is absent
#   LANDNAV_VERIFY_TMP=/path/to/verify-tmp    # scratch outputs
#   LANDNAV_VERIFY_SKIP_SLOW=1                # skip the two slowest optional gates
#                                             # (QA parity + field-pack export section)
set -euo pipefail
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"
tmp=${LANDNAV_VERIFY_TMP:-/tmp/opencode/landnav-verify}
mkdir -p "$tmp/bin"

echo "== blood check =="
blood check
echo "== blood test . =="
blood test .
echo "== lints =="
for pkg in landnav-geo landnav-geo.wasm landnav-raster landnav-terrain landnav-viewshed landnav-build landnav-vector landnav-osm landnav-hydro landnav-analysis landnav-verify landnav-export landnav-qa landnav-prep landnav-ingest blood-gis landnav_kit landnav-kit-wasm blood_rustgis_plugin; do
  blood lint "$pkg"
done

echo "== builds =="
blood build landnav_kit.main -o "$tmp/bin/landnav-kit"
blood build adapters/landnav-geo-wasm --target wasm32-unknown-unknown --emit cdylib -o "$tmp/bin/landnav_geo.wasm"
blood build adapters/landnav-kit-wasm --target wasm32-unknown-unknown --emit cdylib -o "$tmp/bin/landnav_kit.wasm"

echo "== terrio parity: native CLI =="
python3 tools/terrio-parity/compare.py run \
  --cmd "$tmp/bin/landnav-kit {subcommand} {args} {input} {output}" \
  --out-dir "$tmp/kit-cli-out" | tail -n 3

echo "== demo smoke (WASM strict) =="
node demo/smoke.js --strict --out "$tmp/kit-wasm-out"

maps_root=${LANDNAV_MAPS_ROOT:-/mnt/development/landnav-maps}
skip_slow=${LANDNAV_VERIFY_SKIP_SLOW:-0}
if [ -d "$maps_root/areas" ]; then
  echo "== build command parity =="
  python3 tools/parity/build_commands.py --kit "$tmp/bin/landnav-kit" --root "$maps_root" | tail -n 2
  echo "== project verification parity =="
  python3 tools/verify/parity.py --kit "$tmp/bin/landnav-kit" \
    --root "$maps_root" --work "$tmp/verify-parity" | tail -n 4
  echo "== contour/GeoPackage parity =="
  python3 tools/parity/contours.py --kit "$tmp/bin/landnav-kit" \
    --landnav-maps "$maps_root" --work "$tmp/gates-contours"
  echo "== OSM cache/vector parity =="
  python3 tools/parity/osm.py --kit "$tmp/bin/landnav-kit" \
    --landnav-maps "$maps_root" --work "$tmp/gates-osm"
  echo "== offline prep parity =="
  python3 tools/parity/prep.py --kit "$tmp/bin/landnav-kit" \
    --landnav-maps "$maps_root" --work "$tmp/gates-prep"
  echo "== analysis stage parity =="
  python3 tools/parity/analyses.py --kit "$tmp/bin/landnav-kit" \
    --landnav-maps "$maps_root" --work "$tmp/gates-analyses"
  echo "== geo audit/declination parity =="
  python3 tools/parity/geo_declination.py --kit "$tmp/bin/landnav-kit" \
    --landnav-maps "$maps_root" --work "$tmp/gates-geo-declination"
  echo "== materialize parity =="
  python3 tools/parity/materialize.py --kit "$tmp/bin/landnav-kit" \
    --landnav-maps "$maps_root" --work "$tmp/gates-materialize"
  echo "== ArcGIS fetch parity =="
  python3 tools/parity/arcgis.py --kit "$tmp/bin/landnav-kit" \
    --landnav-maps "$maps_root" --work "$tmp/gates-arcgis"
  echo "== census grid parity =="
  python3 tools/parity/census.py --kit "$tmp/bin/landnav-kit" \
    --landnav-maps "$maps_root" --work "$tmp/gates-census"
  echo "== live prep OSM parity =="
  python3 tools/parity/live_prep.py --kit "$tmp/bin/landnav-kit" \
    --landnav-maps "$maps_root" --work "$tmp/gates-live-prep"
  if [ "$skip_slow" = "1" ]; then
    echo "== export parity: science/geolibre (field-pack skipped) =="
    python3 tools/parity/exports.py --kit "$tmp/bin/landnav-kit" \
      --landnav-maps "$maps_root" --work "$tmp/gates-exports" \
      --sections science,geolibre
    echo "== QA parity skipped (LANDNAV_VERIFY_SKIP_SLOW=1) =="
  else
    echo "== export pack parity =="
    python3 tools/parity/exports.py --kit "$tmp/bin/landnav-kit" \
      --landnav-maps "$maps_root" --work "$tmp/gates-exports"
    echo "== QA provenance/catalog/OSM QA parity =="
    python3 tools/parity/qa.py --kit "$tmp/bin/landnav-kit" \
      --landnav-maps "$maps_root" --work "$tmp/gates-qa"
  fi
fi

echo "== geodetic parity =="
node tools/parity/run_parity.js | tail -n 4
node tools/parity/accuracy_proj.js
node tools/parity/declination_svg.js

echo "== CRS datum/raster gates =="
python3 tools/parity/crs_datum.py --kit "$tmp/bin/landnav-kit" --skip-real
python3 tools/parity/crs_raster.py --kit "$tmp/bin/landnav-kit"

echo "== all verification passed =="
