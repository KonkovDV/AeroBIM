"""The weekly status repeats proven facts and never invents commercial numbers."""

from __future__ import annotations

import unittest
from pathlib import Path

from aerobim.domain.checkpoint import CHECKPOINT
from aerobim.tools.export_weekly_eng_status import build_weekly_status


class WeeklyEngStatusTests(unittest.TestCase):
    def test_build_includes_claim_boundary_and_owner_funnel(self) -> None:
        repo = Path(__file__).resolve().parents[2]
        payload = build_weekly_status(repo=repo)
        self.assertEqual(payload["artifact_type"], "aerobim_weekly_eng_status")
        self.assertEqual(payload["checkpoint"], CHECKPOINT)
        self.assertEqual(payload["commercial_funnel"]["status"], "OWNER_ONLY")
        self.assertIn("No invented commercial funnel", payload["claim_boundary"])
        ceiling = payload["ifc_cache_ram_ceiling"]
        self.assertEqual(ceiling["ceiling_bytes"], 8 * 256 * 1024 * 1024)
        self.assertIsNone(ceiling["measured_rss_delta_bytes"])
        self.assertFalse(ceiling["closes_rt003"])
        # The commercial block goes first, so an empty one cannot be overlooked.
        keys = list(payload.keys())
        self.assertLess(keys.index("commercial_funnel"), keys.index("runtime_baseline"))
        self.assertIn(
            payload["commercial_funnel"]["data_status"], {"MISSING", "PRESENT_OWNER_FILE"}
        )


if __name__ == "__main__":
    unittest.main()
