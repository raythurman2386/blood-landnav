#!/usr/bin/env bash
# Build the native LandNav Studio binary from this app's standalone workspace.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if ! command -v blood >/dev/null 2>&1 && [ -x /tmp/opencode/blood-toolchain/blood ]; then
  export PATH="/tmp/opencode/blood-toolchain:$PATH"
fi
if [ -z "${BLOOD_CC:-}" ] && [ -x /tmp/opencode/ui-cc ]; then
  export BLOOD_CC=/tmp/opencode/ui-cc
fi
if ! command -v blood >/dev/null 2>&1; then
  echo "landnav-studio: Blood 0.0.19 is required on PATH (or at /tmp/opencode/blood-toolchain)" >&2
  exit 1
fi
if [ -z "${HOME:-}" ] || [ ! -d "${HOME:-}" ]; then
  export HOME=/tmp/opencode/blood-home
fi

blood build landnav_studio.main -o landnav-studio "$@"
