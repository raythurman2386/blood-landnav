#!/usr/bin/env python3
"""Build, validate and package the pure-Blood Blood LandNav RustGIS plugin.

    python3 scripts/package.py [--skip-build] [--registry-build PATH]

Outputs under dist/:
    dist/blood-landnav/              unpacked plugin folder (plugin.json + plugin.wasm)
    dist/blood-landnav-0.1.0.rgplugin  deterministic .rgplugin archive
    dist/blood-landnav.json          registry entry metadata (sha256/size)

The Blood build runs with BLOOD_CPU=-mno-simd128 because RustGIS's wasmtime engine does not
enable SIMD128. The raw module is post-linked deterministically by scripts/patch_imports.py
so the only imports are rustgis.call and rustgis.result.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = ROOT.parent.parent
DIST = ROOT / "dist"
BUILD = ROOT / "build"
PACKAGE_NAME = "blood_rustgis_plugin"
ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
ALLOWED_PERMISSIONS = {"edit", "files", "network"}
ZIP_TIME = (2024, 1, 1, 0, 0, 0)


def leb(data: bytes, i: int) -> tuple[int, int]:
    r = s = 0
    while True:
        b = data[i]
        i += 1
        r |= (b & 0x7F) << s
        s += 7
        if not b & 0x80:
            return r, i


def read_name(data: bytes, i: int) -> tuple[str, int]:
    n, i = leb(data, i)
    return data[i : i + n].decode("utf-8"), i + n


def wasm_interface(wasm: bytes) -> tuple[set[str], list[str]]:
    if wasm[:4] != b"\0asm":
        raise ValueError("not a WebAssembly module")
    imports: list[str] = []
    exports: set[str] = set()
    i = 8
    while i < len(wasm):
        sid = wasm[i]
        size, i2 = leb(wasm, i + 1)
        end = i2 + size
        p = wasm[i2:end]
        if sid == 2:
            count, j = leb(p, 0)
            for _ in range(count):
                mod, j = read_name(p, j)
                nm, j = read_name(p, j)
                imports.append(f"{mod}.{nm}")
                kind = p[j]
                j += 1
                if kind == 0:
                    _, j = leb(p, j)
                elif kind == 1:
                    j += 1
                    flags, j = leb(p, j)
                    _, j = leb(p, j)
                    if flags & 1:
                        _, j = leb(p, j)
                elif kind in (2, 3):
                    flags, j = leb(p, j)
                    _, j = leb(p, j)
                    if flags & 1:
                        _, j = leb(p, j)
                    if kind == 3:
                        j += 1
                else:
                    raise ValueError(f"unsupported import kind {kind}")
        elif sid == 7:
            count, j = leb(p, 0)
            for _ in range(count):
                nm, j = read_name(p, j)
                exports.add(nm)
                j += 1
                _, j = leb(p, j)
        i = end
    return exports, imports


def validate_manifest(manifest: dict, where: str) -> list[str]:
    problems: list[str] = []
    for key in ("id", "name", "version", "description", "author", "license", "entry"):
        if not isinstance(manifest.get(key), str) or not manifest[key].strip():
            problems.append(f"{where}: missing non-empty {key!r}")
    if not ID_RE.match(manifest.get("id", "")):
        problems.append(f"{where}: invalid plugin id")
    if not SEMVER_RE.match(manifest.get("version", "")):
        problems.append(f"{where}: invalid version")
    if manifest.get("abi") != 1:
        problems.append(f"{where}: abi must be 1")
    if manifest.get("homepage") and not str(manifest["homepage"]).startswith("https://"):
        problems.append(f"{where}: homepage must be https://")
    perms = manifest.get("permissions", [])
    if not isinstance(perms, list) or any(p not in ALLOWED_PERMISSIONS for p in perms):
        problems.append(f"{where}: invalid permissions")
    if "files" not in perms:
        problems.append(f"{where}: file parameters require 'files' permission")
    if not manifest.get("commands") and not manifest.get("tools"):
        problems.append(f"{where}: no commands or tools")
    seen_commands: set[str] = set()
    for c in manifest.get("commands", []):
        cid = c.get("id", "") if isinstance(c, dict) else ""
        if not ID_RE.match(cid) or not c.get("label"):
            problems.append(f"{where}: invalid command {c!r}")
        elif cid in seen_commands:
            problems.append(f"{where}: duplicate command {cid}")
        seen_commands.add(cid)
    seen_tools: set[str] = set()
    for t in manifest.get("tools", []):
        tid = t.get("id", "") if isinstance(t, dict) else ""
        if not ID_RE.match(tid) or not t.get("name"):
            problems.append(f"{where}: invalid tool {t!r}")
        elif tid in seen_tools:
            problems.append(f"{where}: duplicate tool {tid}")
        seen_tools.add(tid)
        if isinstance(t, dict):
            for p in t.get("params", []):
                if p.get("kind") not in {
                    "layer", "vectorLayer", "polygonLayer", "pointLayer", "field",
                    "numericField", "number", "text", "choice", "bool", "file",
                }:
                    problems.append(f"{where}: tool {tid} has unknown param kind {p.get('kind')!r}")
                if p.get("kind") == "file":
                    exts = p.get("extensions", [])
                    if len(exts) > 16 or any(not re.fullmatch(r"[A-Za-z0-9]{1,16}", e) for e in exts):
                        problems.append(f"{where}: tool {tid} has invalid file extensions")
    return problems


def package_bytes(manifest_bytes: bytes, wasm: bytes, entry: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, data in (("plugin.json", manifest_bytes), (entry, wasm)):
            info = zipfile.ZipInfo(name, ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
    return buf.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-build", action="store_true", help="reuse build/plugin.raw.wasm")
    ap.add_argument("--registry-build", help="optional path to rustgis-plugins/scripts/build.py for extra checks")
    args = ap.parse_args()

    manifest_bytes = (ROOT / "plugin.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    plugin_id = manifest["id"]
    version = manifest["version"]
    entry = manifest.get("entry", "plugin.wasm")

    BUILD.mkdir(parents=True, exist_ok=True)
    raw = BUILD / "plugin.raw.wasm"
    if not args.skip_build:
        env = dict(os.environ)
        env["BLOOD_CPU"] = "-mno-simd128"
        subprocess.run(
            [
                "blood", "build", "plugins/rustgis",
                "--target", "wasm32-unknown-unknown", "--emit", "cdylib",
                "-o", str(raw),
            ],
            cwd=REPO_ROOT,
            env=env,
            check=True,
        )
    if not raw.is_file():
        print(f"error: raw module missing at {raw}", file=sys.stderr)
        return 1

    patched = BUILD / "plugin.wasm"
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "patch_imports.py"), str(raw), str(patched)],
        check=True,
    )
    wasm = patched.read_bytes()

    folder = DIST / plugin_id
    if DIST.exists():
        for old in DIST.glob(f"{plugin_id}*"):
            if old.is_dir():
                shutil.rmtree(old)
            else:
                old.unlink()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plugin.json").write_bytes(manifest_bytes)
    (folder / entry).write_bytes(wasm)

    data = package_bytes(manifest_bytes, wasm, entry)
    archive = DIST / f"{plugin_id}-{version}.rgplugin"
    archive.write_bytes(data)

    problems = validate_manifest(manifest, f"{plugin_id} {version}")
    exports, imports = wasm_interface(wasm)
    for name in ("memory", "rustgis_alloc", "rustgis_call"):
        if name not in exports:
            problems.append(f"{plugin_id}: module missing export {name}")
    allowed_imports = {"rustgis.call", "rustgis.result", "rustgis.log"}
    for imp in imports:
        if imp not in allowed_imports:
            problems.append(f"{plugin_id}: module has disallowed import {imp}")
    if not 1 <= len(wasm) <= 48 * 1024 * 1024:
        problems.append(f"{plugin_id}: module size {len(wasm)} out of bounds")

    if args.registry_build:
        spec = importlib.util.spec_from_file_location("registry_build", Path(args.registry_build).resolve())
        if spec and spec.loader:
            rb = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(rb)
            # Official registry checks expect a function `problem` that appends to a list; use
            # their exported helpers directly by capturing their problem output.
            seen: list[str] = []
            old = getattr(rb, "problem", None)
            if callable(old):
                rb.problem = lambda msg: seen.append(str(msg))
                try:
                    rb.check_manifest(manifest, f"{plugin_id} {version}")
                    rb.check_module(wasm, f"{plugin_id} {version}")
                finally:
                    rb.problem = old
            problems.extend(seen)

    sha = hashlib.sha256(data).hexdigest()
    reg = {
        "id": plugin_id,
        "name": manifest["name"],
        "version": version,
        "description": manifest["description"],
        "author": manifest["author"],
        "license": manifest["license"],
        "url": f"https://github.com/raythurman2386/blood-landnav/releases/download/v{version}/{plugin_id}-{version}.rgplugin",
        "sha256": sha,
    }
    (DIST / f"{plugin_id}.json").write_text(json.dumps(reg, indent=2) + "\n", encoding="utf-8")

    print(f"built {plugin_id} {version}: {len(wasm)} bytes wasm")
    print(f"imports: {', '.join(imports) or '(none)'}")
    print(f"exports: {', '.join(sorted(exports))}")
    print(f"package: {archive} ({len(data)} bytes, sha256 {sha})")
    if problems:
        for p in problems:
            print(f"error: {p}", file=sys.stderr)
        return 1
    print("validation: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
