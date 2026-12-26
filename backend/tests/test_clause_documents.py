"""A sentence of the brief against the schedules and sheets, where the model cannot answer."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from customer_files import Item, check_package, docx_file, model_file, pdf_file, xlsx_file

from aerobim.domain.clause_check import DocumentClause
from aerobim.domain.clause_documents import compare_with_documents
from aerobim.domain.mark_tables import ElementKind, TableFact, TableQuantity
from aerobim.domain.models import (
    RequirementSource,
    Severity,
    ValidationIssue,
    ValidationReport,
)
from aerobim.domain.requirement_clauses import read_clauses, requirement_of

_WALL = "Толщина стены СТ-1 — 250 мм"
_ROOM = "Площадь помещения 101 — не менее 25 м2"


def _between(report: ValidationReport) -> list[ValidationIssue]:
    return [
        issue
        for issue in report.issues
        if issue.match_method == "clause" and issue.element_guid is None and issue.expected_value
    ]


def _brief(tmp_path: Path, *sentences: str) -> Path:
    return docx_file(tmp_path / "ТЗ.docx", list(sentences))


def _rooms(tmp_path: Path, *rows: Sequence[object]) -> Path:
    head = [["Экспликация помещений"], ["Номер", "Наименование", "Площадь, м2"]]
    return xlsx_file(tmp_path / "Экспликация.xlsx", [*head, *rows])


def test_sheet_that_breaks_the_brief_is_found_without_a_model(tmp_path: Path) -> None:
    sheet = pdf_file(tmp_path / "АР.pdf", ["СТ-1 толщина 200 мм"])

    report = check_package(ifc=None, technical_spec=_brief(tmp_path, _WALL), drawings=[sheet])

    [issue] = _between(report)
    assert issue.severity is Severity.ERROR
    assert (issue.expected_value, issue.observed_value) == ("250 мм", "200 мм")
    assert issue.message == (
        "Стена СТ-1: в документе «АР.pdf» толщина 200 мм, а в документе «ТЗ.docx» указано "
        "250 мм. Пункт: «Толщина стены СТ-1 — 250 мм» (абзац 1). Место значения: страница 1."
    )


def test_schedule_that_breaks_the_brief_is_found_without_a_model(tmp_path: Path) -> None:
    rooms = _rooms(tmp_path, [101, "Гостиная", "24"], [102, "Кухня", "9"])

    report = check_package(ifc=None, technical_spec=_brief(tmp_path, _ROOM), others=[rooms])

    [issue] = _between(report)
    assert (issue.target_ref, issue.observed_value) == ("101", "24 м²")
    assert "требуется не менее 25 м²" in issue.message
    assert "ячейка C3" in issue.message


@pytest.mark.parametrize("area", ["25", "25,4", "31"])
def test_schedule_that_meets_the_brief_is_silent(tmp_path: Path, area: str) -> None:
    rooms = _rooms(tmp_path, [101, "Гостиная", area])

    report = check_package(ifc=None, technical_spec=_brief(tmp_path, _ROOM), others=[rooms])

    assert _between(report) == []


def test_model_answers_first(tmp_path: Path) -> None:
    rooms = _rooms(tmp_path, [101, "Гостиная", "24"])
    brief = _brief(tmp_path, _ROOM)

    with_area = model_file(tmp_path / "a.ifc", [Item("IfcSpace", "101", area=26.0)])
    assert _between(check_package(ifc=with_area, technical_spec=brief, others=[rooms])) == []

    without = model_file(tmp_path / "b.ifc", [Item("IfcSpace", "101")])
    [issue] = _between(check_package(ifc=without, technical_spec=brief, others=[rooms]))
    assert "С моделью эти значения сверить не удалось." in issue.message


def test_same_number_on_several_floors_is_a_question(tmp_path: Path) -> None:
    rooms = _rooms(tmp_path, [101, "Гостиная", "24"], [101, "Гостиная", "26"])

    report = check_package(ifc=None, technical_spec=_brief(tmp_path, _ROOM), others=[rooms])

    assert [issue.severity for issue in _between(report)] == [Severity.WARNING]


def _clause(sentence: str) -> DocumentClause:
    [clause] = read_clauses(sentence).clauses
    requirement = requirement_of(clause, RequirementSource(), rule_id="R-1")
    return DocumentClause(clause, requirement, "ТЗ.docx")


def _fact(mark: str, value: float, *kinds: ElementKind, assumed: bool = False) -> TableFact:
    area = ElementKind.ROOM in kinds
    return TableFact(
        mark=mark,
        quantity=TableQuantity.AREA if area else TableQuantity.THICKNESS,
        value=value,
        tolerance=0.0005,
        document="ведомость.xlsx",
        kinds=frozenset(kinds),
        assumed=assumed,
    )


@pytest.mark.parametrize(
    ("sentence", "fact"),
    [
        (_WALL, _fact("СТ-2", 0.2, ElementKind.WALL)),
        (_WALL, _fact("СТ-1", 0.2, ElementKind.SLAB)),
        (_WALL, _fact("СТ-1", 0.2, assumed=True)),
        ("Площадь квартиры 101 — не менее 60 м2", _fact("101", 14.0, ElementKind.ROOM)),
        ("Толщина несущих стен — не менее 250 мм", _fact("СТ-1", 0.2, ElementKind.WALL)),
    ],
)
def test_values_of_other_things_are_not_compared(sentence: str, fact: TableFact) -> None:
    assert compare_with_documents([_clause(sentence)], [fact], None) == ()
