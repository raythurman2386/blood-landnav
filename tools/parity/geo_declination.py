#!/usr/bin/env python3
"""Geodetic audit and batch declination parity gate.

Compares `landnav-kit geo audit` and `landnav-kit declination` against the read-only
`landnav-maps` checkout and its fresh official Rust `landnav` oracle:

* `geo audit --root MAPS` human report byte/exit-exact vs `landnav geo` for every area config
  (plus single-sheet `--json` and unknown-slug error checks);
* `declination --root MAPS --out TMP`: all generated SVGs byte-exact vs committed
  `scripts/declination_*.svg`, all PNGs raster-identical (ImageMagick AE=0) vs a fresh
  official `landnav declination --out TMP2` run. Committed PNGs that are stale are reported
  separately (informational, not a failure), because fresh output is authoritative;
* synthetic config edge cases: shared-asset dedupe, config without declination values
  skipped, and invalid year / missing declination / missing asset errors.

Read-only on `--landnav-maps`; all outputs live under `--work` (auto-removed). Skips cleanly
when the maps checkout, official binary, ImageMagick or committed SVG assets are absent.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import parity_common as pc  # noqa: E402


def norm_error(text: str) -> str:
    s = text.decode("utf-8", "replace") if isinstance(text, bytes) else text
    s = s.replace("Error: ", "error: ", 1)
    return s.strip()


def magick_ae(a: Path, b: Path) -> tuple[bool, float]:
    """Return (pixel_identical, AE metric) using ImageMagick compare."""
    rc, out_b, err_b = pc.proc(
        ["magick", "compare", "-metric", "AE", str(a), str(b), "null:"]
    )
    raw = (err_b.decode("utf-8", "replace") + " " + out_b.decode("utf-8", "replace")).strip()
    metric = 0.0 if rc == 0 and raw.startswith("0") else float("inf")
    if rc == 0:
        first = raw.split()[0].strip("()") if raw else "0"
        try:
            metric = float(first)
        except ValueError:
            metric = 0.0 if first == "0" else float("inf")
        return metric == 0.0, metric
    for tok in raw.replace("(", " ").replace(")", " ").split():
        try:
            metric = float(tok)
            break
        except ValueError:
            continue
    return False, metric


def main() -> int:
    ap = pc.add_common_args(argparse.ArgumentParser(description=__doc__))
    args = ap.parse_args()
    kit = Path(args.kit).resolve()
    root = Path(args.landnav_maps).resolve()
    if not kit.is_file():
        print(f"FAIL: landnav-kit binary not found: {kit} (pass --kit)", file=sys.stderr)
        return 2
    if not (root / "areas").is_dir():
        return pc.skip("geo/declination parity", f"landnav-maps areas/ absent under {root}")
    scripts = root / "scripts"
    committed_svgs = sorted(scripts.glob("declination_*.svg")) if scripts.is_dir() else []
    if not committed_svgs:
        return pc.skip(
            "geo/declination parity",
            f"committed scripts/declination_*.svg absent under {root}",
        )
    official = root / "target" / "release" / "landnav"
    if not official.is_file():
        return pc.skip("geo/declination parity", f"official Rust landnav binary absent: {official}")
    if not shutil.which("magick"):
        return pc.skip("geo/declination parity", "ImageMagick `magick` not on PATH")

    checks = pc.Checks("Geo/declination parity")
    with pc.work_dir(args.work, "landnav-geo-decl-parity-", args.keep_work) as work:
        # ------------------------------------------------------------ geo audit all configs
        configs = sorted((root / "areas").glob("*.json"))
        rc_o, out_o, err_o = pc.proc([str(official), "geo"], cwd=root)
        rc_k, out_k, err_k = pc.proc(
            [str(kit), "geo", "audit", "--root", str(root)]
        )
        sheets = sum(1 for line in out_o.splitlines() if line.startswith(b"== "))
        rows = out_o.count(b"  PASS  ") + out_o.count(b"  FAIL  ")
        checks.check(
            "geo audit all configs byte/exit exact",
            rc_o == rc_k == 0 and out_o == out_k,
            f"{sheets} sheets, {rows} check rows, bytes={'exact' if out_o == out_k else 'DIFF'}, "
            f"exit {rc_o}/{rc_k}"
            + (f", err={pc.short(err_k)}" if err_k else ""),
        )
        checks.check(
            "geo audit coverage",
            len(configs) > 0 and sheets == len(configs) and rows == sheets * 6,
            f"configs={len(configs)}, report sheets={sheets}, rows={rows}",
        )
        rc_j, out_j, err_j = pc.proc(
            [str(kit), "geo", "audit", "slade", "--root", str(root), "--json"]
        )
        json_ok = False
        json_detail = f"exit={rc_j}"
        if rc_j == 0:
            try:
                doc = json.loads(out_j)
                json_ok = (
                    doc.get("ok") is True
                    and doc.get("passed") == 1
                    and doc.get("total") == 1
                    and len(doc.get("sheets", [])) == 1
                    and len(doc["sheets"][0].get("checks", [])) == 6
                )
                json_detail = (
                    f"ok={doc.get('ok')}, total={doc.get('total')}, "
                    f"checks={len(doc.get('sheets', [{}])[0].get('checks', []))}"
                )
            except Exception as exc:  # pragma: no cover - defensive
                json_detail = f"invalid JSON: {exc}"
        checks.check("geo audit single sheet --json", json_ok, json_detail)
        rc_uo, _, err_uo = pc.proc(
            [str(official), "geo", "bogus"], cwd=root
        )
        rc_uk, _, err_uk = pc.proc(
            [str(kit), "geo", "audit", "bogus", "--root", str(root)]
        )
        checks.check(
            "geo audit unknown slug rejected identically",
            rc_uo != 0
            and rc_uk != 0
            and norm_error(err_uo) == norm_error(err_uk)
            and "unknown area slug: bogus" in norm_error(err_uk),
            f"exit {rc_uo}/{rc_uk}, error={norm_error(err_uk)!r}",
        )

        # ------------------------------------------------------------ declination batch
        off_dir = work / "decl-official"
        kit_dir = work / "decl-kit"
        off_dir.mkdir()
        kit_dir.mkdir()
        rc_do, out_do, err_do = pc.proc(
            [str(official), "declination", "--out", str(off_dir)], cwd=root
        )
        rc_dk, out_dk, err_dk = pc.proc(
            [
                str(kit),
                "declination",
                "--root",
                str(root),
                "--out",
                str(kit_dir),
            ]
        )
        off_names = sorted(p.name for p in off_dir.iterdir() if p.is_file())
        kit_names = sorted(p.name for p in kit_dir.iterdir() if p.is_file())
        expected_decl = len(committed_svgs)
        checks.check(
            "declination batch exit/file sets match official",
            rc_do == rc_dk == 0
            and off_names == kit_names
            and len([n for n in kit_names if n.endswith(".svg")]) == expected_decl
            and len([n for n in kit_names if n.endswith(".png")]) == expected_decl,
            f"exit {rc_do}/{rc_dk}, files={len(kit_names)}, "
            f"stdout lines={len(out_dk.splitlines())}"
            + (f", err={pc.short(err_dk)}" if err_dk else ""),
        )

        committed_map = {p.name: p for p in committed_svgs}
        kit_svg_map = {p.name: p for p in sorted(kit_dir.glob("declination_*.svg"))}
        bad_svg = []
        for name in sorted(set(committed_map) | set(kit_svg_map)):
            if name not in committed_map:
                bad_svg.append(f"{name}: extra generated SVG")
            elif name not in kit_svg_map:
                bad_svg.append(f"{name}: missing generated SVG")
            elif committed_map[name].read_bytes() != kit_svg_map[name].read_bytes():
                bad_svg.append(f"{name}: bytes differ")
        pc.report_list("declination SVG", bad_svg)
        checks.check(
            "declination SVGs byte-exact vs committed scripts",
            not bad_svg,
            f"{len(kit_svg_map) - len(bad_svg)}/{len(committed_map)} SVGs exact",
        )

        kit_pngs = {p.name: p for p in sorted(kit_dir.glob("declination_*.png"))}
        off_pngs = {p.name: p for p in sorted(off_dir.glob("declination_*.png"))}
        bad_png = []
        png_ok = 0
        for name in sorted(set(off_pngs) | set(kit_pngs)):
            if name not in off_pngs or name not in kit_pngs:
                bad_png.append(f"{name}: missing on one side")
                continue
            same, metric = magick_ae(off_pngs[name], kit_pngs[name])
            if same:
                png_ok += 1
            else:
                bad_png.append(f"{name}: AE={metric:.6g}")
        pc.report_list("declination PNG vs fresh official", bad_png)
        checks.check(
            "declination PNGs pixel-identical (AE=0) vs fresh official",
            not bad_png
            and expected_decl > 0
            and png_ok == len(off_pngs) == len(kit_pngs) == expected_decl,
            f"{png_ok}/{len(off_pngs)} PNGs AE=0",
        )

        # Committed PNGs are stale for some sheets; report separately and never fail.
        committed_pngs = sorted(scripts.glob("declination_*.png"))
        stale = []
        for p in committed_pngs:
            gen = kit_pngs.get(p.name)
            if gen is None:
                stale.append(p.stem + " (no generated PNG)")
                continue
            same, metric = magick_ae(p, gen)
            if not same:
                stale.append(p.stem)
        exact_committed = len(committed_pngs) - len(stale)
        stale_note = ", ".join(stale) if stale else "none"
        print(
            f"  INFO  committed scripts/declination_*.png: {exact_committed}/"
            f"{len(committed_pngs)} pixel-identical, {len(stale)} stale "
            f"(fresh official+Blood generation agrees; committed PNGs not a gate): "
            f"{stale_note}",
            flush=True,
        )

        # ------------------------------------------------------------ --area edges
        fake = work / "decl-fakeroot"
        (fake / "areas").mkdir(parents=True)
        (fake / "scripts").mkdir()
        base = json.loads((root / "areas" / "slade.json").read_text(encoding="utf-8"))

        def write_cfg(name: str, decl) -> None:
            cfg = dict(base)
            if decl is None:
                cfg.pop("declination", None)
            else:
                cfg["declination"] = decl
            (fake / "areas" / f"{name}.json").write_text(
                json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8"
            )

        full = {
            "asset": "declination_shared.png",
            "gm_text": base["declination"]["gm_text"],
            "decl": -6.6,
            "conv": -1.6,
            "gm": -5.0,
            "year": 2026,
        }
        write_cfg("a", full)
        write_cfg("b", dict(full))
        write_cfg(
            "c",
            {
                "asset": "declination_skip.png",
                "gm_text": base["declination"]["gm_text"],
            },
        )
        write_cfg("d", dict(full, asset="declination_bad.png", year="2026"))
        write_cfg("e", None)
        write_cfg(
            "f",
            {"gm_text": base["declination"]["gm_text"]},
        )
        rc_e, out_e, err_e = pc.proc(
            [
                str(kit),
                "declination",
                "--root",
                str(fake),
                "--area",
                "a",
                "--area",
                "b",
                "--area",
                "c",
            ]
        )
        files_e = sorted(p.name for p in (fake / "scripts").iterdir() if p.is_file())
        checks.check(
            "declination --area dedupe/skip/default out dir",
            rc_e == 0
            and files_e
            == ["declination_shared.png", "declination_shared.svg"]
            and out_e.count(b"\n") == 1,
            f"default out files={files_e}",
        )

        def edge(slug: str, needle: str) -> tuple[bool, str]:
            rc, _, err = pc.proc(
                [str(kit), "declination", "--root", str(fake), "--area", slug]
            )
            msg = err.decode("utf-8", "replace").strip()
            return rc != 0 and needle in msg, f"{slug}: exit={rc} err={msg!r}"

        edge_checks = []
        for slug, needle in [
            ("d", "d: declination.year must be a number"),
            ("e", "missing keys"),
            ("f", "f: declination.asset is required"),
        ]:
            ok, detail = edge(slug, needle)
            if slug == "e":
                ok = ok and "declination" in detail
            edge_checks.append((ok, detail))
        checks.check(
            "declination config errors (bad year/missing values/asset)",
            all(ok for ok, _ in edge_checks),
            "; ".join(detail.split(" err=")[0] for _, detail in edge_checks),
        )

    return checks.finish()


if __name__ == "__main__":
    sys.exit(main())
