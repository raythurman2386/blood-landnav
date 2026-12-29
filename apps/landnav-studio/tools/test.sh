#!/usr/bin/env bash
# Run the studio's pure-Blood model/timeline tests (native test runner).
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
blood test . "$@"
