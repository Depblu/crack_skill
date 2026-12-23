#!/usr/bin/env python3
"""End-to-end check that the patched agy exposes /teamwork and /boost under third-party-model auth.

It temporarily sets ``modelProvider: "gemini"`` in the CLI settings, runs ``agy acp`` with a dummy
``GEMINI_API_KEY``, reads the ``available_commands_update`` notification and restores the settings
file afterwards (even on failure).

Usage:
    verify_agy.py [--binary ./agy] [--settings ~/.gemini/antigravity-cli/settings.json]
"""

from __future__ import annotations

import argparse
import json
import os
import select
import subprocess
import sys
import time
from pathlib import Path

EXPECTED = ("teamwork", "boost")


def _read_json_line(proc: subprocess.Popen, timeout: float) -> dict | None:
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        r, _, _ = select.select([proc.stdout], [], [], remaining)
        if not r:
            return None
        line = proc.stdout.readline()
        if not line:
            return None
        line = line.strip()
        if not line:
            continue
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            return None


def run_acp(binary: Path, cwd: Path, env: dict[str, str], timeout: float = 30.0) -> list[str] | None:
    proc = subprocess.Popen(
        [str(binary), "acp"],
        cwd=str(cwd),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    try:
        def send(obj: dict) -> None:
            assert proc.stdin is not None
            proc.stdin.write(json.dumps(obj) + "\n")
            proc.stdin.flush()

        send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1, "clientCapabilities": {}}})
        if _read_json_line(proc, timeout) is None:
            return None
        send({"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": str(cwd), "mcpServers": []}})
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            msg = _read_json_line(proc, max(0.1, deadline - time.monotonic()))
            if msg is None:
                return None
            if msg.get("method") == "session/update":
                update = msg.get("params", {}).get("update", {})
                if update.get("sessionUpdate") == "available_commands_update":
                    return [c.get("name", "") for c in update.get("availableCommands", [])]
        return None
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("binary", nargs="?", default=None, type=Path, help="path to the agy executable (default: ./agy)")
    ap.add_argument("--binary", dest="binary_flag", default=None, type=Path, help="same as positional binary")
    ap.add_argument("--settings", default=Path.home() / ".gemini/antigravity-cli/settings.json", type=Path)
    args = ap.parse_args(argv)

    binary = (args.binary_flag or args.binary or Path("./agy")).resolve()
    if not binary.exists():
        print(f"binary not found: {binary}", file=sys.stderr)
        return 2

    settings = args.settings.expanduser()
    original: bytes | None = settings.read_bytes() if settings.exists() else None
    try:
        try:
            data = json.loads(original.decode("utf-8")) if original else {}
        except json.JSONDecodeError as exc:
            print(f"cannot parse {settings}: {exc}", file=sys.stderr)
            return 2
        data["modelProvider"] = "gemini"
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text(json.dumps(data, indent=2), encoding="utf-8")

        env = dict(os.environ)
        env["GEMINI_API_KEY"] = "verify-dummy-key"  # avoid using real credentials/quota

        cmds = run_acp(binary, binary.parent, env)
        if cmds is None:
            print("failed to obtain available_commands_update from agy acp", file=sys.stderr)
            return 1

        missing = [c for c in EXPECTED if c not in cmds]
        print(f"api-key mode: {len(cmds)} slash commands advertised")
        for c in EXPECTED:
            print(f"  /{c}: {'present' if c in cmds else 'MISSING'}")
        return 0 if not missing else 1
    finally:
        if original is None:
            try:
                settings.unlink()
            except FileNotFoundError:
                pass
        else:
            settings.write_bytes(original)


if __name__ == "__main__":
    sys.exit(main())
