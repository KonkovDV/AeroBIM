"""Honesty + inventory for public jurisdiction IDS packs (not appointing-party)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


class PublicJurisdictionPackTests(unittest.TestCase):
    def test_dgp_xml_artifacts_present(self) -> None:
        dgp = REPO / "samples" / "agr" / "dgp"
        self.assertTrue((dgp / "AGR_TEO.xml").is_file())
        self.assertTrue((dgp / "Vedomost_AGR.xml").is_file())
        self.assertTrue((dgp / "Vedomost_AGR_VED_NEW.xsd").is_file())
        source = (dgp / "SOURCE.md").read_text(encoding="utf-8")
        self.assertIn("разные документы", source)
        self.assertIn("не означает, что город его примет", source)

    def test_coverage_artifacts_keep_rt002_open(self) -> None:
        for stem in (
            "norm-pack-moscow-agr-coverage-2026-08",
            "norm-pack-spbexp-coverage-2026-08",
        ):
            data = json.loads(
                (REPO / "docs" / "evidence" / f"{stem}.json").read_text(encoding="utf-8")
            )
            self.assertFalse(data["closes_rt002_customer_profile"])
            self.assertFalse(data.get("customer_alias"))
            self.assertFalse(data.get("customer_signed"))


if __name__ == "__main__":
    unittest.main()
