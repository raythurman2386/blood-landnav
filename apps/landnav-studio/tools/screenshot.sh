#!/usr/bin/env bash
# Render a deterministic native GPU frame to PNG without opening a window.
# Usage: tools/screenshot.sh OUT.png [--site SLUG | --custom LAT LON] [--at MS] [--no-cache]
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${1:?usage: tools/screenshot.sh OUT.png [app flags...]}"
shift
if [ ! -x "$ROOT/landnav-studio" ]; then
  "$ROOT/tools/build.sh"
fi
cd "$ROOT"
exec ./landnav-studio --headless-render "$OUT" "$@"
