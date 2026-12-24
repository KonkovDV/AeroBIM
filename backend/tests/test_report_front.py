"""Первая страница отчёта: итог словами, расхождения, честный список непроверенного."""

from __future__ import annotations

import re
from dataclasses import asdict, fields
from typing import Any

import pytest
from test_report_pdf_coverage import extract_pdf_text

from aerobim.domain.models import ReportCapabilities
from aerobim.domain.package_outcome import PackageOutcome
from aerobim.presentation.http import report_front
from aerobim.presentation.http.report_front import checked_at, front_page
from aerobim.presentation.http.report_html import render_report_html
from aerobim.presentation.http.report_pdf import render_report_pdf_bytes

CYRILLIC = re.compile("[А-Яа-яЁё]")


def _finding(**fields_: Any) -> dict[str, Any]:
    essence = fields_.pop("essence", "Стена СТ-1: толщина 250 мм, в модели 200 мм")
    return {
        "rule_id": "AEROBIM-MARK-THICKNESS",
        "severity": "error",
        "message": f"{essence}. Место в документе: лист «Стены», ячейка B4.",
        "remark": {"essence": essence, "clause_cite": "пункт нормы не привязан"},
        "target_ref": "СТ-1",
        "element_guid": "2vBIc3rC5E8vk5yrWDspaN",
        "storey_name": "Этаж 1",
        "element_name": "Стена 5",
        "evidence_refs": ["document:Ведомость стен.xlsx#лист «Стены», ячейка B4"],
        "priority": 145,
        "category": "cross-document",
        "origin": "deterministic",
        **fields_,
    }


def _data(outcome: str = "failed", *issues: dict[str, Any], **more: Any) -> dict[str, Any]:
    errors = sum(item.get("severity") == "error" for item in issues)
    summary = {
        "outcome": outcome,
        "passed": outcome in {"pass", "pass_with_warnings"},
        "issue_count": len(issues),
        "error_count": errors,
        "warning_count": sum(item.get("severity") == "warning" for item in issues),
        "requirement_count": 0,
    }
    return {"summary": summary, "issues": list(issues), **more}


@pytest.mark.parametrize(
    ("outcome", "verdict", "css_class"),
    [
        ("failed", "Не пройдено", "fail"),
        ("blocked", "Проверить не удалось", "fail"),
        ("review_required", "Нужен взгляд эксперта", "review-required"),
        ("pass_with_warnings", "Пройдено с предупреждениями", "pass"),
        ("pass", "Пройдено", "pass"),
    ],
)
def test_every_outcome_has_its_own_words(outcome: str, verdict: str, css_class: str) -> None:
    assert outcome in {item.value for item in PackageOutcome}
    page = front_page(_data(outcome))
    assert (page.verdict, page.css_class) == (verdict, css_class)
    assert "не заменяет" in page.words.note


def test_a_report_without_an_outcome_falls_back_to_the_flag() -> None:
    data = _data("failed")
    del data["summary"]["outcome"]
    assert front_page(data).verdict == "Не пройдено"
    data["summary"]["passed"] = True
    assert front_page(data).verdict == "Пройдено"


def test_a_mismatch_shows_the_place_and_the_element() -> None:
    [row] = front_page(_data("failed", _finding())).rows
    assert row.essence == "Стена СТ-1: толщина 250 мм, в модели 200 мм"
    assert row.basis == "Место в документе: лист «Стены», ячейка B4."
    assert (row.element, row.guid) == ("Этаж 1, Стена 5", "2vBIc3rC5E8vk5yrWDspaN")
    assert row.severity == "ошибка"


