#!/usr/bin/env python3
"""Check relative Markdown/HTML links in the Blood LandNav documentation.

Python 3 standard library only. Scans README/AGENTS/CHANGELOG, docs/*.md,
package/adapter/plugin/tool READMEs, demo/README.md and bench/README.md. Ignores links inside fenced
code blocks, external URLs (http/https/mailto/data), and pure anchors. Exits 1 if any
relative target does not exist.
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

MD_LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+[\"'][^)]*[\"'])?\)")
HTML_LINK = re.compile(r"""(?:src|href|srcset)=["']([^"']+)["']""")
FENCE = re.compile(r"```|~~~")


def markdown_files() -> list[pathlib.Path]:
    files = [
        ROOT / "README.md",
        ROOT / "AGENTS.md",
        ROOT / "CHANGELOG.md",
        ROOT / "demo" / "README.md",
        ROOT / "bench" / "README.md",
    ]
    files += sorted((ROOT / "docs").glob("*.md"))
    files += sorted((ROOT / "packages").glob("*/README.md"))
    files += sorted((ROOT / "adapters").glob("*/README.md"))
    files += [ROOT / "plugins" / "rustgis" / "README.md"]
    files += sorted((ROOT / "tools").glob("*/README.md"))
    return [f for f in files if f.exists()]


def strip_fenced(text: str) -> str:
    out = []
    in_fence = False
    for line in text.splitlines():
        if FENCE.search(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append(line)
    return "\n".join(out)


def targets(text: str) -> list[str]:
    found = []
    for m in MD_LINK.finditer(text):
        found.append(m.group(1))
    for m in HTML_LINK.finditer(text):
        value = m.group(1)
        if value.startswith(("http:", "https:", "mailto:", "data:", "#")):
            continue
        for part in value.split(","):
            candidate = part.strip().split()[0] if part.strip() else ""
            if candidate:
                found.append(candidate)
    return found


def main() -> int:
    files = markdown_files()
    checked = 0
    failures = []
    for path in files:
        text = strip_fenced(path.read_text(encoding="utf-8"))
        for raw in targets(text):
            target = raw.strip("<>")
            if not target or target.startswith(("#", "http:", "https:", "mailto:", "data:")):
                continue
            target = target.split("#", 1)[0]
            if not target:
                continue
            resolved = (path.parent / target).resolve()
            checked += 1
            if not resolved.exists():
                failures.append((path.relative_to(ROOT), raw, resolved))
    if failures:
        for src, raw, resolved in failures:
            print(f"BROKEN {src}: {raw} -> {resolved}")
        print(f"{len(failures)} broken link(s) across {len(files)} files")
        return 1
    print(f"OK: {checked} relative links across {len(files)} documentation files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
