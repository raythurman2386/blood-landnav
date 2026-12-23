#!/usr/bin/env bash
# Launch LandNav Studio (builds the native binary on first use).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ ! -x "$ROOT/landnav-studio" ]; then
  "$ROOT/tools/build.sh"
fi
cd "$ROOT"
exec ./landnav-studio "$@"
