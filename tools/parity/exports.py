#!/usr/bin/env python3
"""Parity gate for the pure-Blood export packagers (science pack, GeoLibre, field pack).

Compares `landnav-kit export science-pack|geolibre|field-pack` against the committed
official artifacts under read-only `landnav-maps/dist/`.  Deterministic archives differ
only in raw DEFLATE streams (out of scope); member order, content, metadata and structure
are checked exactly.  All temporary outputs live under `--work` (auto-removed).

Usage:
  python3 tools/parity/exports.py --kit /tmp/opencode/bin/landnav-kit \\
      --landnav-maps /mnt/development/landnav-maps
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import shutil
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import parity_common as pc  # noqa: E402


def zip_info_tuple(info: zipfile.ZipInfo):
    return (
        info.filename,
        info.compress_type,
        info.date_time,
        info.external_attr,
        info.create_system,
        info.flag_bits,
        info.file_size,
        info.CRC,
    )


def compare_zip(oracle: Path, got: Path) -> tuple[bool, str]:
    if not oracle.is_file() or not got.is_file():
        return False, f"missing zip (oracle={oracle.is_file()}, got={got.is_file()})"
    try:
        with zipfile.ZipFile(oracle) as a, zipfile.ZipFile(got) as b:
            an = a.namelist()
            bn = b.namelist()
            if an != bn:
                return False, f"member names differ ({len(an)} vs {len(bn)})"
            ai = a.infolist()
            bi = b.infolist()
            if len(ai) != len(bi) or any(
                zip_info_tuple(x) != zip_info_tuple(y) for x, y in zip(ai, bi)
            ):
                return False, "member metadata/structure differs"
            for name in an:
                if a.read(name) != b.read(name):
                    return False, f"member content differs: {name}"
            return True, f"{len(an)} members, content+structure exact"
    except Exception as exc:
        return False, f"zip error: {exc}"


def main() -> int:
    ap = pc.add_common_args(argparse.ArgumentParser(description=__doc__))
    ap.add_argument(
        "--sections",
        default="science,geolibre,field",
        help="comma-separated subset of science,geolibre,field (default all)",
    )
    args = ap.parse_args()
    sections = {s.strip() for s in args.sections.split(",") if s.strip()}
    unknown = sections - {"science", "geolibre", "field"}
    if unknown:
        print(f"FAIL: unknown --sections entries: {sorted(unknown)}", file=sys.stderr)
        return 2
    kit = Path(args.kit).resolve()
    root = Path(args.landnav_maps).resolve()
    if not kit.is_file():
        print(f"FAIL: landnav-kit binary not found: {kit} (pass --kit)", file=sys.stderr)
        return 2
    if not (root / "areas").is_dir() or not (root / "dist").is_dir():
        return pc.skip("exports parity", f"landnav-maps checkout/dist absent under {root}")

    checks = pc.Checks("Export parity")
    with pc.work_dir(args.work, "landnav-exports-parity-", args.keep_work) as work:
        # ------------------------------------------------------------ science pack
        if "science" in sections:
            sci_root = root / "dist" / "science"
            if not sci_root.is_dir():
                print("SKIP: science-pack parity: dist/science absent")
            else:
                slugs = sorted(p.name for p in sci_root.iterdir() if p.is_dir())

                def science_task(slug: str):
                    out_root = work / "science" / slug
                    out_root.mkdir(parents=True, exist_ok=True)
                    out_dir = out_root / slug
                    zip_path = out_root / f"{slug}_science_pack.zip"
                    try:
                        rc, out, err = pc.proc(
                            [
                                str(kit),
                                "export",
                                "science-pack",
                                slug,
                                "--root",
                                str(root),
                                "--data-dir",
                                str(sci_root / slug),
                                "--out",
                                str(out_root),
                            ]
                        )
                        if rc != 0:
                            return slug, ("rc", pc.short(err)), ("rc", pc.short(err))
                        off_dir = sci_root / slug
                        off_files = sorted(
                            p.relative_to(off_dir).as_posix()
                            for p in off_dir.rglob("*")
                            if p.is_file()
                        )
                        got_files = sorted(
                            p.relative_to(out_dir).as_posix()
                            for p in out_dir.rglob("*")
                            if p.is_file()
                        )
                        file_bad = None
                        if off_files != got_files:
                            file_bad = f"file set differs ({len(got_files)} vs {len(off_files)})"
                        else:
                            diffs = [
                                rel
                                for rel in off_files
                                if (off_dir / rel).read_bytes()
                                != (out_dir / rel).read_bytes()
                            ]
                            if diffs:
                                file_bad = f"file bytes differ: {diffs[:5]}"
                        off_zip = sci_root / f"{slug}_science_pack.zip"
                        zip_ok, zip_detail = compare_zip(off_zip, zip_path)
                        return slug, file_bad, (None if zip_ok else zip_detail)
                    finally:
                        shutil.rmtree(out_root, ignore_errors=True)

                with ThreadPoolExecutor(max_workers=6) as ex:
                    results = list(ex.map(science_task, slugs))
                file_bad = [(s, d) for s, d, _ in results if d]
                zip_bad = [(s, d) for s, _, d in results if d]
                pc.report_list("science-pack file diffs", file_bad)
                pc.report_list("science-pack zip diffs", zip_bad)
                checks.check(
                    "science-pack file tree/README byte-exact",
                    not file_bad,
                    f"{len(slugs) - len(file_bad)}/{len(slugs)} slugs",
                )
                checks.check(
                    "science-pack ZIP members/content/structure exact",
                    not zip_bad,
                    f"{len(slugs) - len(zip_bad)}/{len(slugs)} slugs "
                    "(raw DEFLATE container bytes intentionally differ)",
                )

        # ------------------------------------------------------------ GeoLibre
        if "geolibre" in sections:
            web_root = root / "dist" / "web"
            field_root = root / "dist" / "field_packs"
            if not web_root.is_dir() or not field_root.is_dir():
                print("SKIP: geolibre parity: dist/web or dist/field_packs absent")
            else:
                slugs = sorted(p.name for p in web_root.iterdir() if p.is_dir())

                def geolibre_task(slug: str):
                    out_path = work / "geolibre" / f"{slug}.geolibre"
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        rc, out, err = pc.proc(
                            [
                                str(kit),
                                "export",
                                "geolibre",
                                slug,
                                "--root",
                                str(root),
                                "--web-dir",
                                str(web_root),
                                "--out",
                                str(out_path),
                            ]
                        )
                        if rc != 0:
                            return slug, f"rc={rc}: {pc.short(err)}"
                        oracle = field_root / slug / f"{slug}.geolibre"
                        if not oracle.is_file():
                            return slug, "oracle .geolibre missing"
                        if oracle.read_bytes() == out_path.read_bytes():
                            return slug, None
                        try:
                            if json.loads(oracle.read_text()) == json.loads(
                                out_path.read_text()
                            ):
                                return slug, "bytes differ (JSON semantic only)"
                        except Exception as exc:
                            return slug, f"bytes differ ({exc})"
                        return slug, "bytes/JSON differ"
                    finally:
                        out_path.unlink(missing_ok=True)

                workers = min(6, os.cpu_count() or 1)
                with ThreadPoolExecutor(max_workers=workers) as ex:
                    results = list(ex.map(geolibre_task, slugs))
                bad = [(s, d) for s, d in results if d]
                pc.report_list("geolibre diffs", bad)
                checks.check(
                    "geolibre export byte-exact",
                    not bad,
                    f"{len(slugs) - len(bad)}/{len(slugs)} slugs",
                )

        # ------------------------------------------------------------ field pack
        if "field" in sections:
            web_root = root / "dist" / "web"
            science_root = root / "dist" / "science"
            field_root = root / "dist" / "field_packs"
            if not (
                web_root.is_dir() and science_root.is_dir() and field_root.is_dir()
            ):
                print(
                    "SKIP: field-pack parity: dist/web, dist/science or "
                    "dist/field_packs absent"
                )
            else:
                slugs = sorted(p.name for p in field_root.iterdir() if p.is_dir())

                def field_task(slug: str):
                    out_root = work / "field" / slug
                    out_root.mkdir(parents=True, exist_ok=True)
                    oracle_dir = field_root / slug
                    oracle_manifest = oracle_dir / "manifest.json"
                    try:
                        manifest = json.loads(oracle_manifest.read_text())
                        generated_at = manifest.get("generated_at", "")
                        dt = datetime.datetime.strptime(
                            generated_at, "%Y-%m-%dT%H:%M:%SZ"
                        ).replace(tzinfo=datetime.timezone.utc)
                        epoch = str(int(dt.timestamp()))
                        rc, out, err = pc.proc(
                            [
                                str(kit),
                                "export",
                                "field-pack",
                                slug,
                                "--root",
                                str(root),
                                "--out",
                                str(out_root),
                                "--web-dir",
                                str(web_root),
                                "--science-dir",
                                str(science_root),
                                "--no-auto",
                                "--no-print",
                            ],
                            env=pc.env_no_pyc({"SOURCE_DATE_EPOCH": epoch}),
                        )
                        if rc != 0:
                            msg = f"rc={rc}: {pc.short(err)}"
                            return slug, msg, msg
                        new_dir = out_root / slug

                        def rels(d: Path):
                            return sorted(
                                p.relative_to(d).as_posix()
                                for p in d.rglob("*")
                                if p.is_file()
                            )

                        off_rels = rels(oracle_dir)
                        got_rels = rels(new_dir)
                        tree_bad = None
                        if off_rels != got_rels:
                            missing = sorted(set(off_rels) - set(got_rels))
                            extra = sorted(set(got_rels) - set(off_rels))
                            tree_bad = (
                                f"file set differs (missing={missing[:5]}, "
                                f"extra={extra[:5]})"
                            )
                        else:
                            diffs = [
                                rel
                                for rel in off_rels
                                if (oracle_dir / rel).read_bytes()
                                != (new_dir / rel).read_bytes()
                            ]
                            if diffs:
                                tree_bad = f"file bytes differ: {diffs[:8]}"
                        zip_ok, zip_detail = compare_zip(
                            field_root / f"{slug}_field_pack.zip",
                            out_root / f"{slug}_field_pack.zip",
                        )
                        return (
                            slug,
                            tree_bad,
                            None if zip_ok else zip_detail,
                        )
                    except Exception as exc:
                        return slug, f"error: {exc}", f"error: {exc}"
                    finally:
                        shutil.rmtree(out_root, ignore_errors=True)

                workers = min(6, os.cpu_count() or 1)
                with ThreadPoolExecutor(max_workers=workers) as ex:
                    results = list(ex.map(field_task, slugs))
                tree_bad = [(s, d) for s, d, _ in results if d]
                zip_bad = [(s, d) for s, _, d in results if d]
                pc.report_list("field-pack tree diffs", tree_bad)
                pc.report_list("field-pack zip diffs", zip_bad)
                checks.check(
                    "field-pack tree/manifest/checksums/README/rgis/geolibre byte-exact",
                    not tree_bad,
                    f"{len(slugs) - len(tree_bad)}/{len(slugs)} slugs",
                )
                checks.check(
                    "field-pack ZIP member order/content/structure exact",
                    not zip_bad,
                    f"{len(slugs) - len(zip_bad)}/{len(slugs)} slugs "
                    "(raw DEFLATE container bytes intentionally differ)",
                )

    return checks.finish()


if __name__ == "__main__":
    sys.exit(main())
