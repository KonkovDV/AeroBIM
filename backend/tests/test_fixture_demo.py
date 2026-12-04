"""The fixture demo gate picks a GUID finding and stays fail-closed."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from aerobim.domain.checkpoint import CHECKPOINT
from aerobim.domain.fixture_demo import (
    FixtureDemoError,
    require_fixture_demo_gate,
    select_demo_finding,
)
from aerobim.tools.run_fixture_demo import assemble_fixture_demo
from aerobim.tools.run_fixture_demo import main as demo_main

_REPO = Path(__file__).resolve().parents[2]


def _gate(*, passed: bool = False, findings: list[dict] | None = None) -> dict:
    return {
        "passed": passed,
        "checkpoint_verdict": CHECKPOINT,
        "finding_count": 2,
        "capabilities": {"mep_system_clash": "NOT_VERIFIED"},
        "findings": findings
        or [
            {"rule_id": "REQ-AREA-1", "ifc_guid": None, "expected": "10", "observed": "9"},
            {
                "finding_id": "ids-wall",
                "rule_id": "IDS-Wall Fire Rating Multi",
                "ifc_guid": "1XYVUKGoDDbREfVxRKsHkl",
                "expected": "REI60",
                "observed": "REI30",
            },
        ],
    }


class FixtureDemoTests(unittest.TestCase):
    def test_selects_guid_finding_not_area_null(self) -> None:
        picked = select_demo_finding(_gate()["findings"])
        self.assertEqual(picked["rule_id"], "IDS-Wall Fire Rating Multi")
        self.assertEqual(picked["ifc_guid"], "1XYVUKGoDDbREfVxRKsHkl")
        self.assertEqual(picked["expected"], "REI60")
        self.assertEqual(picked["observed"], "REI30")

    def test_parses_expected_observed_from_ids_remark(self) -> None:
        picked = select_demo_finding(
            [
                {
                    "rule_id": "IDS-Wall Fire Rating Multi",
                    "ifc_guid": "1XYVUKGoDDbREfVxRKsHkl",
                    "expected": None,
                    "observed": None,
                    "remark": (
                        "Property — FireRating data shall be REI60 "
                        '(The property value "REI30" does not match the requirements).'
                    ),
                }
            ]
        )
        self.assertEqual(picked["expected"], "REI60")
        self.assertEqual(picked["observed"], "REI30")

    def test_passed_true_is_rejected(self) -> None:
        with self.assertRaises(FixtureDemoError):
            require_fixture_demo_gate(_gate(passed=True))

    def test_mep_ok_is_rejected(self) -> None:
        gate = _gate()
        gate["capabilities"] = {"mep_system_clash": "OK"}
        with self.assertRaises(FixtureDemoError):
            require_fixture_demo_gate(gate)

    def test_assemble_stays_fixture_only(self) -> None:
        payload = assemble_fixture_demo(_gate(), generated_at="2026-08-27T00:00:00+00:00")
        self.assertEqual(payload["checkpoint"], CHECKPOINT)
        self.assertFalse(payload["passed"])
        self.assertFalse(payload["closes_rt001"])
        self.assertEqual(payload["claim_level"], "fixture_and_proxy_only")
        self.assertEqual(payload["command"], "python -m aerobim.tools.run_fixture_demo")

    def test_cli_skip_demo_writes_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gate_path = Path(tmp) / "gate.json"
            gate_path.write_text(json.dumps(_gate()), encoding="utf-8")
            code = demo_main(
                [
                    "--skip-demo",
                    "--skip-preflight",
                    "--gate-json",
                    str(gate_path),
                    "--generated-at",
                    "2026-08-27T00:00:00+00:00",
                ]
            )
        self.assertEqual(code, 0)
        latest = _REPO / "artifacts" / "fixture-demo" / "latest.json"
        self.assertTrue(latest.is_file())
        payload = json.loads(latest.read_text(encoding="utf-8"))
        self.assertFalse(payload["passed"])
        self.assertEqual(payload["demo_finding"]["ifc_guid"], "1XYVUKGoDDbREfVxRKsHkl")


if __name__ == "__main__":
    unittest.main()
