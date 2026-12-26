"""A package that cannot be compared in full says why and never passes."""

from __future__ import annotations

from pathlib import Path

import pytest
from customer_files import Item, check_package, docx_file, messages_of, model_file, xlsx_file

from aerobim.domain.package_composition import (
    RULE_MODEL_UNREAD,
    RULE_NO_MODEL,
    RULE_ONLY_MODEL,
    ModelProblem,
    PackageComposition,
    composition_issues,
)
from aerobim.infrastructure.adapters.ifc_file_open import (
    IfcTruncatedError,
    open_ifc_file,
    open_ifc_model,
)
from aerobim.infrastructure.adapters.ifc_model_reading import IfcModelReadingProbe

EMPTY_MODEL = (
    "ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((''),'2;1');\nFILE_NAME('','',(''),(''),'','','');\n"
    "FILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n#1=IFCCARTESIANPOINT((0.,0.,0.));\nENDSEC;\n"
    "END-ISO-10303-21;\n"
)


def _house(tmp_path: Path) -> Path:
    return model_file(
        tmp_path / "Дом.ifc",
        [
            Item("IfcWall", name="СТ-1", mark="СТ-1", width=200),
            Item("IfcSpace", name="101", area=20.0),
        ],
    )


def _broken(tmp_path: Path, how: ModelProblem) -> Path:
    text = _house(tmp_path).read_text(encoding="utf-8")
    body = {
        ModelProblem.TRUNCATED: text[: len(text) * 2 // 3],
        ModelProblem.UNKNOWN_SCHEMA: text.replace("(('IFC4'))", "(('IFC9'))"),
        ModelProblem.DAMAGED: "это не модель",
        ModelProblem.EMPTY: EMPTY_MODEL,
    }[how]
    path = tmp_path / "Корпус 2.ifc"
    path.write_text(body, encoding="utf-8")
    return path


def test_a_model_that_was_cut_off_is_never_opened_as_a_smaller_building(tmp_path: Path) -> None:
    cut = _broken(tmp_path, ModelProblem.TRUNCATED)
    for open_model in (open_ifc_model, open_ifc_file):
        with pytest.raises(IfcTruncatedError, match="cut off"):
            open_model(cut)


@pytest.mark.parametrize(
    ("problem", "words"),
    [
        (ModelProblem.TRUNCATED, "файл обрывается"),
        (ModelProblem.UNKNOWN_SCHEMA, "не знает версию формата IFC9"),
        (ModelProblem.DAMAGED, "файл повреждён или это не IFC"),
        (ModelProblem.EMPTY, "нет ни одного элемента здания"),
    ],
)
def test_a_model_that_does_not_open_is_named_and_nothing_is_said_about_its_elements(
    tmp_path: Path, problem: ModelProblem, words: str
) -> None:
    broken = _broken(tmp_path, problem)
    assert IfcModelReadingProbe().probe(broken).problem is problem

    task = docx_file(tmp_path / "ТЗ.docx", ["Помещение 101 должно иметь площадь не менее 18 м2."])
    report = check_package(ifc=broken, technical_spec=task)

    [message] = messages_of(report, RULE_MODEL_UNREAD)
    assert "«Корпус 2.ifc»" in message and words in message
    assert report.summary.passed is False
    assert not [issue for issue in report.issues if "No elements found" in issue.message]


def test_a_readable_model_gives_no_finding_about_itself(tmp_path: Path) -> None:
    house = _house(tmp_path)
    assert IfcModelReadingProbe().probe(house).problem is None
    table = xlsx_file(
        tmp_path / "Экспликация.xlsx",
        [["Экспликация помещений"], ["№", "Наименование", "Площадь, м²"], ["101", "Зал", 20.0]],
    )
    report = check_package(ifc=house, technical_spec=table)
    assert not [issue for issue in report.issues if issue.rule_id.startswith("AEROBIM-PACKAGE-")]
    assert report.summary.passed is True


def test_a_model_alone_asks_for_something_to_compare_with(tmp_path: Path) -> None:
    report = check_package(ifc=_house(tmp_path))
    [message] = messages_of(report, RULE_ONLY_MODEL)
    assert "сверить её не с чем" in message
    assert report.summary.passed is False


def test_requirements_without_a_model_are_unchecked_not_passed(tmp_path: Path) -> None:
    task = docx_file(tmp_path / "ТЗ.docx", ["Помещение 101 должно иметь площадь не менее 18 м2."])
    report = check_package(ifc=None, technical_spec=task)
    [message] = messages_of(report, RULE_NO_MODEL)
    assert "требований: 1" in message
    assert report.summary.passed is False


def test_a_table_without_a_model_is_unchecked_not_passed(tmp_path: Path) -> None:
    table = xlsx_file(
        tmp_path / "Экспликация.xlsx",
        [["Экспликация помещений"], ["№", "Наименование", "Площадь, м²"], ["101", "Зал", 20.0]],
    )
    report = check_package(ifc=None, technical_spec=table)
    [message] = messages_of(report, RULE_NO_MODEL)
    assert "строк таблиц: 1" in message
    assert report.summary.passed is False


def test_nothing_is_added_to_a_package_that_has_both_sides() -> None:
    assert composition_issues(PackageComposition(has_model=True, has_sheets=True)) == ()
    assert composition_issues(PackageComposition(has_model=True, requirements=1)) == ()
    assert PackageComposition(has_model=False).empty
