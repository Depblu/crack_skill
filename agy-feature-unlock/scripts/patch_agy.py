#!/usr/bin/env python3
"""Patch Antigravity CLI (``agy``) so paid-tier feature flags are on in third-party-model auth modes.

Why: when agy uses ``modelProvider: "gemini"`` + ``GEMINI_API_KEY`` (or the LLM gateway / ADC / paygo
entitlements), ``codeassistclient.(*CodeAssistClient).ShouldUseExperimentSnapshot`` returns true and the
embedded Mendel snapshot (``snapshotmendelfp``) is used instead of live experiments.  The snapshot's
``base`` cohort does not set ``enable-teamwork-subagent`` or ``enable-owl-slash-command`` (only its
``enterprise`` cohort does), so ``/teamwork`` and ``/boost`` are hidden.

This script edits the embedded snapshot JSON in place (same byte length, compact JSON + space padding)
so ``base`` carries:

    enable-teamwork-subagent: true
    enable-owl-slash-command: true
    disable-teamwork-forced-flash-model: true

The last flag makes teamwork subagents use the current model instead of forcing a Gemini Flash tier.

Usage:
    patch_agy.py [--binary ./agy] [--check] [--restore] [--backup ./agy.bak]

Exit codes: 0 ok / flags present, 1 flags missing (with --check) or patch failed, 2 usage/parse error.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

FLAGS = {
    "enable-teamwork-subagent": True,
    "enable-owl-slash-command": True,
    "disable-teamwork-forced-flash-model": True,
}

SNAPSHOT_START = re.compile(rb'\{\s*"base"\s*:')


class SnapshotError(RuntimeError):
    pass


def _skip_ws(data: bytes, i: int) -> int:
    n = len(data)
    while i < n and data[i] in b" \t\r\n":
        i += 1
    return i


def _scan_object_end(data: bytes, start: int) -> int:
    """Return index one past the closing brace of the JSON object starting at ``start``."""
    i = start
    depth = 0
    in_str = False
    esc = False
    n = len(data)
    while i < n:
        c = data[i]
        if in_str:
            if esc:
                esc = False
            elif c == 0x5C:  # backslash
                esc = True
            elif c == 0x22:  # quote
                in_str = False
        else:
            if c == 0x22:
                in_str = True
            elif c in (0x7B, 0x5B):  # { [
                depth += 1
            elif c in (0x7D, 0x5D):  # } ]
                depth -= 1
                if depth == 0:
                    return i + 1
        i += 1
    raise SnapshotError("unterminated JSON object")


def _is_snapshot(obj) -> bool:
    if not isinstance(obj, dict):
        return False
    base = obj.get("base")
    return (
        isinstance(base, dict)
        and len(base) > 20
        and isinstance(obj.get("enterprise"), dict)
        and isinstance(obj.get("subclients"), dict)
        and isinstance(obj.get("models"), dict)
    )


def find_snapshot(data: bytes) -> tuple[int, int, dict]:
    """Locate the embedded Mendel snapshot object in ``data``.

    Returns (start, end, parsed) where data[start:end] is the JSON object plus its trailing newline when present.
    """
    errors = []
    for m in SNAPSHOT_START.finditer(data):
        start = m.start()
        try:
            obj_end = _scan_object_end(data, start)
            obj = json.loads(data[start:obj_end].decode("utf-8"))
        except Exception as exc:  # noqa: BLE001 - report all candidates
            errors.append((start, exc))
            continue
        if not _is_snapshot(obj):
            continue
        end = obj_end + 1 if data[obj_end : obj_end + 1] == b"\n" else obj_end
        return start, end, obj
    detail = f" ({len(errors)} bad candidates)" if errors else ""
    raise SnapshotError(f"embedded Mendel snapshot not found{detail}")


def default_backup(binary: Path) -> Path:
    return binary.with_name(binary.name + ".bak")


def do_check(binary: Path) -> int:
    data = binary.read_bytes()
    start, end, obj = find_snapshot(data)
    base = obj["base"]
    missing = [k for k, v in FLAGS.items() if base.get(k) is not v]
    print(f"snapshot: {binary}:{start:#x}-{end:#x} ({end - start} bytes)")
    for k, v in FLAGS.items():
        print(f"  base[{k!r}] = {base.get(k)!r} -> {'OK' if base.get(k) is v else 'MISSING'}")
    return 0 if not missing else 1


def do_restore(binary: Path, backup: Path) -> int:
    if not backup.exists():
        print(f"backup not found: {backup}", file=sys.stderr)
        return 2
    tmp = binary.with_name(binary.name + ".restore-tmp")
    shutil.copyfile(backup, tmp)
    tmp.chmod(binary.stat().st_mode & 0o7777)
    tmp.replace(binary)
    print(f"restored {binary} from {backup}")
    return 0


def do_patch(binary: Path, backup: Path) -> int:
    data = binary.read_bytes()
    start, end, obj = find_snapshot(data)
    base = obj["base"]
    if all(base.get(k) is v for k, v in FLAGS.items()):
        print(f"already patched: {binary} (snapshot at {start:#x})")
        return 0

    for k, v in FLAGS.items():
        base[k] = v

    encoded = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    span = end - start
    if len(encoded) > span:
        print(
            f"patched JSON is {len(encoded)} bytes, original snapshot span is {span}; cannot fit in place",
            file=sys.stderr,
        )
        return 1
    encoded += b" " * (span - len(encoded))

    if not backup.exists():
        shutil.copyfile(binary, backup)
        print(f"backup: {backup}")
    else:
        print(f"backup exists: {backup}")

    patched = data[:start] + encoded + data[end:]
    if len(patched) != len(data):
        print("internal error: patch changed binary length", file=sys.stderr)
        return 1
    tmp = binary.with_name(binary.name + ".patch-tmp")
    tmp.write_bytes(patched)
    tmp.chmod(binary.stat().st_mode & 0o7777)
    tmp.replace(binary)
    print(f"patched {binary}: snapshot at {start:#x}-{end:#x}; set {', '.join(FLAGS)} in base")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("binary", nargs="?", default=None, type=Path, help="path to the agy executable (default: ./agy)")
    ap.add_argument("--binary", dest="binary_flag", default=None, type=Path, help="same as positional binary")
    ap.add_argument("--backup", type=Path, default=None, help="backup path (default: <binary>.bak)")
    ap.add_argument("--check", action="store_true", help="only report whether the flags are present")
    ap.add_argument("--restore", action="store_true", help="restore the binary from the backup")
    args = ap.parse_args(argv)

    binary: Path = args.binary_flag or args.binary or Path("./agy")
    if not binary.exists():
        print(f"binary not found: {binary}", file=sys.stderr)
        return 2
    backup = args.backup or default_backup(binary)

    try:
        if args.restore:
            return do_restore(binary, backup)
        if args.check:
            return do_check(binary)
        return do_patch(binary, backup)
    except SnapshotError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
