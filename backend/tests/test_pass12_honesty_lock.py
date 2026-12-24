"""Pass 12 honesty lock — must fail on HEAD before the matching docs/rows exist.

Attacks: denylist pointer, manual scan roots, version-compare as advantage,
machine-readable requirements as advantage, foreign metrics as ours, missing
AI impact assessment, customer norm-pack as the only path, questionnaire/video
as a non-publication.
"""

from __future__ import annotations

import unittest
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]

PASS12_FORBIDDEN_PHRASES = (
    "пакет заказчика проверен",
    "43 гб обработаны",
    "режим данных согласован",
    "соглашение о конфиденциальности подписано",
    "первые в россии сравниваем версии документации",
    "точнее городского нормоконтроля",
    "заменяем зарубежные проверяльщики моделей",
    "поддерживаем машиночитаемые требования лучше рынка",
    "интегрированы с платформой заказчика",
)

IMPACT_REL = "docs/ai.md"
SURFACES_REL = "docs/quality/PUBLIC_SURFACES_PROTOCOL_2026.md"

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
    def test_pass12_phrases_are_in_wording_ssot(self) -> None:
        import json

        payload = json.loads(
            (_REPO / "audit" / "claims_forbidden_wording.json").read_text(encoding="utf-8")
        )
        phrases = [str(item).lower() for item in payload["forbidden_affirmative_phrases"]]
        for phrase in PASS12_FORBIDDEN_PHRASES:
            self.assertIn(phrase, phrases)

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
        path = _REPO / "docs/ai.md"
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

    def test_kitchen_scan_uses_git_ls_files_not_content_roots(self) -> None:
        source = (_REPO / "scripts" / "kitchen_denylist.py").read_text(encoding="utf-8")
        self.assertIn("git", source)
        self.assertIn("ls-files", source)
        self.assertIn("class defect", source.lower())
        self.assertNotRegex(source, r"_CONTENT_ROOTS|_KITCHEN_SCAN_ROOTS")


if __name__ == "__main__":
    unittest.main()
