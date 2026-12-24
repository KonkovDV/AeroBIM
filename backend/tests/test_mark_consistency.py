"""A mark in a schedule, a room list or on a sheet against the element of the model."""

from __future__ import annotations

from pathlib import Path

import pytest
from customer_files import (
    Item,
    check_package,
    csv_file,
    docx_file,
    messages_of,
    model_file,
    pdf_file,
    pdf_table,
    xlsx_file,
)

from aerobim.application.services.mark_consistency import MarkConsistencyService
from aerobim.domain.mark_consistency import (
    MARK_RULE_PREFIX,
    RULE_AMBIGUOUS,
    RULE_AREA,
    RULE_CHECKED,
    RULE_COUNT,
    RULE_NOT_CHECKED,
    RULE_THICKNESS,
)
from aerobim.domain.models import (
    CapabilityState,
    DrawingSource,
    PackageOutcome,
    Severity,
    ValidationIssue,
    ValidationReport,
)
from aerobim.infrastructure.adapters.ifc_marked_elements import IfcMarkedElementReader

_WALL_RULE = "AEROBIM-PD-RD-WALL-WIDTH"
# The name of a wall as Revit writes it. The mark stands in a property.
_REVIT_NAME = "Базовая стена:Наружная 200 мм:345678"


def _wall(mark: str = "СТ-1", width: float | None = 200.0, **more: object) -> Item:
    return Item("IfcWall", _REVIT_NAME, mark=mark, width=width, **more)  # type: ignore[arg-type]


def _walls(tmp_path: Path, *items: Item) -> Path:
    return model_file(tmp_path / "model.ifc", items or [_wall("СТ-1"), _wall("СТ-2", 120.0)])


def _schedule(path: Path, *rows: tuple[str, object]) -> Path:
    """The same wall schedule in the format of the file name."""

    header, title = ["Марка", "Толщина, мм"], "Ведомость стен"
    body = [[mark, value] for mark, value in rows or (("СТ-1", 250), ("СТ-2", 120))]
    if path.suffix == ".docx":
        return docx_file(path, [title, [header, *body]])
    if path.suffix == ".csv":
        return csv_file(path, [[title, ""], header, *body])
    if path.suffix == ".pdf":
        texts = [header, *([mark, str(value)] for mark, value in body)]
        return pdf_table(path, title, texts, widths=(80.0, 90.0))
    return xlsx_file(path, [[title], header, *body], title="Стены")


def _marks(report: ValidationReport) -> list[ValidationIssue]:
    return [issue for issue in report.issues if issue.rule_id.startswith(MARK_RULE_PREFIX)]


def _errors(report: ValidationReport) -> list[str]:
    return [issue.message for issue in report.issues if issue.severity is Severity.ERROR]


@pytest.mark.parametrize("suffix", [".xlsx", ".docx", ".csv", ".pdf"])
def test_wrong_thickness_in_a_schedule_is_found(tmp_path: Path, suffix: str) -> None:
    schedule = _schedule(tmp_path / f"Ведомость{suffix}")

    report = check_package(ifc=_walls(tmp_path), requirement=schedule)

    (message,) = _errors(report)
    assert message.startswith(
        f"Стена СТ-1: в документе «Ведомость{suffix}» толщина 250 мм, в модели 200 мм."
    )
    assert messages_of(report, RULE_CHECKED) == [
        f"Документ «Ведомость{suffix}» сверен с моделью: позиций 2, расходится 1."
    ]
    (issue,) = [issue for issue in _marks(report) if issue.rule_id == RULE_THICKNESS]
    assert (issue.expected_value, issue.observed_value, issue.unit) == ("250 мм", "200 мм", None)
    assert issue.element_guid
    assert report.summary.outcome is PackageOutcome.FAILED


@pytest.mark.parametrize("field", ["requirement", "technical_spec", "calculation"])
def test_schedule_is_checked_in_every_field(tmp_path: Path, field: str) -> None:
    schedule = _schedule(tmp_path / "ved.xlsx")

    report = check_package(ifc=_walls(tmp_path), **{field: schedule})

    assert len(messages_of(report, RULE_THICKNESS)) == 1


def test_schedule_on_a_sheet_is_checked_and_shown_on_the_page(tmp_path: Path) -> None:
    sheet = _schedule(tmp_path / "АР-1.pdf")

    report = check_package(ifc=_walls(tmp_path), drawings=[sheet])

    (issue,) = [issue for issue in _marks(report) if issue.rule_id == RULE_THICKNESS]
    zone = issue.problem_zone
    assert zone is not None
    assert (zone.sheet_id, zone.page_number) == ("АР-1", 1)
    assert zone.x and zone.y and zone.width and zone.height


