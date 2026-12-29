#!/bin/sh
# Rebuild the Rust oracle, regenerate fixtures + parity_tests.blood, rebuild WASM, run parity.
# Usage: sh tools/parity/refresh.sh [LANDNAV_MAPS_DIR]
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
maps=${1:-/mnt/development/landnav-maps}
oracle="$here/tools/parity/oracle-rs/target/release/landnav-geo-oracle"
if [ ! -x "$oracle" ]; then
  # Blood's HOME override may hide the user's rustup toolchain; cargo uses the real home.
  real_home=$(getent passwd "$(id -u)" 2>/dev/null | cut -d: -f6 || true)
  HOME="${LANDNAV_CARGO_HOME:-$real_home}" cargo build --release --offline \
    --manifest-path "$here/tools/parity/oracle-rs/Cargo.toml"
fi
python3 "$here/tools/parity/extract_fixtures.py" \
  --landnav-maps "$maps" \
  --oracle "$oracle" \
  --out-dir "$here/tools/parity/fixtures"
python3 "$here/tools/parity/generate_blood_parity.py"
(cd "$here" && blood build adapters/landnav-geo-wasm --target wasm32-unknown-unknown --emit cdylib -o adapters/landnav-geo-wasm/landnav_geo.wasm)
node "$here/tools/parity/run_parity.js"
