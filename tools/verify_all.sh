#!/usr/bin/env bash
# Full local verification for the Blood LandNav Field Kit workspace.
# Run from anywhere with the Blood 0.0.19 toolchain on PATH (see README/AGENTS):
#   export PATH=/tmp/opencode/blood-toolchain:/tmp/opencode/clang-root/bin:$PATH
#   export LD_LIBRARY_PATH=/tmp/opencode/clang-root/usr/lib64
#   export BLOOD_CC=/tmp/opencode/clang-root/bin/clang
#   export HOME=/tmp/opencode/blood-home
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
for pkg in landnav-geo landnav-geo.wasm landnav-raster landnav-terrain landnav-viewshed landnav-build landnav-vector landnav-osm landnav-hydro landnav-analysis landnav-verify landnav-export landnav-qa landnav-prep landnav_kit landnav-kit-wasm; do
  blood lint "$pkg"
done

echo "== builds =="
blood build landnav_kit.main -o "$tmp/bin/landnav-kit"
blood build wasm --target wasm32-unknown-unknown --emit cdylib -o "$tmp/bin/landnav_geo.wasm"
blood build packages/landnav-kit-wasm --target wasm32-unknown-unknown --emit cdylib -o "$tmp/bin/landnav_kit.wasm"

echo "== terrio parity: native CLI =="
python3 tools/terrio-parity/compare.py run \
  --cmd "$tmp/bin/landnav-kit {subcommand} {args} {input} {output}" \
  --out-dir "$tmp/kit-cli-out" | tail -n 3

echo "== demo smoke (WASM strict) =="
node demo/smoke.js --strict --out "$tmp/kit-wasm-out"

maps_root=${LANDNAV_MAPS_ROOT:-/mnt/development/landnav-maps}
if [ -d "$maps_root/areas" ]; then
  echo "== build command parity =="
  python3 parity/build_commands.py --kit "$tmp/bin/landnav-kit" --root "$maps_root" | tail -n 2
  echo "== project verification parity =="
  python3 tools/verify/parity.py --kit "$tmp/bin/landnav-kit" | tail -n 4
fi

echo "== geodetic parity =="
node parity/run_parity.js | tail -n 4
node parity/accuracy_proj.js
node parity/declination_svg.js

echo "== all verification passed =="
