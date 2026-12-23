#!/usr/bin/env python3
"""List or resolve Go function names from a stripped Go PIE binary (e.g. ``agy``).

``agy`` ships without a symbol table, but keeps Go's pclntab.  This helper parses it so you can
locate gate functions (``snapshotmendelfp.ensureLoaded``, ``slashcommands.boostEnabled``,
``config.buildDefaultAgent`` ...) and get their addresses for ``objdump -d``.

Requires: pyelftools (``pip install pyelftools``).

Usage:
    pclntab_funcs.py agy --find boostEnabled
    pclntab_funcs.py agy --addr 0xcff5160
    pclntab_funcs.py agy --find 'slashcommands.' --limit 50
"""

from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile

PCLN_MAGIC = b"\xf1\xff\xff\xff\x00\x00\x01\x08"  # Go 1.20+ pcHeader magic (little endian)
MODULEDATA_TEXT_OFFSET = 176  # go1.24..1.27 moduledata.text offset; adjust only if sanity check fails


def _segments(elf: ELFFile) -> list[tuple[int, int, int]]:
    segs = []
    for seg in elf.iter_segments():
        if seg["p_type"] == "PT_LOAD":
            segs.append((seg["p_vaddr"], seg["p_vaddr"] + seg["p_filesz"], seg["p_offset"]))
    return segs


def _v2o(segs, va: int) -> int | None:
    for a, b, off in segs:
        if a <= va < b:
            return off + (va - a)
    return None


def _o2v(segs, off: int) -> int | None:
    for a, b, o in segs:
        if o <= off < o + (b - a):
            return a + (off - o)
    return None


def _read_u64(data: bytes, segs, va: int, relocs: dict[int, int] | None = None) -> int:
    if relocs and va in relocs:
        return relocs[va]
    off = _v2o(segs, va)
    if off is None:
        raise ValueError(f"address not mapped: {va:#x}")
    return struct.unpack_from("<Q", data, off)[0]


def _read_u32(data: bytes, off: int) -> int:
    return struct.unpack_from("<I", data, off)[0]


def _decode_name(data: bytes, off: int) -> str:
    # Go 1.2x funcnametab entries are NUL-terminated strings (see debug/gosym.LineTable.funcName).
    end = data.find(b"\x00", off)
    if end < 0:
        end = len(data)
    return data[off:end].decode("utf-8", "replace")


def _reloc_map(elf: ELFFile, data: bytes) -> dict[int, int]:
    """r_offset -> r_addend for R_X86_64_RELATIVE entries."""
    out: dict[int, int] = {}
    for sec in elf.iter_sections():
        if sec["sh_type"] != "SHT_RELA":
            continue
        for rel in sec.iter_relocations():
            if rel["r_info_type"] == 8:  # R_X86_64_RELATIVE
                out[rel["r_offset"]] = rel["r_addend"]
    return out


def parse(binary: Path):
    data = binary.read_bytes()
    elf = ELFFile(binary.open("rb"))
    segs = _segments(elf)
    relocs = _reloc_map(elf, data)

    candidates = []
    pos = 0
    while True:
        pos = data.find(PCLN_MAGIC, pos)
        if pos < 0:
            break
        va = _o2v(segs, pos)
        if va is not None:
            nfunc = _read_u64(data, segs, va + 8, relocs)
            if 1 < nfunc < 5_000_000:
                candidates.append((pos, va, nfunc))
        pos += 1
    if not candidates:
        raise SystemExit("pclntab magic not found")

    for pos, va, nfunc in candidates:
        text = None
        text_start_field = _read_u64(data, segs, va + 24, relocs)
        if text_start_field:
            text = text_start_field
        else:
            for r_off, r_add in relocs.items():
                if r_add == va:
                    try:
                        cand = _read_u64(data, segs, r_off + MODULEDATA_TEXT_OFFSET, relocs)
                    except ValueError:
                        continue
                    if cand and any(a <= cand < b for a, b, _ in segs):
                        text = cand
                        break
        if not text:
            continue
        funcname_off = _read_u64(data, segs, va + 32, relocs)
        pcln_off = _read_u64(data, segs, va + 64, relocs)
        funcname_tab = _v2o(segs, va + funcname_off)
        funcdata = _v2o(segs, va + pcln_off)
        if funcname_tab is None or funcdata is None:
            continue
        funcs = []
        for i in range(nfunc):
            entryoff, funcoff = struct.unpack_from("<II", data, funcdata + i * 8)
            name_off = _read_u32(data, funcdata + funcoff + 4)
            name = _decode_name(data, funcname_tab + name_off)
            funcs.append((text + entryoff, name))
        funcs.sort()
        return funcs
    raise SystemExit("could not determine moduledata.text for pclntab")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("binary", type=Path, nargs="?", default=Path("./agy"))
    ap.add_argument("--find", default=None, help="substring of the function name")
    ap.add_argument("--addr", default=None, help="resolve a virtual address to a function name")
    ap.add_argument("--limit", type=int, default=50)
    args = ap.parse_args(argv)

    funcs = parse(args.binary)

    if args.addr:
        addr = int(args.addr, 16) if isinstance(args.addr, str) else args.addr
        prev = None
        for entry, name in funcs:
            if entry > addr:
                break
            prev = (entry, name)
        if prev is None:
            print("not found", file=sys.stderr)
            return 1
        print(f"{prev[0]:#x} {addr - prev[0]:+#x} {prev[1]}")
        return 0

    needle = args.find or ""
    hits = 0
    for entry, name in funcs:
        if needle in name:
            print(f"{entry:#x} {name}")
            hits += 1
            if hits >= args.limit:
                break
    if hits == 0:
        print("no match", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
