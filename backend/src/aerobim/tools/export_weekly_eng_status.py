"""Collect a weekly status of the program as JSON.

It repeats what other files already prove: the test baseline, the size of the
code base, how many findings an expert would have to label, and the memory limit
for models. Numbers about customers are not public, so the tool only says whether
the owner keeps such a log.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aerobim.domain.checkpoint import CHECKPOINT


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


def _load_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _adjudication_preview() -> dict[str, Any] | None:
    try:
        from aerobim.tools.plan_adjudication_corpus import plan_adjudication_corpus
    except ImportError:
        return None
    return plan_adjudication_corpus()


def _commercial_block(root: Path) -> dict[str, Any]:
    """Commercial funnel first. Never invent numbers; empty = explicit zero/missing."""

    path = root / ".local" / "commercial-ops" / "outreach-log.md"
    block: dict[str, Any] = {
        "status": "OWNER_ONLY",
        "path": ".local/commercial-ops/outreach-log.md",
        "contacted": None,
        "replied": None,
        "demo_agreed": None,
        "note": (
            "Do not publish contacted/replied/demo zeros or invented counts to GH. "
            "If outreach-log absent, mark data_missing — never soft-pedal."
        ),
    }
    if not path.is_file():
        block["data_status"] = "MISSING"
        block["print_as"] = "commercial block empty — no outreach-log.md"
        return block
    text = path.read_text(encoding="utf-8", errors="replace")
    block["data_status"] = "PRESENT_OWNER_FILE"
    block["bytes"] = len(text.encode("utf-8"))
    for key, needle in (
        ("contacted_marker", "связались"),
        ("replied_marker", "ответили"),
        ("demo_marker", "договорились о демо"),
    ):
        block[key] = needle in text.casefold()
    block["print_as"] = "commercial block present (counts OWNER-filled only)"
    return block


def _ifc_cache_ram_ceiling() -> dict[str, Any]:
    from aerobim.infrastructure.adapters.ifc_file_open import ifc_cache_ram_ceiling_payload

    return ifc_cache_ram_ceiling_payload()


def build_weekly_status(*, repo: Path | None = None) -> dict[str, Any]:
    root = repo or _repo_root()
    baseline = _load_json(root / "docs" / "evidence" / "runtime-baseline-latest.json") or {}
    return {
        "schema_version": "2.0.0",
        "artifact_type": "aerobim_weekly_eng_status",
        "generated_at": datetime.now(tz=UTC).isoformat(),
        "claim_boundary": (
            "Status of the program only. No invented commercial funnel. "
            "Results on synthetic packages are not accuracy on customer projects."
        ),
        "checkpoint": CHECKPOINT,
        "rt_open": ["RT-001", "RT-002", "RT-003"],
        "commercial_funnel": _commercial_block(root),
        "runtime_baseline": {
            "commit_sha": baseline.get("commit_sha"),
            "schema_version": baseline.get("schema_version"),
            "metrics": baseline.get("metrics"),
            "architecture_inventory": baseline.get("architecture_inventory"),
            "quality_gates": baseline.get("quality_gates"),
        },
        "adjudication_corpus_plan": _adjudication_preview(),
        "ifc_cache_ram_ceiling": _ifc_cache_ram_ceiling(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Write JSON (default: docs/evidence/weekly-eng-status-latest.json)",
    )
    parser.add_argument(
        "--print",
        action="store_true",
        help="Also print JSON to stdout",
    )
    args = parser.parse_args(argv)
    root = _repo_root()
    payload = build_weekly_status(repo=root)
    out = args.out or (root / "docs" / "evidence" / "weekly-eng-status-latest.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    out.write_text(text, encoding="utf-8")
    if args.print:
        print(text)
    else:
        print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
