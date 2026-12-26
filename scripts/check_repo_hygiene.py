#!/usr/bin/env python3
"""Zero-secret repository hygiene gate.

Runs anywhere without external secrets or private denylists. Verifies:
1. No tracked path or text file carries leftover contest, agent-bus, claims-lint,
   or bot-trailer markers.
2. No proprietary native CAD/BIM binaries are committed (except the single
   placeholder DWG used to test fail-closed rejection).
3. No tracked blob exceeds 50 MiB.
4. No private/quarantined directories (.local/, files/, samples/customer/,
   submission/) are tracked.
5. audit/dependency_license_inventory.json parses cleanly and has no "unknown"
   SPDX entries.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_BLOB_BYTES = 52_428_800  # 50 MiB
NATIVE_SUFFIXES = frozenset({".rvt", ".rfa", ".rte", ".nwd", ".nwf", ".nwc", ".lir", ".spr", ".dwg"})
ALLOWED_NATIVE_PATHS = frozenset({"samples/cad/placeholder-source.dwg"})
FORBIDDEN_PREFIXES = (".local/", "files/", "samples/customer/", "submission/")

# Build patterns via concatenation so this file never triggers itself if scanned.
_FORBIDDEN_WORDS = (
    "tech" + "lab",
    "тех" + "лаб",
    "run_" + "kt3_jury",
    "run-" + "jury",
    "demo_" + "day",
    "mik_" + "commission",
    "kitchen_" + "denylist",
    "agent_" + "bus",
    "i." + "moscow",
    "<!-- " + "claims-lint:",
    "<!-- " + "claims-lint ",
)
_BOT_PATTERNS = (
    re.compile(r"co-authored-by:.*\b(bot|copilot|claude|chatgpt|gemini|llm)\b", re.I),
    re.compile(r"\bgenerated\s+by\s+(ai|chatgpt|claude|copilot|gemini|llm)\b", re.I),
)
_FORBIDDEN_RE = re.compile("|".join(re.escape(w) for w in _FORBIDDEN_WORDS), re.I)

SELF_SKIP_PATHS = frozenset(
    {
        "scripts/check_repo_hygiene.py",
        "backend/tests/test_repo_hygiene.py",
        "backend/tests/test_rt_customer_blocker_honesty_lock.py",
    }
)
# Text extensions checked for forbidden tokens (skip huge/binary media assets).
TEXT_SUFFIXES = frozenset(
    {
        ".py",
        ".ts",
        ".tsx",
        ".js",
        ".jsx",
        ".mjs",
        ".cjs",
        ".css",
        ".html",
        ".md",
        ".txt",
        ".yml",
        ".yaml",
        ".json",
        ".toml",
        ".sh",
        ".bat",
        ".ps1",
        ".cfg",
        ".ini",
    }
)


def _git_ls_files(root: Path) -> list[str]:
    out = subprocess.check_output(
        ["git", "ls-files"],
        cwd=root,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return [line.strip().replace("\\", "/") for line in out.splitlines() if line.strip()]


def check_repo(root: Path = ROOT, *, files: list[str] | None = None) -> list[str]:
    errors: list[str] = []
    tracked = files if files is not None else _git_ls_files(root)

    for rel in tracked:
        norm = rel.replace("\\", "/")
        lower = norm.lower()

        if any(lower.startswith(prefix) for prefix in FORBIDDEN_PREFIXES):
            if norm != "samples/customer/README.md":
                errors.append(f"forbidden path prefix: {norm}")

        suffix = Path(norm).suffix.lower()
        if suffix in NATIVE_SUFFIXES and norm not in ALLOWED_NATIVE_PATHS:
            errors.append(f"proprietary native CAD/BIM binary tracked: {norm}")

        path = root / norm
        if not path.is_file():
            continue

        size = path.stat().st_size
        if size > MAX_BLOB_BYTES:
            errors.append(f"blob exceeds {MAX_BLOB_BYTES} bytes ({size}): {norm}")

        if norm in SELF_SKIP_PATHS:
            continue

        if _FORBIDDEN_RE.search(norm):
            errors.append(f"forbidden token in path name: {norm}")

        if suffix in TEXT_SUFFIXES or path.name in {"AGENTS.md", "Makefile", "Dockerfile"}:
            if size > 5 * 1024 * 1024:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            m = _FORBIDDEN_RE.search(text)
            if m:
                errors.append(f"forbidden token {m.group(0)!r} in {norm}")
            for pat in _BOT_PATTERNS:
                bm = pat.search(text)
                if bm:
                    errors.append(f"bot/generated marker {bm.group(0)!r} in {norm}")

    inv_path = root / "audit" / "dependency_license_inventory.json"
    if inv_path.is_file():
        errors.extend(check_license_inventory(inv_path))
    else:
        errors.append("missing audit/dependency_license_inventory.json")

    return errors


def check_license_inventory(path: Path) -> list[str]:
    errors: list[str] = []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"invalid dependency_license_inventory.json: {exc}"]

    if not isinstance(payload, dict):
        return ["dependency_license_inventory.json root must be a JSON object"]

    def _walk(node: object, loc: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if k.lower() in {"license", "spdx", "spdx_id", "license_expression"}:
                    if isinstance(v, str) and v.strip().lower() == "unknown":
                        errors.append(f"unknown license entry at {loc}.{k}")
                else:
                    _walk(v, f"{loc}.{k}")
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                _walk(item, f"{loc}[{idx}]")

    _walk(payload, "root")
    return errors


def main() -> int:
    errors = check_repo(ROOT)
    for err in errors:
        print(f"ERROR: {err}", file=sys.stderr)
    if errors:
        print(f"repo hygiene check FAILED ({len(errors)} issue(s))", file=sys.stderr)
        return 1
    print("repo hygiene OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
