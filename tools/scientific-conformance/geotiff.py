#!/usr/bin/env python3
"""Minimal pure-stdlib classic TIFF reader/writer for the scientific-conformance harness.

Adapted from tools/terrio-parity/oracle_tiff.py (same repository, Python stdlib only) so the
harness can create analytic GeoTIFF fixtures and decode CLI/GDAL/terrio/richdem outputs
without third-party Python packages.

Supported for reading:
  * Classic TIFF (little- or big-endian), strips and tiles.
  * Compression 1 (uncompressed) and 8 (DEFLATE / zlib). Predictor 1 and 2.
  * Single-band rasters of 8/16/32/64-bit signed/unsigned integers and floats.
  * GeoTIFF ModelPixelScale (33550) + ModelTiepoint (33922) or
    ModelTransformation (34264), GeoKeyDirectory (34735) EPSG codes,
    and GDAL_NODATA (42113).

Supported for writing:
  * Classic little-endian single-band strips, DEFLATE compression 8,
    Int16 or Float32 (or any of Byte/Int16/UInt16/Int32/UInt32/Float32/Float64),
    with ModelPixelScale, ModelTiepoint, GeoKeyDirectory for EPSG:4326 or a
    projected EPSG code, and GDAL_NODATA.

Python 3 standard library only.
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

__all__ = [
    "TiffError",
    "read_tiff",
    "read_tiff_bytes",
    "write_geotiff",
    "dump_dict",
    "write_dump_json",
    "normalize_number_for_json",
]

# TIFF field types -> (size in bytes, struct format char)
_TYPE_INFO = {
    1: (1, "B"),   # BYTE
    2: (1, "c"),   # ASCII (handled separately)
    3: (2, "H"),   # SHORT
    4: (4, "I"),   # LONG
    5: (8, "II"),  # RATIONAL
    6: (1, "b"),   # SBYTE
    7: (1, "B"),   # UNDEFINED
    8: (2, "h"),   # SSHORT
    9: (4, "i"),   # SLONG
    10: (8, "ii"), # SRATIONAL
    11: (4, "f"),  # FLOAT
    12: (8, "d"),  # DOUBLE
    13: (4, "I"),  # IFD
    16: (8, "Q"),  # LONG8
    17: (8, "q"),  # SLONG8
    18: (8, "Q"),  # IFD8
}

_DATA_TYPES = {
    (1, 8): "Byte",
    (2, 8): "Int8",
    (1, 16): "UInt16",
    (2, 16): "Int16",
    (1, 32): "UInt32",
    (2, 32): "Int32",
    (3, 32): "Float32",
    (3, 64): "Float64",
}

_TYPE_PARAMS = {
    "Byte": (1, 8, "B"),
    "Int8": (2, 8, "b"),
    "UInt16": (1, 16, "H"),
    "Int16": (2, 16, "h"),
    "UInt32": (1, 32, "I"),
    "Int32": (2, 32, "i"),
    "Float32": (3, 32, "f"),
    "Float64": (3, 64, "d"),
}


class TiffError(Exception):
    pass


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        if len(data) < 8:
            raise TiffError("file too small to be a TIFF")
        if data[:2] == b"II":
            self.bo = "<"
        elif data[:2] == b"MM":
            self.bo = ">"
        else:
            raise TiffError(f"not a TIFF (byte order marker {data[:2]!r})")
        magic, ifd_off = struct.unpack(self.bo + "HI", data[2:8])
        if magic == 43:
            raise TiffError("BigTIFF is not supported by oracle_tiff (classic TIFF only)")
        if magic != 42:
            raise TiffError(f"bad TIFF magic {magic}")
        self.ifd_off = ifd_off

    def u16(self, off):
        return struct.unpack_from(self.bo + "H", self.data, off)[0]

    def u32(self, off):
        return struct.unpack_from(self.bo + "I", self.data, off)[0]

    def entry(self, off):
        tag, typ, count = struct.unpack_from(self.bo + "HHI", self.data, off)
        if typ not in _TYPE_INFO:
            raise TiffError(f"unsupported TIFF field type {typ} for tag {tag}")
        size, fmt = _TYPE_INFO[typ]
        total = size * count
        raw_field = self.data[off + 8:off + 12]
        if total <= 4:
            raw = raw_field[:total]
        else:
            val_off = struct.unpack(self.bo + "I", raw_field)[0]
            if val_off + total > len(self.data):
                raise TiffError(f"tag {tag} value out of bounds")
            raw = self.data[val_off:val_off + total]
        if typ == 2:
            value = raw.split(b"\0", 1)[0].decode("latin-1")
        elif typ in (5, 10):
            vals = struct.unpack(self.bo + fmt[0] * (2 * count), raw)
            value = tuple((vals[i], vals[i + 1]) for i in range(0, len(vals), 2))
        else:
            value = struct.unpack(self.bo + fmt * count, raw) if count else ()
            if count == 1:
                value = value[0]
        return tag, typ, count, value

    def read_ifd(self, off):
        n = self.u16(off)
        tags = {}
        for i in range(n):
            tag, typ, count, value = self.entry(off + 2 + i * 12)
            tags[tag] = value
        return tags

    @staticmethod
    def as_tuple(v):
        if v is None:
            return ()
        if isinstance(v, tuple):
            return v
        return (v,)


def _parse_nodata(s):
    if s is None:
        return None
    text = str(s).strip()
    if not text:
        return None
    try:
        v = float(text)
    except ValueError:
        return None
    if math.isnan(v):
        return "nan"
    if v.is_integer() and abs(v) < 1e15:
        return int(v)
    return v


def _parse_geokeys(tags):
    """Return (epsg, model_type) from GeoKeyDirectory."""
    geo = tags.get(34735)
    if not geo:
        return None, None
    geo = tuple(geo)
    if len(geo) < 4:
        return None, None
    nkeys = geo[3]
    epsg = None
    model_type = None
    for i in range(nkeys):
        base = 4 + i * 4
        if base + 4 > len(geo):
            break
        key_id, loc, count, value_offset = geo[base:base + 4]
        if key_id == 1024 and loc == 0:
            model_type = value_offset
        if key_id in (2048, 3072) and loc == 0:
            if value_offset not in (0, 32767):
                epsg = value_offset
    return epsg, model_type


def read_tiff_bytes(data: bytes) -> dict:
    """Decode a classic TIFF from bytes.

    Returns a dict with keys:
      cols, rows, data_type, nodata, geo_transform, epsg, values,
      plus non-serialized metadata under 'meta'.
    ``values`` is a flat row-major list (ints for integer types, floats for float types).
    """
    r = _Reader(data)
    tags = r.read_ifd(r.ifd_off)
    bo = r.bo

    cols = int(r.as_tuple(tags.get(256))[0]) if 256 in tags else None
    rows = int(r.as_tuple(tags.get(257))[0]) if 257 in tags else None
    if cols is None or rows is None:
        raise TiffError("missing ImageWidth/ImageLength")

    bits_list = tuple(r.as_tuple(tags.get(258)))
    bits = bits_list[0] if bits_list else 1
    spp = int(r.as_tuple(tags.get(277))[0]) if 277 in tags else 1
    compression = int(r.as_tuple(tags.get(259))[0]) if 259 in tags else 1
    sample_format_list = tuple(r.as_tuple(tags.get(339))) or (1,)
    sample_format = sample_format_list[0]
    planar = int(r.as_tuple(tags.get(284))[0]) if 284 in tags else 1
    predictor = int(r.as_tuple(tags.get(317))[0]) if 317 in tags else 1

    if planar != 1:
        raise TiffError(f"unsupported PlanarConfiguration {planar} (only chunky/1)")
    if spp != 1:
        raise TiffError(f"unsupported SamplesPerPixel {spp} (single band only)")

    key = (sample_format, bits)
    if key not in _DATA_TYPES:
        raise TiffError(f"unsupported SampleFormat={sample_format} BitsPerSample={bits}")
    data_type = _DATA_TYPES[key]
    _, _, fmt = _TYPE_PARAMS[data_type]
    bytes_per_sample = bits // 8
    dtype = "<" + fmt

    def decompress(chunk, expected_len):
        if compression == 1:
            raw = chunk
        elif compression == 8:
            try:
                raw = zlib.decompress(chunk)
            except zlib.error as exc:
                raise TiffError(f"DEFLATE decode failed: {exc}") from exc
        elif compression == 32773:  # PackBits
            out = bytearray()
            i = 0
            while i < len(chunk):
                n = chunk[i]
                i += 1
                if n < 128:
                    out += chunk[i:i + n + 1]
                    i += n + 1
                elif n > 128:
                    if i >= len(chunk):
                        raise TiffError("truncated PackBits stream")
                    out += bytes([chunk[i]]) * (257 - n)
                    i += 1
            raw = bytes(out)
        else:
            raise TiffError(f"unsupported TIFF compression {compression} (supported: 1, 8, 32773)")
        if len(raw) < expected_len:
            raise TiffError(f"decoded chunk too short: {len(raw)} < {expected_len}")
        return raw

    def decode_chunk(chunk, width, height):
        expected_len = width * height * bytes_per_sample
        raw = decompress(chunk, expected_len)
        raw = raw[:expected_len]
        if predictor == 1:
            unpacker = struct.Struct(("<" if bo == "<" else ">") + fmt * (width * height))
            return unpacker.unpack_from(raw)
        if predictor != 2:
            raise TiffError(f"unsupported TIFF predictor {predictor}")
        if sample_format == 3:
            raise TiffError("predictor 2 on floating point TIFF is invalid")
        unsigned_fmt = {8: "B", 16: "H", 32: "I", 64: "Q"}[bits]
        vals = list(struct.unpack(bo + unsigned_fmt * (width * height), raw))
        mask = (1 << bits) - 1
        for y in range(height):
            base = y * width
            acc = 0
            for x in range(width):
                acc = (acc + vals[base + x]) & mask
                vals[base + x] = acc
        if sample_format == 2:
            signbit = 1 << (bits - 1)
            full = 1 << bits
            vals = [v - full if (v & signbit) else v for v in vals]
        return vals

    tile_w = int(r.as_tuple(tags.get(322))[0]) if 322 in tags else None
    tile_h = int(r.as_tuple(tags.get(323))[0]) if 323 in tags else None
    use_tiles = tile_w is not None and 324 in tags

    values = [None] * (cols * rows)

    if use_tiles:
        offsets = tuple(r.as_tuple(tags.get(324)))
        counts = tuple(r.as_tuple(tags.get(325)))
        tiles_x = (cols + tile_w - 1) // tile_w
        tiles_y = (rows + tile_h - 1) // tile_h
        if len(offsets) < tiles_x * tiles_y or len(counts) < tiles_x * tiles_y:
            raise TiffError("tile offset/count table too short")
        for ty in range(tiles_y):
            for tx in range(tiles_x):
                ti = ty * tiles_x + tx
                chunk = data[offsets[ti]:offsets[ti] + counts[ti]]
                decoded = decode_chunk(chunk, tile_w, tile_h)
                for yy in range(min(tile_h, rows - ty * tile_h)):
                    row_vals = decoded[yy * tile_w:(yy + 1) * tile_w]
                    gy = ty * tile_h + yy
                    n = min(tile_w, cols - tx * tile_w)
                    values[gy * cols + tx * tile_w: gy * cols + tx * tile_w + n] = row_vals[:n]
    else:
        offsets = tuple(r.as_tuple(tags.get(273)))
        counts = tuple(r.as_tuple(tags.get(279)))
        if not offsets or not counts or len(offsets) != len(counts):
            raise TiffError("missing or mismatched StripOffsets/StripByteCounts")
        rps = int(r.as_tuple(tags.get(278))[0]) if 278 in tags else rows
        if rps <= 0:
            raise TiffError("invalid RowsPerStrip")
        strip_index = 0
        for start_row in range(0, rows, rps):
            nrows = min(rps, rows - start_row)
            if strip_index >= len(offsets):
                raise TiffError("strip table shorter than raster")
            chunk = data[offsets[strip_index]:offsets[strip_index] + counts[strip_index]]
            decoded = decode_chunk(chunk, cols, nrows)
            values[start_row * cols:(start_row + nrows) * cols] = decoded
            strip_index += 1

    # Geo transform
    geo_transform = None
    if 34264 in tags:
        m = tuple(r.as_tuple(tags[34264]))
        if len(m) == 16:
            # 4x4 row-major model transformation: X = m0*i + m1*j + m3,
            # Y = m4*i + m5*j + m7; GDAL geotransform = (m3, m0, m1, m7, m4, m5).
            geo_transform = [m[3], m[0], m[1], m[7], m[4], m[5]]
    if geo_transform is None and 33550 in tags and 33922 in tags:
        scale = tuple(r.as_tuple(tags[33550]))
        tie = tuple(r.as_tuple(tags[33922]))
        if len(scale) >= 2 and len(tie) >= 6:
            sx, sy = scale[0], scale[1]
            if sx == 0 and sy == 0:
                geo_transform = None
            else:
                i, j, _, x, y, _ = tie[:6]
                geo_transform = [x - i * sx, sx, 0.0, y + j * sy, 0.0, -sy]

    epsg, model_type = _parse_geokeys(tags)
    nodata = _parse_nodata(tags.get(42113))

    meta = {
        "compression": compression,
        "predictor": predictor,
        "bits_per_sample": bits,
        "sample_format": sample_format,
        "rows_per_strip": int(r.as_tuple(tags.get(278))[0]) if 278 in tags else None,
        "tile_width": tile_w,
        "tile_height": tile_h,
        "model_type": model_type,
    }

    return {
        "cols": cols,
        "rows": rows,
        "data_type": data_type,
        "nodata": nodata,
        "geo_transform": geo_transform,
        "epsg": epsg,
        "values": values,
        "meta": meta,
    }


def read_tiff(path) -> dict:
    p = Path(path)
    return read_tiff_bytes(p.read_bytes())


def write_geotiff(path, values, cols, rows, data_type, geo_transform, epsg,
                  nodata=None, *, compression=8, rows_per_strip=None):
    """Write a minimal classic little-endian single-band GeoTIFF.

    ``values`` is a flat row-major sequence of length cols*rows.
    ``geo_transform`` is (x0, sx, 0, y0, 0, -sy) with north-up pixels (rotated
    terms are not written).
    """
    if data_type not in _TYPE_PARAMS:
        raise TiffError(f"unsupported write data_type {data_type}")
    sample_format, bits, fmt = _TYPE_PARAMS[data_type]
    if len(values) != cols * rows:
        raise TiffError(f"values length {len(values)} != {cols}*{rows}")
    if compression not in (1, 8):
        raise TiffError("write_geotiff supports compression 1 or 8")
    bo = "<"

    x0, sx, rx, y0, ry, sy = geo_transform
    if rx != 0 or ry != 0:
        raise TiffError("write_geotiff only supports north-up geotransforms")
    if sy >= 0:
        raise TiffError("write_geotiff expects a negative y pixel size")
    px = abs(sx)
    py = abs(sy)

    if rows_per_strip is None:
        rows_per_strip = max(1, min(rows, 16))
    rows_per_strip = max(1, min(rows_per_strip, rows))

    # Encode strips
    packer = struct.Struct(bo + fmt * cols)
    strips = []
    for start in range(0, rows, rows_per_strip):
        n = min(rows_per_strip, rows - start)
        raw = bytearray()
        for y in range(start, start + n):
            raw += packer.pack(*values[y * cols:(y + 1) * cols])
        payload = zlib.compress(bytes(raw), 9) if compression == 8 else bytes(raw)
        strips.append(payload)

    # GeoKeys
    geokeys = []
    if epsg == 4326 or (epsg is not None and 4326 == epsg):
        geokeys = [
            (1024, 0, 1, 2),      # GTModelTypeGeoKey = geographic
            (1025, 0, 1, 1),      # GTRasterTypeGeoKey = PixelIsArea
            (2048, 0, 1, 4326),   # GeographicTypeGeoKey
            (2054, 0, 1, 9102),   # GeogAngularUnitsGeoKey = degree
        ]
    elif epsg is not None:
        geokeys = [
            (1024, 0, 1, 1),      # GTModelTypeGeoKey = projected
            (1025, 0, 1, 1),      # GTRasterTypeGeoKey = PixelIsArea
            (3072, 0, 1, int(epsg)),  # ProjectedCSTypeGeoKey
            (3076, 0, 1, 9001),   # ProjLinearUnitsGeoKey = metre
        ]
    geokey_dir = [1, 1, 0, len(geokeys)]
    for entry in geokeys:
        geokey_dir.extend(entry)

    # Build tag list: (tag, type, count, payload_bytes)
    def short_payload(vals):
        return struct.pack(bo + "H" * len(vals), *vals)

    def long_payload(vals):
        return struct.pack(bo + "I" * len(vals), *vals)

    def double_payload(vals):
        return struct.pack(bo + "d" * len(vals), *vals)

    def ascii_payload(s):
        return s.encode("ascii") + b"\0"

    specs = []
    specs.append((256, 4, 1, long_payload([cols])))
    specs.append((257, 4, 1, long_payload([rows])))
    specs.append((258, 3, 1, short_payload([bits])))
    specs.append((259, 3, 1, short_payload([compression])))
    specs.append((262, 3, 1, short_payload([1])))  # BlackIsZero
    # StripOffsets payload filled later
    strip_offsets_payload = long_payload([0] * len(strips))
    specs.append((273, 4, len(strips), strip_offsets_payload))
    specs.append((277, 3, 1, short_payload([1])))
    specs.append((278, 4, 1, long_payload([rows_per_strip])))
    specs.append((279, 4, len(strips), long_payload([len(s) for s in strips])))
    specs.append((284, 3, 1, short_payload([1])))
    specs.append((317, 3, 1, short_payload([1])))
    specs.append((339, 3, 1, short_payload([sample_format])))
    specs.append((33550, 12, 3, double_payload([px, py, 0.0])))
    specs.append((33922, 12, 6, double_payload([0.0, 0.0, 0.0, x0, y0, 0.0])))
    if geokeys:
        specs.append((34735, 3, len(geokey_dir), short_payload(geokey_dir)))
    if nodata is not None:
        nd_text = format_nodata_ascii(nodata)
        payload = ascii_payload(nd_text)
        specs.append((42113, 2, len(payload), payload))
    specs.sort(key=lambda s: s[0])

    n = len(specs)
    ifd_start = 8
    after_ifd = ifd_start + 2 + 12 * n + 4
    # Place external tag payloads first (aligned to 2), then strips.
    cursor = (after_ifd + 1) & ~1
    external = {}
    for tag, typ, count, payload in specs:
        if len(payload) > 4:
            if cursor & 1:
                cursor += 1
            external[tag] = cursor
            cursor += len(payload)
    if cursor & 1:
        cursor += 1
    strip_offsets = []
    for payload in strips:
        strip_offsets.append(cursor)
        cursor += len(payload)

    # Now replace StripOffsets payload with actual offsets.
    specs = [
        (tag, typ, count,
         long_payload(strip_offsets) if tag == 273 else payload)
        for (tag, typ, count, payload) in specs
    ]

    out = bytearray()
    out += b"II" + struct.pack(bo + "HI", 42, ifd_start)
    out += struct.pack(bo + "H", n)
    for tag, typ, count, payload in specs:
        out += struct.pack(bo + "HHI", tag, typ, count)
        if len(payload) <= 4:
            out += payload + b"\0" * (4 - len(payload))
        else:
            out += struct.pack(bo + "I", external[tag])
    out += struct.pack(bo + "I", 0)  # next IFD
    # Pad to first external payload / strip (should already be exact).
    for tag, typ, count, payload in specs:
        if len(payload) > 4:
            off = external[tag]
            if len(out) < off:
                out += b"\0" * (off - len(out))
            if len(out) != off:
                raise TiffError("internal writer offset mismatch")
            out += payload
    # Strips
    for payload, off in zip(strips, strip_offsets):
        if len(out) < off:
            out += b"\0" * (off - len(out))
        if len(out) != off:
            raise TiffError("internal writer strip offset mismatch")
        out += payload
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(bytes(out))
    return {"strip_offsets": strip_offsets, "size": len(out)}


def format_nodata_ascii(nodata):
    if isinstance(nodata, str):
        return nodata
    if isinstance(nodata, int):
        return str(nodata)
    v = float(nodata)
    if v.is_integer() and abs(v) < 1e15:
        return str(int(v))
    return format(v, ".17g")


def normalize_number_for_json(v, data_type):
    """Keep Float32 values exactly round-trippable while avoiding 17-digit noise."""
    if isinstance(v, int):
        return v
    if math.isnan(v):
        return None
    if math.isinf(v):
        return "Infinity" if v > 0 else "-Infinity"
    if data_type in ("Float32", "Float64"):
        if data_type == "Float32":
            # 9 significant digits round-trips IEEE-754 binary32 exactly.
            return float(format(v, ".9g"))
        return float(format(v, ".17g"))
    return v


def dump_dict(decoded: dict, *, normalize=True, include_values=True) -> dict:
    """Build the standard dump_tiff JSON object from a read_tiff() result."""
    dt = decoded["data_type"]
    values = decoded["values"]
    if normalize:
        values = [normalize_number_for_json(float(v), dt) if dt in ("Float32", "Float64") else int(v) for v in values]
    else:
        values = list(values)
    out = {
        "cols": decoded["cols"],
        "rows": decoded["rows"],
        "data_type": dt,
        "nodata": decoded["nodata"],
        "geo_transform": decoded["geo_transform"],
        "epsg": decoded["epsg"],
    }
    if include_values:
        out["values"] = values
    return out


def write_dump_json(path, decoded: dict):
    import json
    obj = dump_dict(decoded)
    text = json.dumps(obj, separators=(",", ":"), allow_nan=False) + "\n"
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")
