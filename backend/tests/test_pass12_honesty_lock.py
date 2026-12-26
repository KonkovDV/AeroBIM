"""GOST R 72514/72515 compatibility-not-certification and pre-commit hygiene locks."""

from __future__ import annotations

import unittest
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]

IMPACT_REL = "docs/quality/AI_SYSTEM_IMPACT_ASSESSMENT_GOST_R_72514_2026.md"

IMPACT_HEADINGS = (
    "совместимость не сертификация",
    "контекст и сценарии",
    "затронутые стороны",
    "пропущенное замечание",
    "ложное замечание",
    "человек в контуре",
    "журнал решений",
    "ограничения выборки",
    "план пересмотра",
)


class Pass12HonestyLockTests(unittest.TestCase):
    def test_impact_assessment_exists_with_required_headings(self) -> None:
        path = _REPO / IMPACT_REL
        self.assertTrue(path.is_file(), msg=IMPACT_REL)
        text = path.read_text(encoding="utf-8").lower()
        self.assertIn("гост р 72514-2026", text)
        self.assertIn("iso/iec 42005:2025", text)
        self.assertIn("64-ст", text)
        self.assertIn("30.01.2026", text)
        self.assertIn("protect.gost.ru", text)
        for heading in IMPACT_HEADINGS:
            self.assertIn(heading, text, msg=heading)
        self.assertNotIn("сертифицирован", text)

    def test_gost_r_72515_map_exists_and_is_not_certification(self) -> None:
        path = _REPO / "docs/quality/AI_TRANSPARENCY_TAXONOMY_GOST_R_72515_2026.md"
        self.assertTrue(path.is_file())
        text = path.read_text(encoding="utf-8").lower()
        self.assertIn("гост р 72515-2026", text)
        self.assertIn("iso/iec 12792:2025", text)
        self.assertIn("65-ст", text)
        self.assertIn("совместимость не сертификация", text)
        self.assertNotIn("сертифицирован", text)

    def test_pre_commit_quarantines_pack_suffixes_and_size(self) -> None:
        hook = (_REPO / ".githooks" / "pre-commit").read_text(encoding="utf-8").lower()
        for needle in (
            ".rvt",
            ".nwd",
            ".lir",
            ".dwg",
            "files/",
            ".local/pack/",
            ".local/pack-out/",
            "52428800",
        ):
            self.assertIn(needle, hook, msg=needle)


if __name__ == "__main__":
    unittest.main()
