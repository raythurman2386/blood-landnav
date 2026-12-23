#!/usr/bin/env bash
# Run the studio's pure-Blood model/timeline tests (native test runner).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if ! command -v blood >/dev/null 2>&1 && [ -x /tmp/opencode/blood-toolchain/blood ]; then
  export PATH="/tmp/opencode/blood-toolchain:$PATH"
fi
if [ -z "${BLOOD_CC:-}" ] && [ -x /tmp/opencode/ui-cc ]; then
  export BLOOD_CC=/tmp/opencode/ui-cc
fi
blood test . "$@"
