#!/usr/bin/env python3
"""Pre-push gate: run fast standalone CI checks locally before pushing.

Usage from the repo root with the backend venv python:

    backend/.venv/Scripts/python.exe scripts/pre_push_gate.py          # fast gates
    backend/.venv/Scripts/python.exe scripts/pre_push_gate.py --full   # + mypy src/aerobim
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
PY = sys.executable

_STEPS_BASE: list[tuple[str, list[str], Path]] = [
    ("ruff check", [PY, "-m", "ruff", "check", "src", "tests", "scripts"], BACKEND),
    (
        "ruff format --check",
        [PY, "-m", "ruff", "format", "--check", "src", "tests", "scripts"],
        BACKEND,
    ),
    ("repo hygiene", [PY, str(REPO / "scripts" / "check_repo_hygiene.py")], REPO),
    ("node versions", [PY, str(REPO / "scripts" / "check_node_versions.py")], REPO),
    (
        "runtime baseline README check",
        [
            PY,
            "-m",
            "aerobim.tools.export_runtime_baseline",
            "--check-readme",
            "--skip-artifact-drift",
        ],
        BACKEND,
    ),
    ("markdown links", [PY, "-m", "aerobim.tools.check_markdown_links", "--root", ".."], BACKEND),
    ("ruff S-band inventory", [PY, "scripts/verify_ruff_s_band_inventory.py"], BACKEND),
    ("no private tracked paths", [PY, "scripts/verify_no_private_tracked_paths.py"], BACKEND),
]

_STEPS_FULL: list[tuple[str, list[str], Path]] = [
    ("mypy strict", [PY, "-m", "mypy", "src/aerobim", "--strict", "--ignore-missing-imports"], BACKEND),
]


def _run(name: str, cmd: list[str], cwd: Path) -> bool:
    start = time.monotonic()
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        env=env,
    )
    elapsed = time.monotonic() - start
    output = ((proc.stdout or "") + (proc.stderr or "")).rstrip()
    if proc.returncode == 0:
        print(f"ok {name} ({elapsed:.1f}s)", flush=True)
        return True
    print(f"FAIL {name} ({elapsed:.1f}s)", flush=True)
    if output:
        print(output, flush=True)
    return False


def main(argv: list[str]) -> int:
    full = "--full" in argv
    steps = _STEPS_BASE + (_STEPS_FULL if full else [])
    failures = sum(1 for name, cmd, cwd in steps if not _run(name, cmd, cwd))
    if failures:
        print(f"\npre-push gate: {failures} failing step(s); push blocked", flush=True)
        return 1
    print("\npre-push gate: all fast CI checks green", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
