"""End-to-end checks for folder checking and the 6-file training house fixtures."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from aerobim.tools.check_folder import check, read_folder, write_reports

_ROOT = Path(__file__).resolve().parents[2]
_WITH_ERRORS = _ROOT / "samples" / "packages" / "house-with-errors"
_CORRECT = _ROOT / "samples" / "packages" / "house-correct"
_MANIFEST = _ROOT / "samples" / "packages" / "house-with-errors.json"


def test_house_with_errors_catches_all_planted_mismatches_and_exports_sarif() -> None:
    manifest = json.loads(_MANIFEST.read_text(encoding="utf-8"))
    folder = read_folder(_WITH_ERRORS)
    report = check(folder, name="Учебный дом с подброшенными ошибками")

    assert report.summary.passed is False
    messages = [issue.message for issue in report.issues]
    missing = [
        item["answer"]
        for item in manifest["planted"]
        if not any(item["answer"] in msg for msg in messages)
    ]
    assert missing == [], f"Missed planted errors: {missing}"
    assert any(manifest["left_for_a_person"] in msg for msg in messages)

    with tempfile.TemporaryDirectory() as tmp:
        out_html = Path(tmp) / "house.html"
        written = write_reports(report, folder, out_html, sarif=True)
        assert len(written) == 2
        sarif_path = out_html.with_suffix(".sarif.json")
        assert sarif_path.is_file()
        sarif = json.loads(sarif_path.read_text(encoding="utf-8"))
        assert sarif["version"] == "2.1.0"
        assert len(sarif["runs"][0]["results"]) >= len(manifest["planted"])


def test_house_correct_has_no_planted_mismatch_errors() -> None:
    folder = read_folder(_CORRECT)
    report = check(folder, name="Учебный дом без расхождений")
    assert report.summary.error_count == 0
