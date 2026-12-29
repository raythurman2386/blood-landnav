#!/usr/bin/env python3
"""Parity check: Blood `landnav-kit build` command stream vs landnav-maps fixtures.

Runs `landnav-kit build <slug> --root <landnav-maps> --dry-run --cmds-out FILE`
for all 29 non-prototype fixtures and compares byte-for-byte with
`tests/fixtures/<slug>_commands.txt`. Optionally compares all 33 area configs
(including the 4 prototypes) against the official Rust `landnav` binary.

Usage:
  python3 tools/parity/build_commands.py [--kit PATH] [--root DIR] [--all-configs] [--via-env]
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile


def default_root() -> str:
    return os.environ.get("LANDNAV_REPO_ROOT") or "/mnt/development/landnav-maps"


def default_kit() -> str:
    env = os.environ.get("LANDNAV_KIT")
    if env:
        return env
    found = shutil.which("landnav-kit")
    if found:
        return found
    return "/tmp/opencode/bin/landnav-kit"


def run_kit(kit: str, slug: str, root: str, out: pathlib.Path, via_env: bool) -> subprocess.CompletedProcess[str]:
    cmd = [kit, "build", slug]
    if not via_env:
        cmd += ["--root", root]
    cmd += ["--dry-run", "--cmds-out", str(out)]
    env = os.environ.copy()
    if via_env:
        env["LANDNAV_REPO_ROOT"] = root
    else:
        env.pop("LANDNAV_REPO_ROOT", None)
    return subprocess.run(cmd, capture_output=True, text=True, env=env)


def data_area(root: pathlib.Path, slug: str) -> str:
    cur = slug
    seen = set()
    while cur not in seen:
        seen.add(cur)
        path = root / "areas" / f"{cur}.json"
        if not path.exists():
            return slug
        data = json.loads(path.read_text())
        if isinstance(data.get("data_area"), str):
            return data["data_area"]
        ext = data.get("extends")
        if not isinstance(ext, str) or not ext:
            return slug
        cur = ext
    return slug


def normalize_line(line: str, data_dir: pathlib.Path, scripts_dir: pathlib.Path) -> str:
    s = line.replace(str(data_dir), "<DATA>").replace(str(scripts_dir), "<SCRIPTS>")
    if s.startswith("project.save="):
        try:
            payload = json.loads(s.split("=", 1)[1])
            saved = payload.get("path", "")
        except Exception:
            saved = ""
        name = os.path.basename(saved) if isinstance(saved, str) else ""
        s = 'project.save={"path":"<PROJECT>/%s"}' % name
    return s


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kit", default=default_kit(), help="path to built landnav-kit binary")
    ap.add_argument("--root", default=default_root(), help="landnav-maps repo root")
    ap.add_argument("--via-env", action="store_true", help="pass root via LANDNAV_REPO_ROOT instead of --root")
    ap.add_argument("--all-configs", action="store_true", help="also compare all 33 configs with official landnav binary")
    args = ap.parse_args()

    kit = os.path.abspath(args.kit)
    root = pathlib.Path(os.path.abspath(args.root))
    if not os.path.exists(kit):
        print(f"FAIL: kit binary not found: {kit} (pass --kit)", file=sys.stderr)
        return 2
    fixtures = sorted((root / "tests" / "fixtures").glob("*_commands.txt"))
    if not fixtures:
        print(f"FAIL: no *_commands.txt fixtures under {root}", file=sys.stderr)
        return 2

    passed = 0
    failed = 0
    with tempfile.TemporaryDirectory(prefix="landnav-build-parity-") as td:
        tmp = pathlib.Path(td)
        print(f"kit:  {kit}")
        print(f"root: {root} ({'via LANDNAV_REPO_ROOT' if args.via_env else 'via --root'})")
        for fixture in fixtures:
            slug = fixture.stem[: -len("_commands")]
            out = tmp / f"{slug}.txt"
            res = run_kit(kit, slug, str(root), out, args.via_env)
            expected = fixture.read_text()
            got = out.read_text() if out.exists() else ""
            if res.returncode == 0 and got == expected:
                passed += 1
                print(f"  PASS  {slug}: {len(expected.splitlines())} commands")
            else:
                failed += 1
                print(f"  FAIL  {slug}: rc={res.returncode} fixture={len(expected.splitlines())} got={len(got.splitlines())}")
                if res.stderr.strip():
                    print("    stderr: " + res.stderr.strip().splitlines()[0])
                diff = list(
                    difflib.unified_diff(
                        expected.splitlines(), got.splitlines(), fromfile="fixture", tofile="got", lineterm=""
                    )
                )
                for line in diff[:40]:
                    print("    " + line)
        print(f"fixtures: {passed}/{passed + failed} byte-exact")

        all_ok = failed == 0
        if args.all_configs:
            official = root / "target" / "release" / "landnav"
            slugs = sorted(p.stem for p in (root / "areas").glob("*.json"))
            if not official.exists():
                print(f"all-configs: SKIP (official binary missing: {official})")
            else:
                ok = 0
                bad = 0
                for slug in slugs:
                    ddir = root / "data" / data_area(root, slug)
                    sdir = root / "scripts"
                    ours_out = tmp / f"{slug}_ours.txt"
                    off_out = tmp / f"{slug}_official.txt"
                    r1 = run_kit(kit, slug, str(root), ours_out, args.via_env)
                    r2 = subprocess.run(
                        [str(official), "build", slug, "--dry-run", "--cmds-out", str(off_out)],
                        cwd=str(root),
                        capture_output=True,
                        text=True,
                    )
                    if r1.returncode != 0 or r2.returncode != 0:
                        bad += 1
                        print(f"  FAIL  {slug}: kit rc={r1.returncode} official rc={r2.returncode}")
                        if r1.stderr.strip():
                            print("    kit: " + r1.stderr.strip().splitlines()[0])
                        if r2.stderr.strip():
                            print("    official: " + r2.stderr.strip().splitlines()[0])
                        continue
                    ours = ours_out.read_text()
                    expected = "\n".join(
                        normalize_line(line, ddir, sdir) for line in off_out.read_text().splitlines()
                    ) + "\n"
                    if ours == expected:
                        ok += 1
                        print(f"  PASS  {slug}: matches official ({len(ours.splitlines())} commands)")
                    else:
                        bad += 1
                        print(f"  FAIL  {slug}: differs from official")
                        diff = list(
                            difflib.unified_diff(
                                expected.splitlines(), ours.splitlines(), fromfile="official", tofile="kit", lineterm=""
                            )
                        )
                        for line in diff[:40]:
                            print("    " + line)
                print(f"all-configs: {ok}/{ok + bad} match official")
                all_ok = all_ok and bad == 0
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
