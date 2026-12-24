"""Предложения сводов правил: программа не проверяет нормы и не должна делать вид, что проверяет."""

from __future__ import annotations

import json
from pathlib import Path

from customer_files import Item, check_package, docx_file, model_file

from aerobim.domain.document_intake import RULE_DOCUMENT_NOTHING_TO_CHECK
from aerobim.domain.package_outcome import PackageOutcome
from aerobim.domain.requirement_clauses import read_clauses

ROOT = Path(__file__).resolve().parents[2]
SENTENCES = [
    entry["text"]
    for entry in json.loads(
        (ROOT / "samples" / "benchmarks" / "norm-sentences.json").read_text(encoding="utf-8")
    )["sentences"]
]


def test_no_conditional_sentence_is_turned_into_a_demand() -> None:
    """«Двери эвакуационных выходов EI 15» это не «все двери EI 15»."""

    read = {text: read_clauses(text).clauses for text in SENTENCES}

    assert len(SENTENCES) == 77
    assert {text: clauses for text, clauses in read.items() if clauses} == {}


def test_text_of_a_norm_blocks_the_pass_and_is_named(tmp_path: Path) -> None:
    door = Item("IfcDoor", "Дверь", "Д-1", attributes={"OverallWidth": 600.0})
    report = check_package(
        ifc=model_file(tmp_path / "Дом.ifc", [door]),
        technical_spec=docx_file(tmp_path / "Выписка из норм.docx", SENTENCES),
    )

    said = [issue for issue in report.issues if issue.rule_id == RULE_DOCUMENT_NOTHING_TO_CHECK]
    assert len(said) == 1
    assert "Выписка из норм.docx" in said[0].message
    assert report.summary.outcome is PackageOutcome.BLOCKED