def test_equal_values_give_no_finding(tmp_path: Path) -> None:
    schedule = _schedule(tmp_path / "ved.xlsx", ("СТ-1", 200), ("СТ-2", "120"))

    report = check_package(ifc=_walls(tmp_path), requirement=schedule)

    assert [issue.rule_id for issue in _marks(report)] == [RULE_CHECKED]
    assert report.summary.passed is True


@pytest.mark.parametrize(
    ("line", "rule_id"),
    [
        ("СТ-1 толщина 250 мм", _WALL_RULE),
        ("СТ-1 t=250", RULE_THICKNESS),
        ("СТ-1  250", RULE_AMBIGUOUS),
    ],
)
def test_note_on_a_sheet_is_matched_by_the_mark(tmp_path: Path, line: str, rule_id: str) -> None:
    sheet = pdf_file(tmp_path / "sheet.pdf", [line])

    report = check_package(ifc=_walls(tmp_path), drawings=[sheet])

    (message,) = messages_of(report, rule_id)
    assert message.startswith("Стена СТ-1:") and "250" in message and "200 мм" in message
    assert report.summary.passed is False


def test_sheet_read_from_its_text_does_not_block_a_correct_package(tmp_path: Path) -> None:
    """Выноски прочитаны и сошлись: лист не пустой, хотя рисунок на нём не разобран."""

    sheet = pdf_file(tmp_path / "Лист АР-1.pdf", ["План этажа", "СТ-1 t=200", "Масштаб 1:100"])
    report = check_package(ifc=_walls(tmp_path, _wall()), drawings=[sheet])

    assert report.summary.outcome is PackageOutcome.REVIEW_REQUIRED
    assert report.capabilities.raster.status is not CapabilityState.FAILED
    [sparse] = [i for i in report.issues if i.rule_id == "AEROBIM-LOGIC-SPARSE-PACKAGE"]
    assert sparse.severity is Severity.INFO


def test_sheet_without_a_single_value_blocks_the_pass(tmp_path: Path) -> None:
    sheet = pdf_file(tmp_path / "Лист АР-1.pdf", ["План этажа", "Масштаб 1:100"])
    report = check_package(ifc=_walls(tmp_path, _wall()), drawings=[sheet])

    assert report.summary.outcome is PackageOutcome.BLOCKED


@pytest.mark.parametrize("line", ["СТ-1 толщина 200 мм", "СТ-1 t=200", "СТ-1  200", "СТ-9  250"])
def test_note_that_agrees_or_is_unclear_stays_silent(tmp_path: Path, line: str) -> None:
    sheet = pdf_file(tmp_path / "sheet.pdf", [line])

    report = check_package(ifc=_walls(tmp_path), drawings=[sheet])

    open_rules = (_WALL_RULE, RULE_THICKNESS, RULE_AMBIGUOUS, RULE_NOT_CHECKED)
    assert [rule for rule in open_rules if messages_of(report, rule)] == []


def test_one_note_gives_one_finding(tmp_path: Path) -> None:
    sheet = pdf_file(tmp_path / "sheet.pdf", ["Стена СТ-1 толщина 250 мм"])

    report = check_package(ifc=_walls(tmp_path), drawings=[sheet])

    assert len(_errors(report)) == 1


@pytest.mark.parametrize(
    ("stated", "found"),
    [(380, False), (400, False), (500, False), (510, True), (120, True)],
    ids=["masonry", "masonry with plaster", "whole wall", "no such sum", "layers apart"],
)
def test_layers_of_the_wall_are_taken_into_account(
    tmp_path: Path, stated: int, found: bool
) -> None:
    ifc = _walls(tmp_path, _wall("НС-1", None, layers=(20.0, 380.0, 100.0)))
    schedule = _schedule(tmp_path / "ved.xlsx", ("НС-1", stated))

    report = check_package(ifc=ifc, requirement=schedule)

    conflicts = messages_of(report, RULE_THICKNESS)
    assert bool(conflicts) is found
    if found:
        assert "в модели 500 мм" in conflicts[0]
        assert "Слои в модели: 20 + 380 + 100 мм." in conflicts[0]


