"""Live product checkpoint is GO (regulatory MVP); customer_go stays false."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from aerobim.domain.checkpoint import (
    CHECKPOINT,
    CUSTOMER_GO,
    GO_KIND,
    CheckpointHonestyError,
    checkpoint_fields,
    require_honest_checkpoint,
)

_REPO = Path(__file__).resolve().parents[2]


class CheckpointSotTests(unittest.TestCase):
    def test_go_is_regulatory_mvp_not_customer_signoff(self) -> None:
        self.assertEqual(CHECKPOINT, "GO")
        self.assertEqual(GO_KIND, "regulatory_measurement_mvp")
        self.assertFalse(CUSTOMER_GO)
        fields = checkpoint_fields()
        self.assertEqual(fields["checkpoint"], "GO")
        self.assertFalse(fields["customer_go"])
        self.assertFalse(fields["market_go"])
        self.assertFalse(fields["deployment_go"])

    def test_customer_go_true_is_rejected(self) -> None:
        dirty = checkpoint_fields()
        dirty["customer_go"] = True
        with self.assertRaises(CheckpointHonestyError):
            require_honest_checkpoint(dirty)

    def test_omitted_customer_go_is_rejected(self) -> None:
        with self.assertRaises(CheckpointHonestyError):
            require_honest_checkpoint({"checkpoint": "GO"})

    def test_no_go_payload_is_rejected_on_live_ssot(self) -> None:
        with self.assertRaises(CheckpointHonestyError):
            require_honest_checkpoint({"checkpoint": "NO_GO", "customer_go": False})


class LiveInjectionPinTests(unittest.TestCase):
    """Historical 03.09 pins stay dated. Live latest.json is the seam-clean contour."""

    def test_live_latest_is_seam_clean_targeted(self) -> None:
        payload = json.loads(
            (_REPO / "docs/evidence/defect-injection-recall-run-latest.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertGreaterEqual(payload["aggregate"]["trials"], 10)
        self.assertGreaterEqual(payload["aggregate"]["killed"], 9)
        self.assertEqual(payload["control_issue_count"], 0)
        self.assertIn("targeted", payload["detection_proxy"])
        self.assertIn("seam-clean", payload["plan_deviation"])
        self.assertFalse(payload["customer_go"])
        self.assertFalse(payload["closes_rt001"])

    def test_fixture_latest_pin_keeps_synthetic_denominator(self) -> None:
        payload = json.loads(
            (_REPO / "docs/evidence/defect-injection-recall-run-fixture-latest.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(payload["aggregate"]["trials"], 8)
        self.assertEqual(payload["aggregate"]["killed"], 1)
        self.assertFalse(payload["closes_rt001"])


if __name__ == "__main__":
    unittest.main()
