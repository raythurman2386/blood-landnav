#!/usr/bin/env bash
# Build the native LandNav Studio binary from this app's standalone workspace.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if ! command -v blood >/dev/null 2>&1; then
  for d in "${HOME:-}/.blood/bin" /tmp/opencode/blood-toolchain; do
    if [ -x "$d/blood" ]; then export PATH="$d:$PATH"; break; fi
  done
fi
if [ -z "${BLOOD_CC:-}" ]; then
  if [ -x /tmp/opencode/ui-cc ]; then
    export BLOOD_CC=/tmp/opencode/ui-cc
  elif [ -x /tmp/opencode/clang-root/bin/clang ]; then
    export PATH="/tmp/opencode/clang-root/bin:$PATH"
    export LD_LIBRARY_PATH="/tmp/opencode/clang-root/usr/lib/x86_64-linux-gnu:${LD_LIBRARY_PATH:-}"
    export BLOOD_CC=/tmp/opencode/clang-root/bin/clang
  fi
fi
if ! command -v blood >/dev/null 2>&1; then
  echo "landnav-studio: Blood 0.0.29 is required on PATH (or at ~/.blood/bin or /tmp/opencode/blood-toolchain)" >&2
  exit 1
fi
if [ -z "${HOME:-}" ] || [ ! -d "${HOME:-}" ]; then
  export HOME=/tmp/opencode/blood-home
fi

blood build landnav_studio.main -o landnav-studio "$@"