def test_walls_of_one_mark_with_two_widths_need_a_person(tmp_path: Path) -> None:
    ifc = _walls(tmp_path, _wall("СТ-1", 200.0), _wall("СТ-1", 250.0))
    schedule = _schedule(tmp_path / "ved.xlsx", ("СТ-1", 250))

    report = check_package(ifc=ifc, requirement=schedule)

    (message,) = messages_of(report, RULE_AMBIGUOUS)
    assert "200 мм (1 шт.), 250 мм (1 шт.)" in message
    assert _errors(report) == []
    assert report.summary.passed is False


def _rooms(tmp_path: Path, *areas: tuple[str, float | None]) -> Path:
    items = [Item("IfcSpace", number, area=area) for number, area in areas]
    return model_file(tmp_path / "model.ifc", items)


def _room_list(path: Path, *rows: tuple[object, object]) -> Path:
    header = ["Номер помещения", "Площадь, м2"]
    return xlsx_file(path, [["Экспликация помещений"], header, *map(list, rows)])


def test_wrong_area_of_a_room_is_found(tmp_path: Path) -> None:
    ifc = _rooms(tmp_path, ("101", 20.0), ("102", 14.02))
    rooms = _room_list(tmp_path / "expl.xlsx", (101, 25), (102, 14))

    report = check_package(ifc=ifc, requirement=rooms)

    (message,) = _errors(report)
    assert message.startswith(
        "Помещение 101: в документе «expl.xlsx» площадь 25 м², в модели 20 м²."
    )
    assert "Разница 5 м²." in message


def test_small_shift_of_an_area_is_a_warning(tmp_path: Path) -> None:
    ifc = _rooms(tmp_path, ("101", 25.30))
    rooms = _room_list(tmp_path / "expl.xlsx", (101, "25,15"))

    report = check_package(ifc=ifc, requirement=rooms)

    (issue,) = [issue for issue in _marks(report) if issue.rule_id == RULE_AREA]
    assert issue.severity is Severity.WARNING


def test_one_room_number_on_two_floors(tmp_path: Path) -> None:
    ifc = _rooms(tmp_path, ("1", 20.0), ("1", 30.0))
    fits = _room_list(tmp_path / "ok.xlsx", (1, 30), (1, 20))
    wrong = _room_list(tmp_path / "bad.xlsx", (1, 30), (1, 25))

    clean = check_package(ifc=ifc, requirement=fits)
    odd = check_package(ifc=ifc, requirement=wrong)

    assert [issue.rule_id for issue in _marks(clean)] == [RULE_CHECKED]
    (message,) = messages_of(odd, RULE_AMBIGUOUS)
    assert "площадь 25 м²" in message and "нет ни у одного помещения" in message


def test_other_number_of_doors_needs_a_person(tmp_path: Path) -> None:
    ifc = model_file(tmp_path / "model.ifc", [Item("IfcDoor", "Дверь", mark="Д-1")] * 2)
    doors = xlsx_file(tmp_path / "dv.xlsx", [["Ведомость дверей"], ["Поз.", "Кол."], ["Д-1", 3]])

    report = check_package(ifc=ifc, technical_spec=doors)

    (message,) = messages_of(report, RULE_COUNT)
    assert message.startswith(
        "Дверь Д-1: в документе «dv.xlsx» количество 3 шт., в модели 2 шт. Место"
    )
    assert report.summary.outcome is PackageOutcome.BLOCKED


def test_marks_the_model_does_not_have_are_named(tmp_path: Path) -> None:
    schedule = _schedule(tmp_path / "ved.xlsx", ("СТ-1", 200), ("СТ-7", 250))

    report = check_package(ifc=_walls(tmp_path), requirement=schedule)

    assert messages_of(report, RULE_NOT_CHECKED) == [
        "В модели нет марок из документа «ved.xlsx»: СТ-7. Их значения не сверены. "
        "Проверьте их вручную."
    ]
    assert report.summary.outcome is PackageOutcome.BLOCKED


def test_walls_without_a_thickness_are_named(tmp_path: Path) -> None:
    ifc = _walls(tmp_path, _wall("СТ-1", None))
    schedule = _schedule(tmp_path / "ved.xlsx", ("СТ-1", 200))

    report = check_package(ifc=ifc, requirement=schedule)

    (message,) = messages_of(report, RULE_NOT_CHECKED)
    assert message.startswith("В модели нет толщины у элементов с маркой СТ-1.")
    assert report.summary.passed is False


