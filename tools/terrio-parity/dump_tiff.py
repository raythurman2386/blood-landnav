#!/usr/bin/env python3
"""Dump a classic TIFF as the terrio-parity JSON object.

Usage:
    python3 dump_tiff.py INPUT.tif [-o OUTPUT.json] [--pretty] [--no-values]

The printed/written JSON has:
    {cols, rows, data_type, nodata, geo_transform, epsg, values}
where ``values`` is the flat row-major array of band 1.

Works with uncompressed and DEFLATE classic TIFFs, strips or tiles, 8/16/32/64-bit
signed/unsigned integer or float samples. Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oracle_tiff as ot


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Decode a classic GeoTIFF and print the parity JSON object."
    )
    parser.add_argument("input", help="classic TIFF/GeoTIFF path")
    parser.add_argument("-o", "--output", help="write JSON to this path instead of stdout")
    parser.add_argument("--pretty", action="store_true", help="indent JSON with 2 spaces")
    parser.add_argument("--no-values", action="store_true", help="omit the values array")
    args = parser.parse_args(argv)

    try:
        decoded = ot.read_tiff(args.input)
    except (OSError, ot.TiffError) as exc:
        print(f"dump_tiff: {exc}", file=sys.stderr)
        return 2
    obj = ot.dump_dict(decoded, include_values=not args.no_values)
    if args.pretty:
        text = json.dumps(obj, indent=2, allow_nan=False) + "\n"
    else:
        text = json.dumps(obj, separators=(",", ":"), allow_nan=False) + "\n"
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
