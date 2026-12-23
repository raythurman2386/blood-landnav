#!/usr/bin/env python3
"""Reproducible parity checks for `landnav-verify` against official `landnav-maps`.

Checks (read-only on the official repo; all outputs go under --work):
  1. `verify` all configured sheets (29/29) vs `target/release/landnav verify`.
     The Blood CLI adds Python's `raster overlay paths` row; it is removed before
     line comparison.
  2. `verify-pipeline --commands` output/exit parity (29 fixtures).
  3. `summarize` semantic equality with `scripts/verify_pipeline.py::summarize`.
  4. `portabilize` bytes idempotent on every committed project.
  5. `fixture` writes byte-identical golden command fixtures.
  6. largest-project timing/RSS for verify/summarize/portabilize.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path


def run(cmd, **kw):
    return subprocess.run(cmd, text=True, capture_output=True, **kw)


def parse_verify(text):
    """Split verify output into prototype notices and per-sheet check rows."""
    pre, sheets, cur = [], [], None
    summary = ""
    for line in text.splitlines():
        if ": prototype, not audited" in line:
            pre.append(line)
        elif line.startswith("== "):
            if cur is not None:
                sheets.append(cur)
            cur = [line]
        elif line.startswith("  PASS  ") or line.startswith("  FAIL  "):
            if cur is not None and "raster overlay paths" not in line:
                cur.append(line)
        elif "sheets passed" in line:
            summary = line
    if cur is not None:
        sheets.append(cur)
    return pre, sheets, summary


def timed(cmd):
    t0 = time.perf_counter()
    p = subprocess.run(cmd, text=True, capture_output=True)
    dt = time.perf_counter() - t0
    rss = None
    time_bin = shutil.which("/usr/bin/time") or ("/usr/bin/time" if os.path.exists("/usr/bin/time") else None)
    if time_bin:
        p2 = subprocess.run([time_bin, "-f", "%M", *cmd], text=True, capture_output=True)
        lines = p2.stderr.strip().splitlines()
        if lines:
            try:
                rss = int(lines[-1]) // 1024
            except ValueError:
                rss = None
    return p, dt, rss


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kit", default="/tmp/opencode/verify-scratch/landnav-kit-release")
    ap.add_argument("--root", default="/mnt/development/landnav-maps")
    ap.add_argument("--work", default="/tmp/opencode/verify-scratch/parity-run")
    a = ap.parse_args()
    kit, root, work = a.kit, Path(a.root), Path(a.work)
    oracle = root / "target" / "release" / "landnav"
    if not Path(kit).exists():
        sys.exit(f"missing kit binary: {kit}")
    if not oracle.exists():
        sys.exit(f"missing official oracle: {oracle}")
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    ok = True

    # 1. audit parity
    po = run([str(oracle), "verify"], cwd=root)
    pk = run([str(kit), "verify", "--root", str(root)])
    ppre_o, psh_o, psum_o = parse_verify(po.stdout)
    ppre_k, psh_k, psum_k = parse_verify(pk.stdout)
    audit_ok = po.returncode == 0 and pk.returncode == 0 and ppre_o == ppre_k and psh_o == psh_k and psum_o == psum_k
    print(f"verify audit parity: {'PASS' if audit_ok else 'FAIL'} "
          f"({len(psh_k)} sheets, {sum(len(s)-1 for s in psh_k)} check rows; oracle exit {po.returncode}, kit exit {pk.returncode})")
    ok &= audit_ok

    # 2. command fixture gate
    co = run([str(oracle), "verify-pipeline", "--commands"], cwd=root)
    ck = run([str(kit), "verify-pipeline", "--commands", "--root", str(root)])
    cmd_ok = co.returncode == 0 and ck.returncode == 0 and co.stdout == ck.stdout
    print(f"verify-pipeline --commands parity: {'PASS' if cmd_ok else 'FAIL'} "
          f"(oracle exit {co.returncode}, kit exit {ck.returncode}, stdout equal={co.stdout == ck.stdout})")
    if not cmd_ok:
        (work / "cmd-oracle.txt").write_text(co.stdout)
        (work / "cmd-kit.txt").write_text(ck.stdout)
    ok &= cmd_ok

    # 3/4/5. per-sheet summarize, portabilize, fixture
    sys.path.insert(0, str(root / "scripts"))
    import area_config
    import verify_pipeline
    slugs = sorted(p.stem for p in (root / "areas").glob("*.json"))
    sum_bad, port_bad, fix_bad = [], [], []
    n = 0
    for slug in slugs:
        cfg = area_config.load(slug)
        if cfg.get("prototype"):
            continue
        n += 1
        proj = root / "projects" / cfg["project"]
        # summarize
        s_oracle = verify_pipeline.summarize(json.loads(proj.read_text()), cfg["layout"])
        ps = run([kit, "summarize", str(proj)])
        try:
            s_kit = json.loads(ps.stdout)
        except Exception:
            s_kit = None
        if ps.returncode != 0 or s_kit != s_oracle:
            sum_bad.append(slug)
        # portabilize bytes idempotent (output parent path mirrors projects/ -> ../data/<area>)
        area = cfg.get("data_area", slug)
        proj_dir = work / "port" / "projects"
        data_dir = work / "port" / "data" / area
        proj_dir.mkdir(parents=True, exist_ok=True)
        data_dir.mkdir(parents=True, exist_ok=True)
        out = proj_dir / f"{slug}.rgis"
        pp = run([kit, "portabilize", str(proj), str(out), "--area", slug,
                  "--root", str(root), "--data-dir", str(data_dir)])
        if pp.returncode != 0 or not out.exists() or out.read_bytes() != proj.read_bytes():
            port_bad.append(slug)
        # fixture bytes
        fout = work / f"{slug}_commands.txt"
        pf = run([kit, "fixture", slug, "--root", str(root), "--out", str(fout)])
        ref_fixture = root / "tests" / "fixtures" / f"{slug}_commands.txt"
        if pf.returncode != 0 or not fout.exists() or fout.read_bytes() != ref_fixture.read_bytes():
            fix_bad.append(slug)
    print(f"summarize parity: {'PASS' if not sum_bad else 'FAIL'} ({n - len(sum_bad)}/{n})" +
          (f" bad={sum_bad}" if sum_bad else ""))
    print(f"portabilize byte-idempotence: {'PASS' if not port_bad else 'FAIL'} ({n - len(port_bad)}/{n})" +
          (f" bad={port_bad}" if port_bad else ""))
    print(f"fixture write parity: {'PASS' if not fix_bad else 'FAIL'} ({n - len(fix_bad)}/{n})" +
          (f" bad={fix_bad}" if fix_bad else ""))
    ok &= not sum_bad and not port_bad and not fix_bad

    # 6. largest project performance
    largest = max(((cfg["project"], slug, cfg.get("data_area", slug))
                   for slug, cfg in ((s, area_config.load(s)) for s in slugs)
                   if not cfg.get("prototype")),
                  key=lambda x: (root / "projects" / x[0]).stat().st_size)
    fname, slug, area = largest
    proj = root / "projects" / fname
    size_mb = proj.stat().st_size / (1024 * 1024)
    pv, tv, rv = timed([kit, "verify", slug, "--root", str(root)])
    psm, tsm, rsm = timed([kit, "summarize", str(proj)])
    pout = work / "port" / "projects" / f"{slug}.rgis"
    pp2, tp, rp = timed([kit, "portabilize", str(proj), str(pout), "--area", slug,
                         "--root", str(root), "--data-dir", str(work / "port" / "data" / area)])
    print(f"largest project: {fname} ({size_mb:.1f} MiB)")
    print(f"  verify:      {tv:.2f}s, peak RSS ~{rv} MiB, exit {pv.returncode}")
    print(f"  summarize:   {tsm:.2f}s, peak RSS ~{rsm} MiB, exit {psm.returncode}")
    print(f"  portabilize: {tp:.2f}s, peak RSS ~{rp} MiB, exit {pp2.returncode}")
    ok &= pv.returncode == 0 and psm.returncode == 0 and pp2.returncode == 0
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