def test_documents_are_compared_without_a_model(tmp_path: Path) -> None:
    schedule = _schedule(tmp_path / "ved.xlsx", ("СТ-1", 250))
    sheet = pdf_file(tmp_path / "sheet.pdf", ["СТ-1 толщина 200 мм"])

    report = check_package(ifc=None, requirement=schedule, drawings=[sheet])

    (message,) = messages_of(report, RULE_THICKNESS)
    assert message == (
        "Стена СТ-1: в документе «ved.xlsx» толщина 250 мм, в документе «sheet.pdf» 200 мм. "
        "Места: лист «Стены», ячейка B3; страница 1."
    )
    assert report.summary.passed is False


def test_documents_are_compared_when_the_model_lacks_the_mark(tmp_path: Path) -> None:
    schedule = _schedule(tmp_path / "ved.xlsx", ("СТ-7", 250))
    sheet = pdf_file(tmp_path / "sheet.pdf", ["СТ-7 толщина 200 мм"])

    report = check_package(ifc=_walls(tmp_path), requirement=schedule, drawings=[sheet])

    (message,) = messages_of(report, RULE_THICKNESS)
    assert message.endswith("С моделью эти значения сверить не удалось.")


def test_sheet_of_another_revision_is_not_compared(tmp_path: Path) -> None:
    sheet = DrawingSource(path=_schedule(tmp_path / "АР-1.pdf"), sheet_id="АР-1", revision="2")

    report = check_package(ifc=_walls(tmp_path), drawings=[sheet], revision="1")

    assert messages_of(report, RULE_THICKNESS) == []
    (message,) = messages_of(report, RULE_NOT_CHECKED)
    assert "ревизия 2, у модели 1" in message
    assert report.summary.passed is False


def test_unread_model_is_not_a_pass(tmp_path: Path) -> None:
    class _BrokenReader:
        def read(self, ifc_path: Path, kinds: object) -> tuple[()]:
            raise RuntimeError("LENGTHUNIT scale NOT_VERIFIED")

    from aerobim.application.services.document_reading import PackageDocument
    from aerobim.domain.document_intake import DocumentRole
    from aerobim.domain.mark_tables import TableFact, TableQuantity
    from aerobim.domain.models import CapabilityState, RequirementSource

    fact = TableFact("СТ-1", TableQuantity.THICKNESS, 0.25, 0.0005, "ved.xlsx")
    document = PackageDocument(DocumentRole.REQUIREMENT, RequirementSource(), facts=(fact,))

    issues, capability = MarkConsistencyService(_BrokenReader()).evaluate(
        ifc_path=tmp_path / "model.ifc", documents=[document]
    )

    assert [issue.rule_id for issue in issues] == [RULE_NOT_CHECKED]
    assert capability is not None and capability.status is CapabilityState.NOT_VERIFIED


@pytest.mark.parametrize(
    "wall",
    [
        Item("IfcWall", "СТ-1", width=200.0),
        Item("IfcWall", "Стена 7", mark="СТ-1", width=200.0),
        Item("IfcWall", "Базовая стена:СТ-1_Кирпич_200:345678", width=200.0),
        Item("IfcWall", "Стена", width=200.0, type_name="СТ-1"),
        Item("IfcWall", "Стена", mark="CT1", width=200.0),
    ],
    ids=["name", "property", "part of a Revit name", "type", "Latin letters"],
)
@pytest.mark.parametrize(("schema", "unit"), [("IFC4", "MILLIMETERS"), ("IFC4", "METERS")])
def test_mark_and_width_are_read_wherever_the_model_keeps_them(
    tmp_path: Path, wall: Item, schema: str, unit: str
) -> None:
    from aerobim.domain.mark_tables import ElementKind, mark_key

    width = 0.2 if unit == "METERS" else 200.0
    path = model_file(
        tmp_path / "model.ifc", [wall._replace(width=width)], schema=schema, unit=unit
    )

    (element,) = IfcMarkedElementReader().read(path, [ElementKind.WALL])

    assert mark_key("СТ-1") in element.keys
    assert element.thickness_m == pytest.approx(0.2)


def test_grades_and_sizes_in_a_name_are_not_marks(tmp_path: Path) -> None:
    from aerobim.domain.mark_tables import ElementKind, mark_key

    path = model_file(
        tmp_path / "model.ifc", [Item("IfcWall", "Стена:Бетон B25 REI60 200 мм:345678")]
    )

    (element,) = IfcMarkedElementReader().read(path, [ElementKind.WALL])

    assert element.keys.isdisjoint({mark_key(text) for text in ("B25", "REI60", "200", "345678")})
