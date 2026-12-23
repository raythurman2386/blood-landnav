#!/usr/bin/env python3
"""Rewrite Blood's default `env.*` WASM host imports to RustGIS's `rustgis.*` module.

Blood 0.0.19 emits `extern service` operations as undefined imports in module ``env``
with the chosen symbol. RustGIS only provides imports in module ``rustgis`` named
``call``, ``result`` and ``log``. This deterministic post-link pass rewrites the
import section and leaves every other section and byte unchanged.

Usage:
    python3 scripts/patch_imports.py RAW.wasm PATCHED.wasm
"""
from __future__ import annotations

import sys
from pathlib import Path

RENAME = {
    ("env", "host_call"): ("rustgis", "call"),
    ("env", "host_result"): ("rustgis", "result"),
    ("env", "host_log"): ("rustgis", "log"),
}


def leb(data: bytes, i: int) -> tuple[int, int]:
    r = s = 0
    while True:
        b = data[i]
        i += 1
        r |= (b & 0x7F) << s
        s += 7
        if not b & 0x80:
            return r, i


def enc(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def read_name(data: bytes, i: int) -> tuple[str, int]:
    n, i = leb(data, i)
    return data[i : i + n].decode("utf-8"), i + n


def patch(src: Path, dst: Path) -> list[tuple[str, str]]:
    d = src.read_bytes()
    if d[:4] != b"\0asm":
        raise SystemExit(f"{src}: not a WebAssembly module")
    out = bytearray(d[:8])
    i = 8
    imports: list[tuple[str, str]] = []
    while i < len(d):
        sid = d[i]
        start = i
        size, i2 = leb(d, i + 1)
        end = i2 + size
        payload = d[i2:end]
        if sid == 2:
            p = bytearray()
            count, j = leb(payload, 0)
            p += enc(count)
            for _ in range(count):
                mod, j = read_name(payload, j)
                nm, j = read_name(payload, j)
                mod2, nm2 = RENAME.get((mod, nm), (mod, nm))
                imports.append((mod2, nm2))
                p += enc(len(mod2)) + mod2.encode("utf-8")
                p += enc(len(nm2)) + nm2.encode("utf-8")
                kind = payload[j]
                j += 1
                p.append(kind)
                if kind == 0:
                    ti, j2 = leb(payload, j)
                    p += enc(ti)
                    j = j2
                elif kind == 1:
                    et = payload[j]
                    j += 1
                    p.append(et)
                    flags, j2 = leb(payload, j)
                    p += enc(flags)
                    j = j2
                    min_n, j2 = leb(payload, j)
                    p += enc(min_n)
                    j = j2
                    if flags & 1:
                        max_n, j2 = leb(payload, j)
                        p += enc(max_n)
                        j = j2
                elif kind in (2, 3):
                    flags, j2 = leb(payload, j)
                    p += enc(flags)
                    j = j2
                    min_n, j2 = leb(payload, j)
                    p += enc(min_n)
                    j = j2
                    if flags & 1:
                        max_n, j2 = leb(payload, j)
                        p += enc(max_n)
                        j = j2
                    if kind == 3:
                        if j >= len(payload):
                            raise SystemExit("truncated table import type")
                        p.append(payload[j])
                        j += 1
                else:
                    raise SystemExit(f"unexpected import kind {kind} in {src}")
            out.append(sid)
            out += enc(len(p))
            out += p
        else:
            out += d[start:end]
        i = end
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(bytes(out))
    return imports


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: patch_imports.py RAW.wasm PATCHED.wasm")
    found = patch(Path(sys.argv[1]), Path(sys.argv[2]))
    print("patched imports:", ", ".join(f"{m}.{n}" for m, n in found))
