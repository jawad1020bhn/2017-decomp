#!/usr/bin/env python3
"""
pes17_gameplay_tool.py — Offline PES 2017 Gameplay CPK Builder, Patcher & Verifier.

Zero external dependencies (Python 3 stdlib only).
Zero runtime FPS cost (all assets are loaded once by PES 2017 at match start).

Reads a base PES 2017 gameplay CPK (e.g. "pes database/Realistic Gameplay Update.cpk"),
unpacks CRIWARE @UTF / TOC / CRILAYLA / Konami WESYS (zlib) assets, applies calibrated
presets to verified engine parameters (constant_*.bin + EXE-verified JSON files),
repairs broken JSON syntax, strips junk root entries, and emits a clean, strictly
sorted, 512-byte-aligned CRIWARE CPK v7 (and optional Sider livecpk directory).

Commands:
  build   --base <cpk> --out <cpk> [--preset fl27|balanced|sim_slow] [--livecpk <dir>]
  verify  <cpk>
  inspect <cpk>
  diff    <base_cpk> <new_cpk>
  extract <cpk> <outdir>
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import struct
import sys
import zlib
from dataclasses import dataclass
from typing import Any

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

CPK_ALIGN = 512
CONTENT_OFFSET = 2048
WESYS_MAGIC = b"\x00\x10\x51\x57\x45\x53\x59\x53"  # \x00\x10QWESYS
JUNK_FILENAMES = {"?></@#b.txt", "Youtube..URL"}

# @UTF column types
UTF_U8 = 0
UTF_I8 = 1
UTF_U16 = 2
UTF_I16 = 3
UTF_U32 = 4
UTF_I32 = 5
UTF_U64 = 6
UTF_I64 = 7
UTF_F32 = 8
UTF_STR = 10
UTF_DATA = 11

# @UTF storage flags
UTF_STORAGE_ZERO = 0x10
UTF_STORAGE_CONST = 0x30
UTF_STORAGE_PERROW = 0x50


# ---------------------------------------------------------------------------
# CRILAYLA decompressor (matches CRIWARE runtime specification)
# ---------------------------------------------------------------------------

def decompress_crilayla(src: bytes) -> bytes:
    if src[:8] != b"CRILAYLA":
        raise ValueError(f"Expected CRILAYLA magic, got {src[:8]!r}")
    uncomp_size, header_offset = struct.unpack_from("<II", src, 8)
    raw_hdr_pos = 0x10 + header_offset
    if raw_hdr_pos + 0x100 > len(src):
        raise ValueError("CRILAYLA stream truncated before uncompressed header")

    result = bytearray(uncomp_size + 0x100)
    result[:0x100] = src[raw_hdr_pos : raw_hdr_pos + 0x100]

    stream_end = raw_hdr_pos - 1
    out_end = 0x100 + uncomp_size - 1
    bytes_out = 0
    bit_pool = 0
    bits_left = 0

    def get_bits(n: int) -> int:
        nonlocal stream_end, bit_pool, bits_left
        while bits_left < n:
            if stream_end < 0x10:
                raise ValueError("CRILAYLA bitstream underflow")
            bit_pool = (bit_pool << 8) | src[stream_end]
            stream_end -= 1
            bits_left += 8
        bits_left -= n
        return (bit_pool >> bits_left) & ((1 << n) - 1)

    vle_lens = (2, 3, 5, 8)
    while bytes_out < uncomp_size:
        if get_bits(1) == 1:
            backref_off = out_end - bytes_out + get_bits(13) + 3
            backref_len = 3
            for vl in vle_lens:
                lv = get_bits(vl)
                backref_len += lv
                if lv != (1 << vl) - 1:
                    break
            else:
                while True:
                    lv = get_bits(8)
                    backref_len += lv
                    if lv != 255:
                        break
            for _ in range(backref_len):
                if bytes_out >= uncomp_size:
                    break
                result[out_end - bytes_out] = result[backref_off]
                backref_off -= 1
                bytes_out += 1
        else:
            result[out_end - bytes_out] = get_bits(8)
            bytes_out += 1
    return bytes(result)


# ---------------------------------------------------------------------------
# Konami WESYS wrapper (used by common/match/constant/constant_*.bin)
# ---------------------------------------------------------------------------

def is_wesys(raw: bytes) -> bool:
    return len(raw) >= 16 and raw[3:8] == b"WESYS"


def unpack_wesys(raw: bytes) -> tuple[bytes, bytes]:
    if not is_wesys(raw):
        raise ValueError("Not a WESYS container")
    comp_sz, uncomp_sz = struct.unpack_from("<II", raw, 8)
    payload = raw[16 : 16 + comp_sz]
    if len(payload) != comp_sz:
        raise ValueError(f"WESYS payload truncated: got {len(payload)}, expected {comp_sz}")
    dec = zlib.decompress(payload)
    if len(dec) != uncomp_sz:
        raise ValueError(f"WESYS size mismatch: got {len(dec)}, expected {uncomp_sz}")
    return raw[:8], dec


def pack_wesys(prefix8: bytes, dec: bytes) -> bytes:
    assert len(prefix8) == 8
    zdata = zlib.compress(dec, level=9)
    return prefix8 + struct.pack("<II", len(zdata), len(dec)) + zdata


# ---------------------------------------------------------------------------
# CRIWARE @UTF parser & builder
# ---------------------------------------------------------------------------

def parse_utf(raw: bytes) -> tuple[list[dict[str, Any]], list[tuple[str, int, int, Any]]]:
    if raw[:4] != b"@UTF":
        raise ValueError(f"Expected @UTF magic, got {raw[:4]!r}")
    rows_off = struct.unpack_from(">I", raw, 8)[0] + 8
    str_off = struct.unpack_from(">I", raw, 12)[0] + 8
    data_off = struct.unpack_from(">I", raw, 16)[0] + 8
    ncols, row_len, nrows = struct.unpack_from(">HHI", raw, 24)

    def rstr(o: int) -> str:
        end = raw.index(b"\x00", str_off + o)
        return raw[str_off + o : end].decode("utf-8", errors="replace")

    def rval(t: int, pos: int) -> tuple[Any, int]:
        if t == UTF_U8:
            return struct.unpack_from(">B", raw, pos)[0], pos + 1
        if t == UTF_I8:
            return struct.unpack_from(">b", raw, pos)[0], pos + 1
        if t == UTF_U16:
            return struct.unpack_from(">H", raw, pos)[0], pos + 2
        if t == UTF_I16:
            return struct.unpack_from(">h", raw, pos)[0], pos + 2
        if t == UTF_U32:
            return struct.unpack_from(">I", raw, pos)[0], pos + 4
        if t == UTF_I32:
            return struct.unpack_from(">i", raw, pos)[0], pos + 4
        if t == UTF_U64:
            return struct.unpack_from(">Q", raw, pos)[0], pos + 8
        if t == UTF_I64:
            return struct.unpack_from(">q", raw, pos)[0], pos + 8
        if t == UTF_F32:
            return struct.unpack_from(">f", raw, pos)[0], pos + 4
        if t == UTF_STR:
            return rstr(struct.unpack_from(">I", raw, pos)[0]), pos + 4
        if t == UTF_DATA:
            do, dl = struct.unpack_from(">II", raw, pos)
            return raw[data_off + do : data_off + do + dl], pos + 8
        raise ValueError(f"Unsupported @UTF type {t}")

    p = 32
    cols: list[tuple[str, int, int, Any]] = []
    for _ in range(ncols):
        fl = raw[p]
        p += 1
        no = struct.unpack_from(">I", raw, p)[0]
        p += 4
        t, s = fl & 0x0F, fl & 0xF0
        cv = None
        if s == UTF_STORAGE_CONST:
            cv, p = rval(t, p)
        cols.append((rstr(no), t, s, cv))

    rows: list[dict[str, Any]] = []
    for r in range(nrows):
        rp = rows_off + r * row_len
        row: dict[str, Any] = {}
        for nm, t, s, cv in cols:
            if s == UTF_STORAGE_CONST:
                row[nm] = cv
            elif s == UTF_STORAGE_PERROW:
                row[nm], rp = rval(t, rp)
            else:
                row[nm] = None
        rows.append(row)
    return rows, cols


def _align(n: int, a: int) -> int:
    return (n + a - 1) & ~(a - 1)


def build_utf(
    table_name: str,
    schema: list[tuple[str, int, int, Any]],
    rows: list[dict[str, Any]],
) -> bytes:
    """Serialize a CRIWARE @UTF table. schema items: (name, type, storage, const_val)."""
    str_pool = bytearray()
    str_map: dict[str, int] = {}

    def intern(s: str) -> int:
        if s not in str_map:
            str_map[s] = len(str_pool)
            str_pool.extend(s.encode("utf-8") + b"\x00")
        return str_map[s]

    data_pool = bytearray()

    def encode_val(t: int, v: Any) -> bytes:
        if t == UTF_U8:
            return struct.pack(">B", v)
        if t == UTF_I8:
            return struct.pack(">b", v)
        if t == UTF_U16:
            return struct.pack(">H", v)
        if t == UTF_I16:
            return struct.pack(">h", v)
        if t == UTF_U32:
            return struct.pack(">I", v)
        if t == UTF_I32:
            return struct.pack(">i", v)
        if t == UTF_U64:
            return struct.pack(">Q", v)
        if t == UTF_I64:
            return struct.pack(">q", v)
        if t == UTF_F32:
            return struct.pack(">f", v)
        if t == UTF_STR:
            return struct.pack(">I", intern(str(v)))
        if t == UTF_DATA:
            off = len(data_pool)
            data_pool.extend(v)
            return struct.pack(">II", off, len(v))
        raise ValueError(f"Unsupported @UTF type {t}")

    # CRIWARE convention: <NULL> first, then table name
    intern("<NULL>")
    table_name_off = intern(table_name)

    col_buf = bytearray()
    for nm, t, s, cv in schema:
        col_buf.append((s & 0xF0) | (t & 0x0F))
        col_buf.extend(struct.pack(">I", intern(nm)))
        if s == UTF_STORAGE_CONST:
            col_buf.extend(encode_val(t, cv))

    row_buf = bytearray()
    row_len = 0
    for idx, row in enumerate(rows):
        start = len(row_buf)
        for nm, t, s, _cv in schema:
            if s == UTF_STORAGE_PERROW:
                row_buf.extend(encode_val(t, row[nm]))
        if idx == 0:
            row_len = len(row_buf) - start
        else:
            assert len(row_buf) - start == row_len

    # Layout relative to byte 8 of the @UTF packet
    rows_off_abs = 32 + len(col_buf)
    str_off_abs = rows_off_abs + len(row_buf)
    data_off_abs = str_off_abs + len(str_pool)
    total_abs = _align(data_off_abs + len(data_pool), 8)
    pad = b"\x00" * (total_abs - (data_off_abs + len(data_pool)))

    hdr = struct.pack(
        ">4sIIIIIHHI",
        b"@UTF",
        total_abs - 8,
        rows_off_abs - 8,
        str_off_abs - 8,
        data_off_abs - 8,
        table_name_off,
        len(schema),
        row_len,
        len(rows),
    )
    return hdr + bytes(col_buf) + bytes(row_buf) + bytes(str_pool) + bytes(data_pool) + pad


def _cpk_chunk(tag: bytes, utf_bytes: bytes, pad_to: int = 0) -> bytes:
    # Exact 16-byte CRI chunk header: 4B magic, u32 unk(0xFF), u64 payload_size
    header = struct.pack("<4sIQ", tag, 0xFF, len(utf_bytes))
    chunk = header + utf_bytes
    if pad_to:
        rem = len(chunk) % pad_to
        if rem:
            chunk += b"\x00" * (pad_to - rem)
    return chunk


# ---------------------------------------------------------------------------
# CPK reader / writer
# ---------------------------------------------------------------------------

@dataclass
class CpkEntry:
    dir_name: str
    file_name: str
    raw_bytes: bytes      # As stored in CPK (may be CRILAYLA-compressed)
    extract_size: int     # Uncompressed size
    file_id: int
    user_string: str = "<NULL>"

    @property
    def path(self) -> str:
        return f"{self.dir_name}/{self.file_name}" if self.dir_name else self.file_name


def read_cpk(path: str) -> tuple[dict[str, Any], list[CpkEntry]]:
    with open(path, "rb") as fp:
        data = fp.read()
    if data[:4] != b"CPK ":
        raise ValueError(f"{path}: invalid CPK magic {data[:4]!r}")
    hdr_sz = struct.unpack_from("<Q", data, 8)[0]
    hdr_rows, _ = parse_utf(data[16 : 16 + hdr_sz])
    hdr = hdr_rows[0]

    toc_off = hdr["TocOffset"]
    toc_sz = struct.unpack_from("<Q", data, toc_off + 8)[0]
    if data[toc_off : toc_off + 4] != b"TOC ":
        raise ValueError(f"{path}: invalid TOC magic at {toc_off}")
    toc_rows, _ = parse_utf(data[toc_off + 16 : toc_off + 16 + toc_sz])

    base = min(hdr["ContentOffset"], toc_off)
    entries: list[CpkEntry] = []
    for r in toc_rows:
        fo = base + r["FileOffset"]
        fs = r["FileSize"]
        if fo + fs > len(data):
            raise ValueError(f"{path}: entry {r['DirName']}/{r['FileName']} out of bounds")
        entries.append(
            CpkEntry(
                dir_name=r["DirName"],
                file_name=r["FileName"],
                raw_bytes=data[fo : fo + fs],
                extract_size=r["ExtractSize"],
                file_id=r["ID"],
                user_string=r["UserString"] if r["UserString"] is not None else "<NULL>",
            )
        )
    return hdr, entries


def entry_uncompressed_bytes(e: CpkEntry) -> bytes:
    if e.raw_bytes[:8] == b"CRILAYLA":
        return decompress_crilayla(e.raw_bytes)
    return e.raw_bytes


def write_cpk(entries: list[CpkEntry], out_path: str, tvers: str = "RealGameplay CPK Tool 1.0") -> None:
    """Write a clean, strictly sorted (Sorted=1), 512-byte-aligned CRIWARE CPK v7."""
    # Strict ASCII lexicographical order required when Sorted=1
    ordered = sorted(entries, key=lambda e: (e.dir_name.encode("ascii", "replace"), e.file_name.encode("ascii", "replace")))

    content = bytearray()
    toc_rows: list[dict[str, Any]] = []
    enabled_packed = 0
    enabled_data = 0

    for idx, e in enumerate(ordered, start=1):
        off = len(content)
        assert off % CPK_ALIGN == 0
        raw = e.raw_bytes
        content.extend(raw)
        rem = len(content) % CPK_ALIGN
        if rem:
            content.extend(b"\x00" * (CPK_ALIGN - rem))

        fs = len(raw)
        es = e.extract_size
        enabled_packed += fs
        enabled_data += es
        toc_rows.append(
            {
                "DirName": e.dir_name,
                "FileName": e.file_name,
                "FileSize": fs,
                "ExtractSize": es,
                "FileOffset": off,
                "ID": idx,
                "UserString": e.user_string or "<NULL>",
                "CRC": zlib.crc32(raw) & 0xFFFFFFFF,
            }
        )

    toc_schema = [
        ("DirName", UTF_STR, UTF_STORAGE_PERROW, None),
        ("FileName", UTF_STR, UTF_STORAGE_PERROW, None),
        ("FileSize", UTF_U32, UTF_STORAGE_PERROW, None),
        ("ExtractSize", UTF_U32, UTF_STORAGE_PERROW, None),
        ("FileOffset", UTF_U64, UTF_STORAGE_PERROW, None),
        ("ID", UTF_U32, UTF_STORAGE_PERROW, None),
        ("UserString", UTF_STR, UTF_STORAGE_CONST, "<NULL>"),
        ("CRC", UTF_U32, UTF_STORAGE_PERROW, None),
    ]
    toc_utf = build_utf("CpkTocInfo", toc_schema, toc_rows)
    toc_chunk = _cpk_chunk(b"TOC ", toc_utf, pad_to=CPK_ALIGN)

    toc_offset = CONTENT_OFFSET + len(content)
    # Minimal canonical CPK v7 header (TOC-only, CpkMode=1; omits optional TocCrc/GTOC/ETOC)
    cpk_schema = [
        ("UpdateDateTime", UTF_U64, UTF_STORAGE_PERROW, None),
        ("FileSize", UTF_U64, UTF_STORAGE_ZERO, None),
        ("ContentOffset", UTF_U64, UTF_STORAGE_PERROW, None),
        ("ContentSize", UTF_U64, UTF_STORAGE_PERROW, None),
        ("TocOffset", UTF_U64, UTF_STORAGE_PERROW, None),
        ("TocSize", UTF_U64, UTF_STORAGE_PERROW, None),
        ("TocCrc", UTF_U32, UTF_STORAGE_ZERO, None),
        ("EtocOffset", UTF_U64, UTF_STORAGE_ZERO, None),
        ("EtocSize", UTF_U64, UTF_STORAGE_ZERO, None),
        ("ItocOffset", UTF_U64, UTF_STORAGE_ZERO, None),
        ("ItocSize", UTF_U64, UTF_STORAGE_ZERO, None),
        ("ItocCrc", UTF_U32, UTF_STORAGE_ZERO, None),
        ("GtocOffset", UTF_U64, UTF_STORAGE_ZERO, None),
        ("GtocSize", UTF_U64, UTF_STORAGE_ZERO, None),
        ("GtocCrc", UTF_U32, UTF_STORAGE_ZERO, None),
        ("EnabledPackedSize", UTF_U64, UTF_STORAGE_PERROW, None),
        ("EnabledDataSize", UTF_U64, UTF_STORAGE_PERROW, None),
        ("TotalDataSize", UTF_U64, UTF_STORAGE_ZERO, None),
        ("Tocs", UTF_U32, UTF_STORAGE_ZERO, None),
        ("Files", UTF_U32, UTF_STORAGE_PERROW, None),
        ("Groups", UTF_U32, UTF_STORAGE_PERROW, None),
        ("Attrs", UTF_U32, UTF_STORAGE_PERROW, None),
        ("TotalFiles", UTF_U32, UTF_STORAGE_ZERO, None),
        ("Directories", UTF_U32, UTF_STORAGE_ZERO, None),
        ("Updates", UTF_U32, UTF_STORAGE_ZERO, None),
        ("Version", UTF_U16, UTF_STORAGE_PERROW, None),
        ("Revision", UTF_U16, UTF_STORAGE_PERROW, None),
        ("Align", UTF_U16, UTF_STORAGE_PERROW, None),
        ("Sorted", UTF_U16, UTF_STORAGE_PERROW, None),
        ("EID", UTF_U16, UTF_STORAGE_ZERO, None),
        ("CpkMode", UTF_U32, UTF_STORAGE_PERROW, None),
        ("Tvers", UTF_STR, UTF_STORAGE_PERROW, None),
        ("Comment", UTF_STR, UTF_STORAGE_ZERO, None),
        ("Codec", UTF_U32, UTF_STORAGE_PERROW, None),
        ("DpkItoc", UTF_U32, UTF_STORAGE_PERROW, None),
    ]
    cpk_row = {
        "UpdateDateTime": 1,
        "ContentOffset": CONTENT_OFFSET,
        "ContentSize": len(content),
        "TocOffset": toc_offset,
        "TocSize": len(toc_chunk),
        "EnabledPackedSize": enabled_packed,
        "EnabledDataSize": enabled_data,
        "Files": len(ordered),
        "Groups": 0,
        "Attrs": 0,
        "Version": 7,
        "Revision": 2,
        "Align": CPK_ALIGN,
        "Sorted": 1,
        "CpkMode": 1,
        "Tvers": tvers,
        "Codec": 0,
        "DpkItoc": 0,
    }
    cpk_utf = build_utf("CpkHeader", cpk_schema, [cpk_row])
    cpk_chunk = _cpk_chunk(b"CPK ", cpk_utf)
    if len(cpk_chunk) > CONTENT_OFFSET - 6:
        raise ValueError("CPK header overflowed ContentOffset")

    header_block = bytearray(CONTENT_OFFSET)
    header_block[: len(cpk_chunk)] = cpk_chunk
    header_block[CONTENT_OFFSET - 6 : CONTENT_OFFSET] = b"(c)CRI"

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "wb") as fp:
        fp.write(header_block)
        fp.write(content)
        fp.write(toc_chunk)


# ---------------------------------------------------------------------------
# Konami constant_*.bin section parser & float patcher
# ---------------------------------------------------------------------------

def parse_const_sections(dec: bytes) -> dict[str, tuple[int, int]]:
    """Return {section_name: (data_offset, data_len)}."""
    cnt, hdr_off = struct.unpack_from("<II", dec, 0)
    out: dict[str, tuple[int, int]] = {}
    for i in range(cnt):
        doff, dlen, noff = struct.unpack_from("<III", dec, hdr_off + i * 12)
        end = dec.index(b"\x00", noff)
        name = dec[noff:end].decode("ascii")
        if doff + dlen > len(dec):
            raise ValueError(f"Section {name} out of bounds")
        out[name] = (doff, dlen)
    return out


def set_const_float(buf: bytearray, secs: dict[str, tuple[int, int]], sec_name: str, off: int, new_val: float) -> float:
    if sec_name not in secs:
        raise KeyError(f"Section {sec_name} missing")
    doff, dlen = secs[sec_name]
    if off < 0 or off + 4 > dlen:
        raise IndexError(f"{sec_name}+{off:#x} out of range (len={dlen})")
    old_val = struct.unpack_from("<f", buf, doff + off)[0]
    if not math.isfinite(old_val):
        raise ValueError(f"Refusing to overwrite non-finite slot {sec_name}+{off:#x}")
    struct.pack_into("<f", buf, doff + off, float(new_val))
    return old_val


def scale_const_float(buf: bytearray, secs: dict[str, tuple[int, int]], sec_name: str, off: int, factor: float) -> tuple[float, float]:
    doff, dlen = secs[sec_name]
    if off < 0 or off + 4 > dlen:
        raise IndexError(f"{sec_name}+{off:#x} out of range (len={dlen})")
    old_val = struct.unpack_from("<f", buf, doff + off)[0]
    if not math.isfinite(old_val):
        raise ValueError(f"Refusing to scale non-finite slot {sec_name}+{off:#x}")
    new_val = round(old_val * factor, 4)
    struct.pack_into("<f", buf, doff + off, new_val)
    return old_val, new_val


# ---------------------------------------------------------------------------
# Comment-preserving JSON patcher (handles Konami's // and leading-, syntax)
# ---------------------------------------------------------------------------

def patch_json_key_number(txt: str, key: str, new_val: int | float) -> tuple[str, bool]:
    """Replace a numeric value for an active (uncommented) `"key" : <num>` while preserving comments."""
    pattern = re.compile(rf'(?m)^([ \t,]*"{re.escape(key)}"\s*:\s*)(-?\d+(?:\.\d+)?)')
    val_str = f"{new_val:.4f}".rstrip("0").rstrip(".") if isinstance(new_val, float) else str(new_val)
    if isinstance(new_val, float) and "." not in val_str:
        val_str += ".0"
    new_txt, n = pattern.subn(rf"\g<1>{val_str}", txt, count=1)
    return new_txt, n > 0


def patch_json_key_array(txt: str, key: str, values: list[int | float]) -> tuple[str, bool]:
    """Replace an inline array value for an active (uncommented) `"key" : [...]` while preserving comments."""
    arr_str = "[" + ", ".join(str(v) for v in values) + "]"
    pattern = re.compile(rf'(?m)^([ \t,]*"{re.escape(key)}"\s*:\s*)\[[^\]]*\]')
    new_txt, n = pattern.subn(rf"\g<1>{arr_str}", txt, count=1)
    return new_txt, n > 0


def parse_konami_json(txt: str) -> Any:
    """Validate Konami-style JSON (allows //, /* */, trailing commas, and leading commas after comments)."""
    s = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', lambda m: m.group(1) or "", txt, flags=re.S)
    # Remove trailing commas before } or ]
    s = re.sub(r",\s*([}\]])", r"\1", s)
    # Convert Konami's leading commas after { (e.g. `{ ,"k": 1 }`) into valid JSON
    s = re.sub(r"([{\[])\s*,", r"\1", s)
    # Collapse accidental double commas left after stripping comments
    s = re.sub(r",\s*,+", ",", s)
    return json.loads(s)


# ---------------------------------------------------------------------------
# Presets (calibrated for FL27-grade PES 2017 realism)
# ---------------------------------------------------------------------------

PRESETS: dict[str, dict[str, Any]] = {
    "fl27": {
        "description": "Football Life 27 realism target — weighty ball physics, non-sticky first touch, nerfed crosses, physical midfield duels & fouls, human AI tempo, late-game fatigue.",
        "ball_json": {
            "boundRate": 0.31,
            "frictionBoundRate": 0.31,
            "frictionRollRateMax": 0.74,
            "frictionRollRateMin": 0.62,
            "stopSpeed": 0.32,
            "dragSpeedMin": 80.0,
            "dragSpeedMax": 92.0,
            "airRegistNormal": 0.56,
            "magnusRate": 0.036,
            "topSpinRiseDecRate": 1.18,
            "topSpinDownDecRate": 1.28,
            "nonSpinRate": 1.32,
            "nonSpinMin": 40.0,
            "nonSpinMax": 94.0,
            "grounderFrictionRate": 0.985,
        },
        "centering": {
            "centeringCurveBase": 5.1,
            "centeringCurveAdjustMax": 3.4,
            "centeringMaxSpeedHigh": 84.5,
            "centeringMaxSpeedLow": 80.5,
        },
        "stamina": {
            "defenceTired": 2.15,
            "dribbleTired": 0.55,
            "speedTired": 1.25,
            "contactTired": 0.25,
            "jostleTired": 1.25,
            "metabolism": 11.2,
            "dashTired": 1.45,
        },
        "injury": {
            "levelDamageMicro": 165,
            "levelDamageMinor": 235,
            "levelDamageMiddle": 290,
            "levelDamageSerious": 430,
        },
        "throughpass_json": {
            "angleAddValue": 2.4,
            "angleWidthMin": 8.2,
        },
        "cpu_level": {
            "is_cheat": 0,
            "dfPassCourseCut": [0, 0, 1, 1, 1, 1],
            "dfSlidingTackle": [0, 1, 1, 1, 1, 1],
            "bpDribbleMatchUp": [0, 0, 1, 1, 1, 1],
            "dfDribbleReactionAddWait": [8, 6, 4, 2, 1, 0],
            "dfKickReactionAddWait": [8, 6, 4, 2, 1, 0],
            "bpPassTimingAddWait": [10, 7, 5, 3, 2, 1],
            "bpShootTimingAddWait": [8, 6, 4, 2, 1, 0],
        },
        # Verified constant_match.bin -> ball.o float32 slots
        "const_match_ball": {
            0x090: 0.098,   # magnusRate / curve multiplier (base 0.085)
            0x098: 0.976,   # air drag damping (base 0.980)
            0x078: 94.0,    # nonSpinMax (base 96.995)
            0x07c: 54.0,    # nonSpinMin (base 56.995)
            # 5 pitch conditions (normal, wet, heavy, snow, turf)
            0x140: 0.62, 0x144: 0.66, 0x148: 0.58, 0x14c: 0.45, 0x150: 0.65,  # boundRate
            0x160: 0.64, 0x164: 0.60, 0x168: 0.68, 0x16c: 0.08, 0x170: 0.66,  # frictionBound
            0x180: 0.19, 0x184: 0.17, 0x188: 0.27, 0x18c: 0.15, 0x190: 0.21,  # roll friction drag
            0x1a0: 0.948, 0x1a4: 0.956, 0x1a8: 0.935, 0x1ac: 0.948, 0x1b0: 0.985,  # bounce speed keep
            0x1c0: 0.985, 0x1c4: 0.989, 0x1c8: 0.979, 0x1cc: 0.942, 0x1d0: 0.987,  # roll speed keep
            0x220: 0.072, 0x224: 0.062, 0x228: 0.052, 0x22c: 0.072, 0x230: 0.072,  # spin retention
        },
        # Verified constant_player.bin section scale/set overrides
        "const_player_set": {
            "centering.o": {0x028: 5.1, 0x02c: 3.4, 0x030: 84.5, 0x034: 80.5},
            "sliding.o":   {0x000: 4.35, 0x004: 0.78, 0x008: 9.6, 0x00c: 1.28, 0x010: 0.86},
            "contact.o":   {0x008: 0.50, 0x00c: 0.50, 0x010: 0.56, 0x020: 0.66, 0x024: 0.56, 0x028: 0.86, 0x02c: 0.86, 0x030: 32.0, 0x034: 24.0},
            "tackle.o":    {0x008: 0.44, 0x00c: 0.54, 0x010: 0.44, 0x014: 0.54, 0x018: 0.74, 0x028: 1.62, 0x030: 1.88},
            "dribble.o":   {0x004: 48.0, 0x044: 0.76},
            "trap.o":      {0x018: 0.46, 0x030: 0.38},
        },
        "const_player_scale": {
            "shoot.o":       ([0x050, 0x054, 0x058, 0x05c, 0x060, 0x064, 0x070, 0x074, 0x078, 0x07c], 0.96),
            "throughpass.o": ([0x030, 0x034, 0x038, 0x03c], 0.95),
            "gk.o":          ([0x018, 0x01c, 0x020, 0x024, 0x028], 0.94),
        },
        "const_team_scale": {
            "defence.o": ([0x010, 0x014, 0x018, 0x01c], 0.92),
        },
        # --- v2.0 Double Next-Gen AI & Behavior-Tree Layers (pure CPK, zero EXE edit) ---
        "anti_park_bus": True,          # CoachAttackLevelChange.o Shape8: DEFENSIVE -> BALANCE
        "counter_timer_char": "9",      # IsCounter.o / IsChanceCounter.o: 5s -> 9s
        "base_position": {
            "lengthOf": 44.5,
            "lengthDf": 27.5,
            "offencWideLength": 61.0,
            "dfLineWidth_3": 16.5,
            "dfLineWidth_4": 21.0,
            "dfLineWidth_5": 25.5,
            "dfLineCloseRate": 0.82,
            "pressRate": 6.8,
            "defenceCompact": 41,
            "minDistMF_FW": 1.8,
            "minDistMF_DF": 2.0,
            "moveStartDist": 0.6,
            "forceDashDist": 7.8,
            "maxWaitTime": 18.0,
            "gksHalfLineRateX_SB": 9.5,
            "gksPenaltyLineRateX_DF": 7.5,
            "adjustXFromAttackAwareness3": 3.5,
            "adjustXFromAttackAwareness4": 6.5,
            "slideDistMax": 4.2,
            "slideDistMin": 2.0,
        },
        "line_break": {
            "checkZ": 26.0,
            "checkZ_good": 32.0,
            "checkBallDist": 35.0,
            "checkBallDist_good": 40.0,
            "checkLastLineDist": 5.5,
            "angleDiff": 75.0,
            "angleDiff_good": 115.0,
        },
        "pass_support": {
            "adjustSupportDist": 7.8,
            "supportDistRate": 0.82,
            "timeUpdateDelta": 35,
            "distRun": 2.6,
            "distDash": 8.5,
            "scoreAngleRate": 1.85,
            "maxWaitTime": 36.0,
        },
        "space_run": {
            "checkBallDist_chance": 13.0,
            "angleDiff_chance": 28.0,
            "angleDiff_chance_good": 50.0,
            "chanceScore": 50,
            "chanceScore_good": 40,
        },
        "defence_json": {
            "predictionFrame": 42,
            "beginCutBaseDist": 17.5,
            "beginCutCurrentDist": 14.5,
            "courseCutDist": 11.0,
        },
        "defence_cover": {
            "coverDist": 5.6,
            "coverDfDist": 5.8,
            "coverAdjustDist": 3.4,
            "futureFrame": 19,
        },
        "defence_mark": {
            "predictionFrame": 46,
            "needMarkOverLastLineDist": 1.5,
            "keepDistForGap": 4.2,
        },
        "bp_shoot": {
            "shootDecidePoint": 0.60,
            "shootRageDist": 34.0,
            "distFreeSpaceDirectControl": 8.0,
        },
        "bp_clear": {
            "clearEnemyDistNear": 4.6,
            "clearEnemyDistNearGK": 4.2,
            "clearEnemyDistNearGKDirect": 5.8,
            "clearEnemyDistDribble": 3.2,
        },
        "bp_pass": {
            "passFrontDistNear": 4.0,
            "passFrontDistFar": 25.0,
            "directEnemyDist": 6.5,
            "checkEnemySideChangeLength": 14.0,
        },
        "cursor": {
            "keepEnemyAdjustSide": 6.0,
            "keepFriendAdjustSide": 14.0,
            "keepEnemyAuto": 3.8,
        },
        "comb_home": [10, 8, 12, 13, 12, 4, 6, 5, 11, 1, 11],
        "comb_away": [8, 10, 12, 13, 12, 0, 6, 5, 11, 4, 11],
        # Exact unique-match overrides inside constant_team.bin
        "const_team_set": {
            "basePosition.o": {0x278: 1.8},      # minDistMF_FW (unique match 1.5)
            "defence.o":      {0x014: 42.0, 0x024: 14.5},  # predictionFrame, beginCutCurrentDist
            "defenceCover.o": {0x020: 19.0, 0x050: 3.4},   # futureFrame, coverAdjustDist
            "spaceRun.o":     {0x008: 50.0, 0x024: 28.0, 0x040: 40.0},  # chanceScore, angleDiff_chance, chanceScore_good
        },
        # --- v3.0 Structural Behavior-Tree, Playbook & Skill-AI Layers ---
        "gk_keep_time_char": "8",       # offenceGk.o / offenceGk.xml CheckKeepTime: 5s -> 8s
        "tight_mark_char": "6",         # IsCheckedTight.o CompareDistPlayer: 5m -> 6m
        "team_action_mode": "aggressive",
        "feint_profile": {
            "checkEnemyGoalAngle": 68.0,
            "countBpSafetyCount": 3,
        },
        "feint_overrides": {
            "checkEnemyDistFarScissorsOut": 2.6,
            "checkEnemyDistFarRoulette": 2.6,
            "checkEnemyDistFarDoubletouch": 3.0,
            "checkEnemyDistFarStepKick": 3.0,
            "checkEnemyDistFarOnetime": 2.8,
        },
        "bp_dribble": {
            "Nomal":     {"distDecideAngle": 10.5, "enemyCircleMax": 4.2, "gearDownMoveAngleSub": 38.0},
            "Offensive": {"distThikStart": 48.0, "enemySearchAngle": 78.0, "enemyCircleMin": 2.0, "enemyCircleMax": 2.6, "gearDownMoveAngleSub": 38.0},
            "Safety":    {"distNearEnemyMySide": 7.5, "distNearEnemyEnemySide": 3.8},
        },
        "avoid": {
            "distRun": 2.4,
            "distDash": 4.2,
            "majorAngle": 60.0,
            "offenceSwitchTime": 3.5,
            "kickOffTime": 2.2,
        },
        "bp_shoot_nested": {
            "LoopInfo": {"distShooterToGoalMin": 12.0, "distShooterToGoalMax": 29.0, "distGkCheckSector": 13.0, "angleGkCheckSector": 40.0},
            "CourseEvaluateInfo": {"effectRateByDist": 0.48, "effectRateByAngle": 0.32},
        },
        "defence_matchup": {
            "matchUpMustContinueDist": 2.6,
            "matchUpZLimit": 8.2,
            "matchUpBackFollowAngle": 72.0,
            "adjustDribbleWaitTimer": 0.65,
            "maxSandDist": 8.2,
        },
    },
    "balanced": {
        "description": "Moderate realism upgrade over vanilla PES 2017 — responsive yet grounded, ideal for PvP or casual Master League.",
        "ball_json": {
            "boundRate": 0.33,
            "frictionBoundRate": 0.29,
            "frictionRollRateMax": 0.71,
            "frictionRollRateMin": 0.60,
            "stopSpeed": 0.30,
            "airRegistNormal": 0.53,
            "magnusRate": 0.033,
            "topSpinRiseDecRate": 1.14,
            "topSpinDownDecRate": 1.24,
            "nonSpinRate": 1.25,
            "grounderFrictionRate": 0.988,
        },
        "centering": {
            "centeringCurveBase": 4.8,
            "centeringCurveAdjustMax": 3.7,
            "centeringMaxSpeedHigh": 88.0,
            "centeringMaxSpeedLow": 84.0,
        },
        "stamina": {
            "defenceTired": 1.98,
            "dribbleTired": 0.48,
            "speedTired": 1.18,
            "contactTired": 0.18,
            "jostleTired": 1.12,
            "metabolism": 10.7,
            "dashTired": 1.32,
        },
        "injury": {
            "levelDamageMicro": 178,
            "levelDamageMinor": 248,
            "levelDamageMiddle": 300,
            "levelDamageSerious": 440,
        },
        "defence_json": {
            "predictionFrame": 38,
            "beginCutBaseDist": 16.2,
            "beginCutCurrentDist": 13.2,
            "courseCutDist": 12.0,
        },
        "throughpass_json": {
            "angleAddValue": 2.2,
            "angleWidthMin": 7.8,
        },
        "cpu_level": {
            "is_cheat": 0,
            "dfPassCourseCut": [0, 0, 1, 1, 1, 1],
            "dfSlidingTackle": [0, 0, 1, 1, 1, 1],
            "bpDribbleMatchUp": [0, 0, 0, 1, 1, 1],
            "dfDribbleReactionAddWait": [6, 4, 3, 1, 0, 0],
            "dfKickReactionAddWait": [6, 4, 3, 1, 0, 0],
            "bpPassTimingAddWait": [8, 5, 4, 2, 1, 0],
            "bpShootTimingAddWait": [6, 4, 3, 1, 0, 0],
        },
        "const_match_ball": {
            0x090: 0.092,
            0x098: 0.978,
            0x078: 95.5,
            0x07c: 55.5,
            0x140: 0.66, 0x144: 0.68, 0x148: 0.62, 0x14c: 0.47, 0x150: 0.67,
            0x160: 0.62, 0x164: 0.61, 0x168: 0.66, 0x16c: 0.075, 0x170: 0.65,
            0x180: 0.175, 0x184: 0.185, 0x188: 0.255, 0x18c: 0.14, 0x190: 0.215,
            0x1a0: 0.954, 0x1a4: 0.955, 0x1a8: 0.942, 0x1ac: 0.954, 0x1b0: 0.989,
            0x1c0: 0.987, 0x1c4: 0.988, 0x1c8: 0.982, 0x1cc: 0.946, 0x1d0: 0.988,
            0x220: 0.068, 0x224: 0.058, 0x228: 0.048, 0x22c: 0.068, 0x230: 0.068,
        },
        "const_player_set": {
            "centering.o": {0x028: 4.8, 0x02c: 3.7, 0x030: 88.0, 0x034: 84.0},
            "sliding.o":   {0x000: 4.18, 0x004: 0.76, 0x008: 9.3, 0x00c: 1.24, 0x010: 0.88},
            "contact.o":   {0x008: 0.47, 0x00c: 0.47, 0x010: 0.53, 0x020: 0.63, 0x024: 0.53, 0x028: 0.83, 0x02c: 0.83, 0x030: 33.5, 0x034: 25.5},
            "tackle.o":    {0x008: 0.42, 0x00c: 0.52, 0x010: 0.42, 0x014: 0.52, 0x018: 0.72, 0x028: 1.56, 0x030: 1.82},
            "dribble.o":   {0x004: 46.5, 0x044: 0.78},
            "trap.o":      {0x018: 0.43, 0x030: 0.35},
        },
        "const_player_scale": {
            "shoot.o":       ([0x050, 0x054, 0x058, 0x05c, 0x060, 0x064, 0x070, 0x074, 0x078, 0x07c], 0.98),
            "throughpass.o": ([0x030, 0x034, 0x038, 0x03c], 0.97),
            "gk.o":          ([0x018, 0x01c, 0x020, 0x024, 0x028], 0.97),
        },
        "const_team_scale": {
            "defence.o": ([0x010, 0x014, 0x018, 0x01c], 0.96),
        },
        "anti_park_bus": True,
        "counter_timer_char": "7",
        "base_position": {
            "lengthOf": 48.0,
            "lengthDf": 29.5,
            "offencWideLength": 62.5,
            "dfLineWidth_3": 17.2,
            "dfLineWidth_4": 22.0,
            "dfLineWidth_5": 26.8,
            "dfLineCloseRate": 0.76,
            "pressRate": 6.2,
            "defenceCompact": 44,
            "minDistMF_FW": 1.65,
            "minDistMF_DF": 2.25,
            "moveStartDist": 0.7,
            "forceDashDist": 8.4,
            "maxWaitTime": 24.0,
            "gksHalfLineRateX_SB": 8.2,
            "gksPenaltyLineRateX_DF": 8.2,
            "adjustXFromAttackAwareness3": 3.0,
            "adjustXFromAttackAwareness4": 5.8,
            "slideDistMax": 4.6,
            "slideDistMin": 2.2,
        },
        "line_break": {
            "checkZ": 24.0,
            "checkZ_good": 30.0,
            "checkBallDist": 32.5,
            "checkBallDist_good": 37.5,
            "checkLastLineDist": 6.2,
            "angleDiff": 68.0,
            "angleDiff_good": 108.0,
        },
        "pass_support": {
            "adjustSupportDist": 8.4,
            "supportDistRate": 0.85,
            "timeUpdateDelta": 44,
            "distRun": 2.9,
            "distDash": 9.2,
            "scoreAngleRate": 1.68,
            "maxWaitTime": 46.0,
        },
        "space_run": {
            "checkBallDist_chance": 12.0,
            "angleDiff_chance": 24.5,
            "angleDiff_chance_good": 45.0,
            "chanceScore": 55,
            "chanceScore_good": 45,
        },
        "defence_cover": {
            "coverDist": 6.0,
            "coverDfDist": 6.2,
            "coverAdjustDist": 3.7,
            "futureFrame": 17,
        },
        "defence_mark": {
            "predictionFrame": 43,
            "needMarkOverLastLineDist": 1.75,
            "keepDistForGap": 4.6,
        },
        "bp_shoot": {
            "shootDecidePoint": 0.65,
            "shootRageDist": 37.0,
            "distFreeSpaceDirectControl": 9.0,
        },
        "bp_clear": {
            "clearEnemyDistNear": 5.2,
            "clearEnemyDistNearGK": 5.0,
            "clearEnemyDistNearGKDirect": 6.8,
            "clearEnemyDistDribble": 3.6,
        },
        "bp_pass": {
            "passFrontDistNear": 4.5,
            "passFrontDistFar": 22.5,
            "directEnemyDist": 7.2,
            "checkEnemySideChangeLength": 12.0,
        },
        "cursor": {
            "keepEnemyAdjustSide": 7.0,
            "keepFriendAdjustSide": 16.0,
            "keepEnemyAuto": 4.4,
        },
        "comb_home": [10, 8, 12, 13, 12, 4, 6, 5, 11, 1, 11],
        "comb_away": [8, 10, 12, 13, 12, 0, 6, 5, 11, 4, 11],
        "const_team_set": {
            "basePosition.o": {0x278: 1.65},
            "defence.o":      {0x014: 38.0, 0x024: 13.2},
            "defenceCover.o": {0x020: 17.0, 0x050: 3.7},
            "spaceRun.o":     {0x008: 55.0, 0x024: 24.5, 0x040: 45.0},
        },
        "gk_keep_time_char": "7",
        "tight_mark_char": "5",
        "team_action_mode": "moderate",
        "feint_profile": {
            "checkEnemyGoalAngle": 58.0,
            "countBpSafetyCount": 3,
        },
        "feint_overrides": {
            "checkEnemyDistFarScissorsOut": 2.2,
            "checkEnemyDistFarRoulette": 2.2,
            "checkEnemyDistFarDoubletouch": 2.6,
            "checkEnemyDistFarStepKick": 2.6,
            "checkEnemyDistFarOnetime": 2.4,
        },
        "bp_dribble": {
            "Nomal":     {"distDecideAngle": 11.8, "enemyCircleMax": 4.6, "gearDownMoveAngleSub": 41.0},
            "Offensive": {"distThikStart": 44.0, "enemySearchAngle": 70.0, "enemyCircleMin": 2.2, "enemyCircleMax": 2.8, "gearDownMoveAngleSub": 41.0},
            "Safety":    {"distNearEnemyMySide": 8.8, "distNearEnemyEnemySide": 4.4},
        },
        "avoid": {
            "distRun": 2.7,
            "distDash": 4.6,
            "majorAngle": 65.0,
            "offenceSwitchTime": 4.2,
            "kickOffTime": 2.6,
        },
        "bp_shoot_nested": {
            "LoopInfo": {"distShooterToGoalMin": 13.5, "distShooterToGoalMax": 27.0, "distGkCheckSector": 11.5, "angleGkCheckSector": 35.0},
            "CourseEvaluateInfo": {"effectRateByDist": 0.44, "effectRateByAngle": 0.26},
        },
        "defence_matchup": {
            "matchUpMustContinueDist": 2.3,
            "matchUpZLimit": 7.6,
            "matchUpBackFollowAngle": 66.0,
            "adjustDribbleWaitTimer": 0.82,
            "maxSandDist": 7.6,
        },
    },
    "sim_slow": {
        "description": "Deep slow-paced tactical simulation — heavy ball, punished sprint spam, tight physical battles, rewarding patient build-up.",
        "ball_json": {
            "boundRate": 0.28,
            "frictionBoundRate": 0.34,
            "frictionRollRateMax": 0.78,
            "frictionRollRateMin": 0.65,
            "stopSpeed": 0.35,
            "dragSpeedMin": 76.0,
            "dragSpeedMax": 88.0,
            "airRegistNormal": 0.62,
            "magnusRate": 0.039,
            "topSpinRiseDecRate": 1.22,
            "topSpinDownDecRate": 1.32,
            "nonSpinRate": 1.38,
            "nonSpinMin": 38.0,
            "nonSpinMax": 91.0,
            "grounderFrictionRate": 0.981,
        },
        "centering": {
            "centeringCurveBase": 5.4,
            "centeringCurveAdjustMax": 3.1,
            "centeringMaxSpeedHigh": 81.0,
            "centeringMaxSpeedLow": 77.0,
        },
        "stamina": {
            "defenceTired": 2.35,
            "dribbleTired": 0.65,
            "speedTired": 1.38,
            "contactTired": 0.32,
            "jostleTired": 1.40,
            "metabolism": 11.8,
            "dashTired": 1.60,
        },
        "injury": {
            "levelDamageMicro": 150,
            "levelDamageMinor": 220,
            "levelDamageMiddle": 275,
            "levelDamageSerious": 415,
        },
        "defence_json": {
            "predictionFrame": 44,
            "beginCutBaseDist": 18.0,
            "beginCutCurrentDist": 15.0,
            "courseCutDist": 10.5,
        },
        "throughpass_json": {
            "angleAddValue": 2.7,
            "angleWidthMin": 8.6,
        },
        "cpu_level": {
            "is_cheat": 0,
            "dfPassCourseCut": [0, 1, 1, 1, 1, 1],
            "dfSlidingTackle": [0, 1, 1, 1, 1, 1],
            "bpDribbleMatchUp": [0, 1, 1, 1, 1, 1],
            "dfDribbleReactionAddWait": [10, 8, 6, 4, 2, 1],
            "dfKickReactionAddWait": [10, 8, 6, 4, 2, 1],
            "bpPassTimingAddWait": [12, 9, 7, 5, 3, 2],
            "bpShootTimingAddWait": [10, 8, 6, 4, 2, 1],
        },
        "const_match_ball": {
            0x090: 0.104,
            0x098: 0.973,
            0x078: 91.0,
            0x07c: 51.0,
            0x140: 0.58, 0x144: 0.63, 0x148: 0.54, 0x14c: 0.42, 0x150: 0.62,
            0x160: 0.67, 0x164: 0.62, 0x168: 0.72, 0x16c: 0.085, 0x170: 0.69,
            0x180: 0.21, 0x184: 0.18, 0x188: 0.30, 0x18c: 0.16, 0x190: 0.23,
            0x1a0: 0.940, 0x1a4: 0.950, 0x1a8: 0.928, 0x1ac: 0.940, 0x1b0: 0.980,
            0x1c0: 0.982, 0x1c4: 0.986, 0x1c8: 0.975, 0x1cc: 0.938, 0x1d0: 0.984,
            0x220: 0.078, 0x224: 0.068, 0x228: 0.056, 0x22c: 0.078, 0x230: 0.078,
        },
        "const_player_set": {
            "centering.o": {0x028: 5.4, 0x02c: 3.1, 0x030: 81.0, 0x034: 77.0},
            "sliding.o":   {0x000: 4.55, 0x004: 0.82, 0x008: 10.0, 0x00c: 1.32, 0x010: 0.82},
            "contact.o":   {0x008: 0.54, 0x00c: 0.54, 0x010: 0.60, 0x020: 0.70, 0x024: 0.60, 0x028: 0.90, 0x02c: 0.90, 0x030: 29.0, 0x034: 22.0},
            "tackle.o":    {0x008: 0.47, 0x00c: 0.57, 0x010: 0.47, 0x014: 0.57, 0x018: 0.78, 0x028: 1.70, 0x030: 1.96},
            "dribble.o":   {0x004: 50.0, 0x044: 0.72},
            "trap.o":      {0x018: 0.50, 0x030: 0.42},
        },
        "const_player_scale": {
            "shoot.o":       ([0x050, 0x054, 0x058, 0x05c, 0x060, 0x064, 0x070, 0x074, 0x078, 0x07c], 0.93),
            "throughpass.o": ([0x030, 0x034, 0x038, 0x03c], 0.92),
            "gk.o":          ([0x018, 0x01c, 0x020, 0x024, 0x028], 0.92),
        },
        "const_team_scale": {
            "defence.o": ([0x010, 0x014, 0x018, 0x01c], 0.88),
        },
        "anti_park_bus": False,         # sim_slow keeps late defensive block option
        "counter_timer_char": "8",
        "base_position": {
            "lengthOf": 42.0,
            "lengthDf": 26.0,
            "offencWideLength": 59.0,
            "dfLineWidth_3": 15.8,
            "dfLineWidth_4": 20.0,
            "dfLineWidth_5": 24.5,
            "dfLineCloseRate": 0.86,
            "pressRate": 7.2,
            "defenceCompact": 39,
            "minDistMF_FW": 1.9,
            "minDistMF_DF": 1.85,
            "moveStartDist": 0.55,
            "forceDashDist": 7.2,
            "maxWaitTime": 15.0,
            "gksHalfLineRateX_SB": 10.0,
            "gksPenaltyLineRateX_DF": 7.0,
            "adjustXFromAttackAwareness3": 3.8,
            "adjustXFromAttackAwareness4": 6.8,
            "slideDistMax": 3.9,
            "slideDistMin": 1.8,
        },
        "line_break": {
            "checkZ": 25.0,
            "checkZ_good": 31.0,
            "checkBallDist": 33.0,
            "checkBallDist_good": 38.0,
            "checkLastLineDist": 5.2,
            "angleDiff": 72.0,
            "angleDiff_good": 112.0,
        },
        "pass_support": {
            "adjustSupportDist": 7.2,
            "supportDistRate": 0.80,
            "timeUpdateDelta": 32,
            "distRun": 2.4,
            "distDash": 8.0,
            "scoreAngleRate": 1.95,
            "maxWaitTime": 30.0,
        },
        "space_run": {
            "checkBallDist_chance": 12.5,
            "angleDiff_chance": 26.0,
            "angleDiff_chance_good": 48.0,
            "chanceScore": 52,
            "chanceScore_good": 42,
        },
        "defence_cover": {
            "coverDist": 5.2,
            "coverDfDist": 5.4,
            "coverAdjustDist": 3.1,
            "futureFrame": 21,
        },
        "defence_mark": {
            "predictionFrame": 48,
            "needMarkOverLastLineDist": 1.3,
            "keepDistForGap": 3.9,
        },
        "bp_shoot": {
            "shootDecidePoint": 0.58,
            "shootRageDist": 31.0,
            "distFreeSpaceDirectControl": 7.5,
        },
        "bp_clear": {
            "clearEnemyDistNear": 4.2,
            "clearEnemyDistNearGK": 3.9,
            "clearEnemyDistNearGKDirect": 5.4,
            "clearEnemyDistDribble": 3.0,
        },
        "bp_pass": {
            "passFrontDistNear": 3.8,
            "passFrontDistFar": 26.0,
            "directEnemyDist": 6.0,
            "checkEnemySideChangeLength": 15.0,
        },
        "cursor": {
            "keepEnemyAdjustSide": 5.5,
            "keepFriendAdjustSide": 13.0,
            "keepEnemyAuto": 3.5,
        },
        "comb_home": [10, 8, 12, 13, 12, 4, 6, 5, 11, 1, 11],
        "comb_away": [8, 10, 12, 13, 12, 0, 6, 5, 11, 4, 11],
        "const_team_set": {
            "basePosition.o": {0x278: 1.9},
            "defence.o":      {0x014: 44.0, 0x024: 15.0},
            "defenceCover.o": {0x020: 21.0, 0x050: 3.1},
            "spaceRun.o":     {0x008: 52.0, 0x024: 26.0, 0x040: 42.0},
        },
        "gk_keep_time_char": "9",
        "tight_mark_char": "6",
        "team_action_mode": "moderate",
        "feint_profile": {
            "checkEnemyGoalAngle": 62.0,
            "countBpSafetyCount": 3,
        },
        "feint_overrides": {
            "checkEnemyDistFarScissorsOut": 2.4,
            "checkEnemyDistFarRoulette": 2.4,
            "checkEnemyDistFarDoubletouch": 2.8,
            "checkEnemyDistFarStepKick": 2.8,
            "checkEnemyDistFarOnetime": 2.6,
        },
        "bp_dribble": {
            "Nomal":     {"distDecideAngle": 11.0, "enemyCircleMax": 4.4, "gearDownMoveAngleSub": 36.0},
            "Offensive": {"distThikStart": 46.0, "enemySearchAngle": 74.0, "enemyCircleMin": 2.1, "enemyCircleMax": 2.7, "gearDownMoveAngleSub": 36.0},
            "Safety":    {"distNearEnemyMySide": 7.0, "distNearEnemyEnemySide": 3.5},
        },
        "avoid": {
            "distRun": 2.3,
            "distDash": 4.0,
            "majorAngle": 58.0,
            "offenceSwitchTime": 3.2,
            "kickOffTime": 2.0,
        },
        "bp_shoot_nested": {
            "LoopInfo": {"distShooterToGoalMin": 12.5, "distShooterToGoalMax": 28.0, "distGkCheckSector": 12.5, "angleGkCheckSector": 38.0},
            "CourseEvaluateInfo": {"effectRateByDist": 0.46, "effectRateByAngle": 0.30},
        },
        "defence_matchup": {
            "matchUpMustContinueDist": 2.8,
            "matchUpZLimit": 8.6,
            "matchUpBackFollowAngle": 76.0,
            "adjustDribbleWaitTimer": 0.60,
            "maxSandDist": 8.6,
        },
    },
}


# ---------------------------------------------------------------------------
# Broken JSON repairs for community source CPK
# ---------------------------------------------------------------------------

REPAIRED_PRESS_JSON = (
    "/// @class auto\r\n"
    "// Configuration options (repaired valid JSON)\r\n"
    "{\r\n"
    '\t"frontDist" : 0.2,\r\n'
    '\t"frontDistWidth" : 0.8,\r\n'
    '\t"delayType" : 0\r\n'
    "}\r\n"
)

REPAIRED_OFFENCE_FOUL_JSON = (
    "/// @class auto\r\n"
    "// Configuration options (syntax repaired; NOTE: PES2017.exe drives fouls via\r\n"
    "// contact.o / tackle.o / sliding.o / cpuLevel.json, not this legacy file.)\r\n"
    "{\r\n"
    '\t"foulBound" : 10.0,\r\n'
    '\t"foulRate" : 1.0,\r\n'
    '\t"foulGetRate" : 1.0,\r\n'
    '\t"foulAggression" : 10.0,\r\n'
    '\t"foulFrequency" : 30.0\r\n'
    "}\r\n"
)

# Balanced FL27 / Sofascore-style rating formulas (fixes inverted community signs)
REPAIRED_RATING_JSON = (
    "/// @class auto\r\n"
    "// Configuration options (repaired balanced match rating formulas)\r\n"
    "{\r\n"
    '\t"goalRate": "( 10.0 + ( ShootDist() / 30.0 ) * 2.0 + ( IsInframeShoot() * 1.0 ) )",\r\n'
    '\t"ownGoalRate": "-8.0",\r\n'
    '\t"goalAssistRate": "6.0 + ( PassDist() / 30.0 ) * 1.5",\r\n'
    '\t"dribbleRate": "1.5",\r\n'
    '\t"shootRate": "( 0.5 + ( IsInframeShoot() * 1.5 ) )",\r\n'
    '\t"shootAssistRate": "1.2 + ( PassDist() / 35.0 ) * 0.6",\r\n'
    '\t"shootSaveRate": "3.5",\r\n'
    '\t"passRate": "0.35",\r\n'
    '\t"cutRate": "1.4",\r\n'
    '\t"offsideRate": "-0.8",\r\n'
    '\t"offsideGetRate": "0.4",\r\n'
    '\t"foulRate": "-1.0",\r\n'
    '\t"foulGetRate": "0.6"\r\n'
    "}\r\n"
)


def build_combination_json(home_kinds: list[int], away_kinds: list[int]) -> str:
    assert len(home_kinds) == 11 and len(away_kinds) == 11
    for k in home_kinds + away_kinds:
        assert 0 <= k <= 13, f"Invalid COMB_KIND {k} (14 is COMB_KIND_MAX)"
    def fmt_side(label: str, kinds: list[int]) -> str:
        lines = []
        for i, k in enumerate(kinds):
            comma = "," if i < 10 else " "
            lines.append(f'\t\t\t\t{{ "kind": {k:2d} }}{comma} // Area{i:02d}')
        return f"\t\t// {label}\r\n\t\t{{\r\n\t\t\t\"area\" :\r\n\t\t\t[\r\n" + "\r\n".join(lines) + "\r\n\t\t\t]\r\n\t\t}"
    return (
        "/// @class auto\r\n"
        "// Modern FL27 attacking zone combinations (eliminates invalid kind=14 & byline shoot spam)\r\n"
        "{\r\n"
        '\t"combs" :\r\n'
        "\t[\r\n"
        + fmt_side("HOME", home_kinds) + ",\r\n"
        + fmt_side("AWAY", away_kinds) + "\r\n"
        "\t]\r\n"
        "}\r\n"
    )


def patch_selector_match(raw: bytes, anti_park_bus: bool) -> bytes:
    """Patch compiled selector_match.bin::CoachAttackLevelChange.o Shape8 DEFENSIVE -> BALANCE."""
    prefix, dec = unpack_wesys(raw)
    buf = bytearray(dec)
    secs = parse_const_sections(dec)
    if anti_park_bus and "CoachAttackLevelChange.o" in secs:
        doff, dlen = secs["CoachAttackLevelChange.o"]
        if dlen >= 0x4A2:
            s_def = struct.unpack_from("<I", buf, doff + 0x0CC)[0]
            if s_def == 0x486 and buf[doff + 0x486 : doff + 0x490] == b"DEFENSIVE\x00":
                assert buf[doff + 0x49A : doff + 0x4A2] == b"BALANCE\x00"
                struct.pack_into("<I", buf, doff + 0x0CC, 0x49A)
    return pack_wesys(prefix, bytes(buf))


def patch_selector_player(raw: bytes, gk_keep_time_char: str) -> bytes:
    """Patch compiled selector_player.bin::offenceGk.o CheckKeepTime ('5' -> '7'..'9')."""
    assert len(gk_keep_time_char) == 1 and gk_keep_time_char.isdigit()
    prefix, dec = unpack_wesys(raw)
    buf = bytearray(dec)
    secs = parse_const_sections(dec)
    if "offenceGk.o" in secs:
        doff, dlen = secs["offenceGk.o"]
        blob = bytes(buf[doff : doff + dlen])
        pos = blob.find(b"CheckKeepTime\x00")
        if pos == -1:
            raise ValueError("offenceGk.o: CheckKeepTime not found")
        p5 = blob.find(b"\x005\x00", pos)
        if p5 == -1 or p5 - pos > 24:
            raise ValueError("offenceGk.o: CheckKeepTime numeric arg not found")
        buf[doff + p5 + 1] = ord(gk_keep_time_char)
    return pack_wesys(prefix, bytes(buf))


def patch_selector_sub(raw: bytes, counter_timer_char: str, tight_mark_char: str = "5") -> bytes:
    """Patch compiled selector_sub.bin::IsCounter.o, IsChanceCounter.o, and IsCheckedTight.o."""
    assert len(counter_timer_char) == 1 and counter_timer_char.isdigit()
    assert len(tight_mark_char) == 1 and tight_mark_char.isdigit()
    prefix, dec = unpack_wesys(raw)
    buf = bytearray(dec)
    secs = parse_const_sections(dec)
    new_b = ord(counter_timer_char)
    for sec_name in ("IsCounter.o", "IsChanceCounter.o"):
        if sec_name not in secs:
            continue
        doff, dlen = secs[sec_name]
        blob = bytes(buf[doff : doff + dlen])
        pos = blob.find(b"CheckAttackTimer\x00")
        if pos == -1:
            raise ValueError(f"{sec_name}: CheckAttackTimer not found")
        p5 = blob.find(b"\x005\x00", pos)
        if p5 == -1 or p5 - pos > 32:
            raise ValueError(f"{sec_name}: CheckAttackTimer numeric arg not found")
        buf[doff + p5 + 1] = new_b
    if "IsCheckedTight.o" in secs:
        doff, dlen = secs["IsCheckedTight.o"]
        blob = bytes(buf[doff : doff + dlen])
        pos = blob.find(b"CompareDistPlayer\x00")
        if pos != -1:
            p5 = blob.find(b"\x005\x00", pos)
            if p5 != -1 and p5 - pos <= 32:
                buf[doff + p5 + 1] = ord(tight_mark_char)
    return pack_wesys(prefix, bytes(buf))


def patch_team_action(raw: bytes, mode: str) -> tuple[bytes, int]:
    """
    Patch live coordinate-expression scripts inside common/match/team_action/team_id_*.bin.
    Strict same-byte-length replacements only (zero pointer or table offset shifts).
    """
    prefix, dec = unpack_wesys(raw)
    buf = bytearray(dec)
    edits = 0

    if mode == "none":
        return raw, 0

    # Deeper penetrative runs behind the line & tighter support pockets
    repls: list[tuple[re.Pattern[bytes], dict[bytes, bytes]]] = [
        (re.compile(rb"SupportDist\(([0-9]+(?:\.[0-9]+)?)\)"), {b"12.0": b"10.0", b"8": b"7"}),
        (re.compile(rb"(?:EnemyLastLine|EnemyOffsideLine)\(\)\s*\+\s*DefenceSide\(\)\s*\*\s*([0-9]+\.[0-9]+)"),
         {b"1.0": b"2.5", b"3.0": b"4.5", b"5.0": b"6.5", b"8.0": b"9.5"} if mode == "aggressive"
         else {b"1.0": b"2.0", b"3.0": b"3.8", b"5.0": b"5.8", b"8.0": b"8.8"}),
        (re.compile(rb"(?:EnemyLastLine|EnemyOffsideLine)\(\)\s*-\s*DefenceSide\(\)\s*\*\s*([0-9]+\.[0-9]+)"),
         {b"5.0": b"3.5", b"3.0": b"2.2", b"12.0": b"10.0"}),
    ]
    for pat, mapping in repls:
        for m in pat.finditer(dec):
            old = m.group(1)
            new = mapping.get(old)
            if new and len(new) == len(old):
                buf[m.start(1) : m.end(1)] = new
                edits += 1

    return pack_wesys(prefix, bytes(buf)), edits


def patch_ballplayer_feint(txt: str, profile: dict[str, int | float]) -> tuple[str, int]:
    """Open 1v1 AI skill-move trigger cones across Scissors/DoubleTouch/Elastico/Roulette/StepKick/OneTime."""
    edits = 0
    for suffix, val in profile.items():
        pat = re.compile(rf'(?m)^([ \t,]*"{re.escape(suffix)}[A-Za-z0-9_]*"\s*:\s*)(-?\d+(?:\.\d+)?)')
        def _rep(m: re.Match[str]) -> str:
            nonlocal edits
            val_str = f"{val:.2f}".rstrip("0").rstrip(".") if isinstance(val, float) else str(val)
            if isinstance(val, float) and "." not in val_str:
                val_str += ".0"
            edits += 1
            return m.group(1) + val_str
        txt = pat.sub(_rep, txt)
    parse_konami_json(txt)
    return txt, edits


def patch_nested_json_section(txt: str, section: str, kv: dict[str, int | float]) -> tuple[str, int]:
    """Patch scalar numeric keys inside a named top-level JSON object block (e.g. 'Offensive', 'LoopInfo')."""
    m = re.search(rf'(?m)^[ \t,]*"{re.escape(section)}"\s*:\s*\{{', txt)
    if not m:
        raise KeyError(f"JSON section {section!r} not found")
    # Walk braces to bound the exact section (skipping comments)
    depth = 0
    start = m.end() - 1
    end = start
    i = start
    nlen = len(txt)
    while i < nlen:
        if txt[i:i+2] == "//":
            nl = txt.find("\n", i)
            i = nlen if nl == -1 else nl + 1
            continue
        if txt[i:i+2] == "/*":
            ce = txt.find("*/", i + 2)
            i = nlen if ce == -1 else ce + 2
            continue
        if txt[i] == "{":
            depth += 1
        elif txt[i] == "}":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
        i += 1
    sub = txt[start:end]
    edits = 0
    for k, v in kv.items():
        pat = re.compile(rf'(?m)^([ \t,]*"{re.escape(k)}"\s*:\s*)(-?\d+(?:\.\d+)?)')
        val_str = f"{v:.4f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)
        if isinstance(v, float) and "." not in val_str:
            val_str += ".0"
        sub, n = pat.subn(rf"\g<1>{val_str}", sub, count=1)
        if n == 0:
            raise KeyError(f"Section {section!r} missing key {k!r}")
        edits += 1
    return txt[:start] + sub + txt[end:], edits


# ---------------------------------------------------------------------------
# Patch pipeline
# ---------------------------------------------------------------------------

def apply_preset(entries: list[CpkEntry], preset_name: str) -> tuple[list[CpkEntry], list[str]]:
    if preset_name not in PRESETS:
        raise ValueError(f"Unknown preset {preset_name!r}; choose from {sorted(PRESETS)}")
    p = PRESETS[preset_name]
    out: list[CpkEntry] = []
    changelog: list[str] = []

    def replace_text(e: CpkEntry, txt: str) -> CpkEntry:
        b = txt.encode("utf-8")
        return CpkEntry(e.dir_name, e.file_name, b, len(b), e.file_id, e.user_string)

    def patch_json_dict(e: CpkEntry, kv: dict[str, int | float], label: str) -> CpkEntry:
        txt = entry_uncompressed_bytes(e).decode("utf-8", errors="replace")
        for k, v in kv.items():
            txt, ok = patch_json_key_number(txt, k, v)
            if not ok:
                raise KeyError(f"{e.path} missing key {k!r}")
        parse_konami_json(txt)
        changelog.append(f"PATCH {e.path} ({len(kv)} {label})")
        return replace_text(e, txt)

    json_table = {
        "common/match/ball/ball.json": (p["ball_json"], "verified ball physics keys"),
        "common/match/ai/player/offence/centering.json": (p["centering"], "crossing keys synced with centering.o"),
        "common/match/ai/player/offence/avoid.json": (p["avoid"], "off-ball collision avoidance & transition keys"),
        "common/match/ai/player/stamina.json": (p["stamina"], "fatigue keys"),
        "common/match/ai/judge/injury.json": (p["injury"], "damage threshold keys"),
        "common/match/ai/team/defence/defence.json": ({**p["defence_json"], **p["defence_matchup"]}, "zone defence & 1v1 matchup keys"),
        "common/match/ai/team/defence/defenceCover.json": (p["defence_cover"], "defensive cover keys"),
        "common/match/ai/team/defence/defenceMark.json": (p["defence_mark"], "marking & line keys"),
        "common/match/ai/team/basePosition.json": (p["base_position"], "11-man compact shape & build-up keys"),
        "common/match/ai/team/offence/lineBreak.json": (p["line_break"], "line-break run keys"),
        "common/match/ai/team/offence/passSupport.json": (p["pass_support"], "midfield triangle keys"),
        "common/match/ai/team/offence/spaceRun.json": (p["space_run"], "half-space & second-line run keys"),
        "common/match/ai/player/offence/throughpass.json": (p["throughpass_json"], "through-ball angle keys"),
        "common/match/ai/player/offence/ballplayerClear.json": (p["bp_clear"], "defender/GK composure keys"),
        "common/match/ai/player/offence/ballplayerPass.json": (p["bp_pass"], "forward/switch passing keys"),
        "common/match/ai/cursor/cursor.json": (p["cursor"], "player switching keys"),
    }

    for e in entries:
        if e.file_name in JUNK_FILENAMES and not e.dir_name:
            changelog.append(f"DROP junk entry: /{e.file_name}")
            continue

        path = e.path

        if path in json_table:
            kv, label = json_table[path]
            out.append(patch_json_dict(e, kv, label))

        elif path == "common/match/ai/cpuLevel.json":
            txt = entry_uncompressed_bytes(e).decode("utf-8", errors="replace")
            for k, v in p["cpu_level"].items():
                if isinstance(v, list):
                    txt, ok = patch_json_key_array(txt, k, v)
                else:
                    txt, ok = patch_json_key_number(txt, k, v)
                if not ok:
                    raise KeyError(f"cpuLevel.json missing key {k!r}")
            parse_konami_json(txt)
            changelog.append(f"PATCH {path} (re-enabled dfPassCourseCut/bpDribbleMatchUp/dfSlidingTackle + human tempo, is_cheat=0)")
            out.append(replace_text(e, txt))

        elif path == "common/match/ai/player/defence/press.json":
            parse_konami_json(REPAIRED_PRESS_JSON)
            changelog.append(f"REPAIR {path} (fixed missing commas, delayType -9 -> 0)")
            out.append(replace_text(e, REPAIRED_PRESS_JSON))

        elif path == "common/match/ai/player/offence/foul.json":
            parse_konami_json(REPAIRED_OFFENCE_FOUL_JSON)
            changelog.append(f"REPAIR {path} (fixed broken quote, missing commas, string types)")
            out.append(replace_text(e, REPAIRED_OFFENCE_FOUL_JSON))

        elif path == "common/match/constant/constant_match.bin":
            prefix, dec = unpack_wesys(e.raw_bytes)
            buf = bytearray(dec)
            secs = parse_const_sections(dec)
            for off, val in p["const_match_ball"].items():
                set_const_float(buf, secs, "ball.o", off, val)
            packed = pack_wesys(prefix, bytes(buf))
            changelog.append(f"PATCH {path}::ball.o ({len(p['const_match_ball'])} float32 slots, WESYS repacked)")
            out.append(CpkEntry(e.dir_name, e.file_name, packed, len(packed), e.file_id, e.user_string))

        elif path == "common/match/constant/constant_player.bin":
            prefix, dec = unpack_wesys(e.raw_bytes)
            buf = bytearray(dec)
            secs = parse_const_sections(dec)
            n_edits = 0
            for sec_name, overrides in p["const_player_set"].items():
                for off, val in overrides.items():
                    set_const_float(buf, secs, sec_name, off, val)
                    n_edits += 1
            for sec_name, (offsets, factor) in p["const_player_scale"].items():
                for off in offsets:
                    scale_const_float(buf, secs, sec_name, off, factor)
                    n_edits += 1
            packed = pack_wesys(prefix, bytes(buf))
            changelog.append(f"PATCH {path} ({n_edits} float32 slots across centering/sliding/contact/tackle/dribble/trap/shoot/throughpass/gk)")
            out.append(CpkEntry(e.dir_name, e.file_name, packed, len(packed), e.file_id, e.user_string))

        elif path == "common/match/ai/rating.json":
            parse_konami_json(REPAIRED_RATING_JSON)
            changelog.append(f"REPAIR {path} (balanced FL27/Sofascore rating formulas)")
            out.append(replace_text(e, REPAIRED_RATING_JSON))

        elif path == "common/match/ai/team/offence/combination.json":
            comb_txt = build_combination_json(p["comb_home"], p["comb_away"])
            parse_konami_json(comb_txt)
            changelog.append(f"OVERHAUL {path} (11-zone modern cutbacks/wedges/overlaps/switches, removed invalid kind=14)")
            out.append(replace_text(e, comb_txt))

        elif path == "common/match/ai/team/CoachAttackLevelChange.xml":
            txt = entry_uncompressed_bytes(e).decode("utf-8", errors="replace")
            if p["anti_park_bus"]:
                txt = txt.replace('ConfigId="DEFENSIVE"', 'ConfigId="BALANCE"')
                changelog.append(f"PATCH {path} (Shape8 DEFENSIVE -> BALANCE anti-park-the-bus)")
            out.append(replace_text(e, txt))

        elif path == "common/match/ai/player/offence/ballplayerShoot.json":
            txt = entry_uncompressed_bytes(e).decode("utf-8", errors="replace")
            for k, v in p["bp_shoot"].items():
                txt, ok = patch_json_key_number(txt, k, v)
                if not ok:
                    raise KeyError(f"{path} missing key {k!r}")
            n_nested = 0
            for sec, kv in p["bp_shoot_nested"].items():
                txt, n = patch_nested_json_section(txt, sec, kv)
                n_nested += n
            parse_konami_json(txt)
            changelog.append(f"PATCH {path} ({len(p['bp_shoot'])} top + {n_nested} LoopInfo/CourseEvaluateInfo keys)")
            out.append(replace_text(e, txt))

        elif path == "common/match/ai/player/offence/ballplayerDribble.json":
            txt = entry_uncompressed_bytes(e).decode("utf-8", errors="replace")
            n_edits = 0
            for sec, kv in p["bp_dribble"].items():
                txt, n = patch_nested_json_section(txt, sec, kv)
                n_edits += n
            parse_konami_json(txt)
            changelog.append(f"OVERHAUL {path} ({n_edits} keys across Nomal/Offensive/Safety dribble brains)")
            out.append(replace_text(e, txt))

        elif path == "common/match/ai/player/offence/ballplayerFeint.json":
            txt = entry_uncompressed_bytes(e).decode("utf-8", errors="replace")
            txt, n_edits = patch_ballplayer_feint(txt, p["feint_profile"])
            for k, v in p["feint_overrides"].items():
                txt, ok = patch_json_key_number(txt, k, v)
                if not ok:
                    raise KeyError(f"{path} missing key {k!r}")
                n_edits += 1
            parse_konami_json(txt)
            changelog.append(f"OVERHAUL {path} ({n_edits} 1v1 skill-move trigger keys across 6 feint engines)")
            out.append(replace_text(e, txt))

        elif path == "common/match/ai/player/offence/offenceGk.xml":
            txt = entry_uncompressed_bytes(e).decode("utf-8", errors="replace")
            new_gk = p["gk_keep_time_char"]
            txt = txt.replace('Value="5"', f'Value="{new_gk}"', 1)
            changelog.append(f"PATCH {path} (GK CheckKeepTime 5s -> {new_gk}s)")
            out.append(replace_text(e, txt))

        elif path == "common/match/selector/selector_player.bin":
            raw = entry_uncompressed_bytes(e)
            packed = patch_selector_player(raw, p["gk_keep_time_char"])
            changelog.append(f"PATCH {path}::offenceGk.o (CheckKeepTime 5s -> {p['gk_keep_time_char']}s)")
            out.append(CpkEntry(e.dir_name, e.file_name, packed, len(packed), e.file_id, e.user_string))

        elif path == "common/match/selector/selector_match.bin":
            raw = entry_uncompressed_bytes(e)
            packed = patch_selector_match(raw, p["anti_park_bus"])
            changelog.append(f"PATCH {path}::CoachAttackLevelChange.o (anti_park_bus={p['anti_park_bus']})")
            out.append(CpkEntry(e.dir_name, e.file_name, packed, len(packed), e.file_id, e.user_string))

        elif path == "common/match/selector/selector_sub.bin":
            raw = entry_uncompressed_bytes(e)
            packed = patch_selector_sub(raw, p["counter_timer_char"], p["tight_mark_char"])
            changelog.append(f"PATCH {path}::IsCounter/IsChanceCounter/IsCheckedTight (timer 5->{p['counter_timer_char']}s, tight 5->{p['tight_mark_char']}m)")
            out.append(CpkEntry(e.dir_name, e.file_name, packed, len(packed), e.file_id, e.user_string))

        elif path.startswith("common/match/team_action/team_id_") and path.endswith(".bin"):
            raw = entry_uncompressed_bytes(e)
            packed, n_edits = patch_team_action(raw, p["team_action_mode"])
            if n_edits:
                changelog.append(f"OVERHAUL {path} ({n_edits} live tactical expression scripts)")
            out.append(CpkEntry(e.dir_name, e.file_name, packed, len(packed), e.file_id, e.user_string))

        elif path == "common/match/constant/constant_team.bin":
            prefix, dec = unpack_wesys(e.raw_bytes)
            buf = bytearray(dec)
            secs = parse_const_sections(dec)
            n_edits = 0
            for sec_name, (offsets, factor) in p["const_team_scale"].items():
                for off in offsets:
                    scale_const_float(buf, secs, sec_name, off, factor)
                    n_edits += 1
            for sec_name, overrides in p["const_team_set"].items():
                for off, val in overrides.items():
                    set_const_float(buf, secs, sec_name, off, val)
                    n_edits += 1
            packed = pack_wesys(prefix, bytes(buf))
            changelog.append(f"PATCH {path} ({n_edits} float32 slots across defence/basePosition/defenceCover/spaceRun)")
            out.append(CpkEntry(e.dir_name, e.file_name, packed, len(packed), e.file_id, e.user_string))

        else:
            out.append(e)

    return out, changelog


# ---------------------------------------------------------------------------
# Export / Verify / Inspect / Diff
# ---------------------------------------------------------------------------

def export_livecpk(entries: list[CpkEntry], out_dir: str) -> int:
    count = 0
    for e in entries:
        dest = os.path.join(out_dir, e.path)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        payload = entry_uncompressed_bytes(e)
        with open(dest, "wb") as fp:
            fp.write(payload)
        count += 1
    return count


def verify_cpk(path: str) -> dict[str, Any]:
    hdr, entries = read_cpk(path)
    errors: list[str] = []

    if hdr.get("Sorted") == 1:
        keys = [(e.dir_name.encode("ascii", "replace"), e.file_name.encode("ascii", "replace")) for e in entries]
        if keys != sorted(keys):
            errors.append("TOC is not strictly sorted despite Sorted=1")

    json_ok = 0
    json_fail = 0
    wesys_ok = 0
    crilayla_ok = 0
    junk_found: list[str] = []

    for e in entries:
        if e.file_name in JUNK_FILENAMES and not e.dir_name:
            junk_found.append(e.path)
        try:
            raw = entry_uncompressed_bytes(e)
            if e.raw_bytes[:8] == b"CRILAYLA":
                crilayla_ok += 1
        except Exception as exc:
            errors.append(f"CRILAYLA error in {e.path}: {exc}")
            continue

        if is_wesys(raw):
            try:
                _, dec = unpack_wesys(raw)
                if e.file_name in ("constant_match.bin", "constant_player.bin", "constant_team.bin"):
                    secs = parse_const_sections(dec)
                    if not secs:
                        errors.append(f"Empty constant sections in {e.path}")
                wesys_ok += 1
            except Exception as exc:
                errors.append(f"WESYS error in {e.path}: {exc}")

        if e.file_name.endswith(".json"):
            try:
                parse_konami_json(raw.decode("utf-8", errors="replace"))
                json_ok += 1
            except Exception as exc:
                json_fail += 1
                errors.append(f"Invalid JSON in {e.path}: {exc}")

    return {
        "path": path,
        "size_bytes": os.path.getsize(path),
        "files": len(entries),
        "sorted": hdr.get("Sorted"),
        "align": hdr.get("Align"),
        "json_ok": json_ok,
        "json_fail": json_fail,
        "wesys_ok": wesys_ok,
        "crilayla_ok": crilayla_ok,
        "junk": junk_found,
        "errors": errors,
    }


def diff_cpks(base_path: str, new_path: str) -> list[str]:
    _, base_entries = read_cpk(base_path)
    _, new_entries = read_cpk(new_path)
    bmap = {e.path: e for e in base_entries}
    nmap = {e.path: e for e in new_entries}

    lines: list[str] = []
    for p in sorted(set(bmap) - set(nmap)):
        lines.append(f"REMOVED  {p}")
    for p in sorted(set(nmap) - set(bmap)):
        lines.append(f"ADDED    {p}")

    for p in sorted(set(bmap) & set(nmap)):
        be, ne = bmap[p], nmap[p]
        if be.raw_bytes == ne.raw_bytes:
            continue
        bd = entry_uncompressed_bytes(be)
        nd = entry_uncompressed_bytes(ne)
        if bd == nd:
            continue
        lines.append(f"MODIFIED {p} ({len(bd)}B -> {len(nd)}B)")
        if is_wesys(bd) and is_wesys(nd) and p.endswith(("constant_match.bin", "constant_player.bin", "constant_team.bin")):
            _, bdec = unpack_wesys(bd)
            _, ndec = unpack_wesys(nd)
            secs = parse_const_sections(bdec)
            for sname, (doff, dlen) in sorted(secs.items()):
                diffs = []
                for o in range(0, dlen, 4):
                    if bdec[doff + o : doff + o + 4] != ndec[doff + o : doff + o + 4]:
                        ov = struct.unpack_from("<f", bdec, doff + o)[0]
                        nv = struct.unpack_from("<f", ndec, doff + o)[0]
                        diffs.append(f"+{o:#x}: {ov:.4g}->{nv:.4g}")
                if diffs:
                    lines.append(f"  [{sname}] " + ", ".join(diffs))
        elif p.endswith(".json"):
            try:
                bj = parse_konami_json(bd.decode("utf-8", errors="replace"))
                nj = parse_konami_json(nd.decode("utf-8", errors="replace"))
                if isinstance(bj, dict) and isinstance(nj, dict):
                    for k in sorted(set(bj) | set(nj)):
                        if bj.get(k) != nj.get(k):
                            lines.append(f"  {k}: {bj.get(k)!r} -> {nj.get(k)!r}")
            except Exception:
                lines.append("  (repaired broken JSON syntax)")
    return lines


def inspect_cpk(path: str) -> None:
    rep = verify_cpk(path)
    print(f"CPK: {rep['path']} ({rep['size_bytes']:,} bytes, {rep['files']} files, Align={rep['align']}, Sorted={rep['sorted']})")
    print(f"  JSON valid={rep['json_ok']} broken={rep['json_fail']} | WESYS={rep['wesys_ok']} | CRILAYLA={rep['crilayla_ok']} | Junk={rep['junk']}")
    _, entries = read_cpk(path)
    for cname in ("common/match/constant/constant_match.bin", "common/match/constant/constant_player.bin", "common/match/constant/constant_team.bin"):
        e = next((x for x in entries if x.path == cname), None)
        if not e:
            continue
        _, dec = unpack_wesys(entry_uncompressed_bytes(e))
        secs = parse_const_sections(dec)
        print(f"  {cname}: {len(dec):,}B decompressed, {len(secs)} sections: {', '.join(sorted(secs))}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="PES 2017 RealGameplay CPK Builder & Offline Patcher")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pb = sub.add_parser("build", help="Build a patched, verified RealGameplay.cpk from a base CPK")
    pb.add_argument("--base", required=True, help="Source gameplay CPK path")
    pb.add_argument("--out", required=True, help="Output CPK path (e.g. RealGameplay.cpk)")
    pb.add_argument("--preset", default="fl27", choices=sorted(PRESETS), help="Gameplay tuning preset")
    pb.add_argument("--livecpk", default=None, help="Optional Sider livecpk output directory")

    pv = sub.add_parser("verify", help="Verify CPK structure, TOC order, WESYS, and JSON syntax")
    pv.add_argument("cpk")

    pi = sub.add_parser("inspect", help="Inspect CPK summary and constant_*.bin sections")
    pi.add_argument("cpk")

    pd = sub.add_parser("diff", help="Diff all modified binary floats & JSON keys between two CPKs")
    pd.add_argument("base_cpk")
    pd.add_argument("new_cpk")

    pe = sub.add_parser("extract", help="Extract CPK uncompressed into a Sider livecpk directory")
    pe.add_argument("cpk")
    pe.add_argument("outdir")

    args = ap.parse_args(argv)

    if args.cmd == "build":
        _, base_entries = read_cpk(args.base)
        patched, changelog = apply_preset(base_entries, args.preset)
        write_cpk(patched, args.out, tvers=f"RealGameplay ({args.preset}) v1.0")
        rep = verify_cpk(args.out)
        print(f"Built {args.out} [{args.preset}]: {rep['size_bytes']:,} bytes, {rep['files']} files")
        for line in changelog:
            print("  " + line)
        if args.livecpk:
            n = export_livecpk(patched, args.livecpk)
            print(f"Exported {n} uncompressed files to Sider livecpk dir: {args.livecpk}")
        if rep["errors"] or rep["junk"]:
            print("VERIFICATION FAILED:", rep["errors"], rep["junk"], file=sys.stderr)
            return 1
        print(f"Verified OK: JSON={rep['json_ok']}/{rep['json_ok']} valid, WESYS={rep['wesys_ok']}, Sorted={rep['sorted']}, Junk=0")
        return 0

    if args.cmd == "verify":
        rep = verify_cpk(args.cpk)
        print(json.dumps(rep, indent=2))
        return 0 if not rep["errors"] else 1

    if args.cmd == "inspect":
        inspect_cpk(args.cpk)
        return 0

    if args.cmd == "diff":
        for line in diff_cpks(args.base_cpk, args.new_cpk):
            print(line)
        return 0

    if args.cmd == "extract":
        _, entries = read_cpk(args.cpk)
        n = export_livecpk(entries, args.outdir)
        print(f"Extracted {n} files to {args.outdir}")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
