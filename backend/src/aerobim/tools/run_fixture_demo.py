"""One-command fixture demo: run the git fixture pack and show one finding.

Fail-closed. Does not close RT. The fixture must stay passed=false.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aerobim.domain.fixture_demo import require_fixture_demo_gate
from aerobim.tools.benchmark_project_package import repo_root


def _load_gate(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"gate JSON must be an object: {path}")
    return payload


def assemble_fixture_demo(gate: dict[str, Any], *, generated_at: str) -> dict[str, Any]:
    return {**require_fixture_demo_gate(gate), "generated_at": generated_at}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-demo",
        action="store_true",
        help="Reuse an existing acceptance-gate.json (tests / reruns)",
    )
    parser.add_argument("--gate-json", type=Path, default=None)
    parser.add_argument("--generated-at", default=None)
    parser.add_argument(
        "--skip-preflight",
        action="store_true",
        help="Skip clone/laptop checks (tests / reruns).",
    )
    args = parser.parse_args(argv)
    if not args.skip_preflight:
        from aerobim.tools.check_local_launch import emit_preflight

        if emit_preflight(stream=sys.stderr) == 2:
            return 2
    root = repo_root()
    stamp = args.generated_at or datetime.now(tz=UTC).isoformat()

    if args.skip_demo:
        gate_path = args.gate_json or (
            root / "artifacts" / "ifc-acceptance-gate-demo" / "acceptance-gate.json"
        )
        if not gate_path.is_file():
            print(f"missing gate JSON: {gate_path}", file=sys.stderr)
            return 2
        gate = _load_gate(gate_path)
    else:
        from aerobim.tools.run_demo_ifc_acceptance_gate import run_demo_ifc_acceptance_gate

        gate = run_demo_ifc_acceptance_gate()

    payload = assemble_fixture_demo(gate, generated_at=stamp)
    artifacts = root / "artifacts" / "fixture-demo" / "latest.json"
    artifacts.parent.mkdir(parents=True, exist_ok=True)
    artifacts.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "checkpoint": payload["checkpoint"],
                "passed": payload["passed"],
                "rule_id": payload["demo_finding"]["rule_id"],
                "ifc_guid": payload["demo_finding"]["ifc_guid"],
                "finding_count": payload["finding_count"],
                "closes_rt001": False,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