def test_the_clause_is_named_once() -> None:
    quote = "Пункт документа «ТЗ.docx»: «1. Предел огнестойкости стен не менее REI 90» (абзац 3)."
    essence = "Стена СТ-2: предел огнестойкости REI 60, требуется не ниже REI 90"
    remark = {"essence": essence, "clause_cite": "ТЗ.docx п. 1"}
    document = _finding(
        essence=essence, message=f"{essence}. {quote}", remark=remark, norm_source="ТЗ.docx"
    )
    norm = _finding(remark={"essence": essence, "clause_cite": "СП 2.13130 п. 5.4"}, message="x")
    [first, second] = front_page(_data("failed", document, norm)).rows
    assert first.basis == quote
    assert second.basis == "СП 2.13130 п. 5.4"


def test_what_the_expert_rejected_leaves_the_list_but_is_counted() -> None:
    rejected = _finding(review={"state": "rejected", "machine_text": "x"})
    confirmed = _finding(essence="Дверь ДГ-2: ширина 800 мм", review={"state": "accepted"})
    page = front_page(_data("failed", rejected, confirmed))
    assert [row.state for row in page.rows] == ["подтверждено экспертом"]
    assert page.lead.startswith("Расхождений: 1, из них ошибок: 1.")
    assert "Отклонено экспертом: 1." in page.remarks[0]


def test_every_check_of_the_program_has_russian_words() -> None:
    known = {*report_front._NAMES_RU, *report_front._BEYOND_RU}
    assert {item.name for item in fields(ReportCapabilities)} <= known
    assert set(report_front._BEYOND_EN) == set(report_front._BEYOND_RU)


def test_a_default_report_names_every_check_that_did_not_run() -> None:
    page = front_page(_data("review_required", capabilities=asdict(ReportCapabilities())))
    count = len(fields(ReportCapabilities))
    assert len(page.not_run) + len(page.beyond) == count
    assert all(CYRILLIC.search(line) and line[0].isupper() for line in page.not_run + page.beyond)


def test_a_failed_check_is_not_called_a_missing_file() -> None:
    capabilities = {"ids": {"status": "failed", "reason": "IDS validation not requested"}}
    [line] = front_page(_data("blocked", capabilities=capabilities)).not_run
    assert "завершилась ошибкой" in line
    assert "не приложен" not in line


def test_the_english_page_does_not_mix_languages() -> None:
    capabilities = asdict(ReportCapabilities())
    page = front_page(_data("failed", capabilities=capabilities), locale="en")
    shown = [page.verdict, page.lead, page.words.title, page.words.note, *page.beyond]
    assert not any(CYRILLIC.search(line) for line in shown)


def test_the_time_is_printed_as_people_write_it() -> None:
    assert checked_at({"created_at": "2026-12-24T11:05:00+03:00"}) == "24.12.2026 08:05 UTC"
    assert checked_at({"created_at": "вчера"}) == "вчера"
    assert checked_at({}) == ""


def test_the_first_page_comes_before_the_technical_record() -> None:
    page = render_report_html("r" * 32, _data("failed", _finding()))
    first, _mark, technical = page.partition('<details id="technical">')
    assert "Не пройдено" in first and "ячейка B4" in first
    for word in ("summary.passed", "customer_go", "is_accuracy", "finding_id", "machine="):
        assert word not in first
    assert "summary.passed=false" in technical


def test_text_from_files_cannot_become_markup() -> None:
    bad = "<img src=x onerror=alert(1)>"
    finding = _finding(essence=bad, storey_name=bad, element_name=bad, element_guid=bad)
    page = render_report_html("r" * 32, _data("failed", finding, project_name=bad))
    assert bad not in page
    assert page.count("&lt;img src=x onerror=alert(1)&gt;") >= 4


def test_the_pdf_has_the_same_first_page() -> None:
    text = extract_pdf_text(render_report_pdf_bytes("r" * 32, _data("failed", _finding())))
    flat = " ".join(text.split())
    assert flat.index("Не пройдено") < flat.index("Что не сходится (1)") < flat.index("Outcome:")
    assert "Стена СТ-1: толщина 250 мм, в модели 200 мм" in flat
