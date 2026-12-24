"""Папка с файлами даёт отчёт, а в учебном доме находится ровно то, что в него подбросили."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from html import unescape
from pathlib import Path

import pytest
from customer_files import Item, docx_file, model_file, xlsx_file

from aerobim.domain.models import ValidationReport
from aerobim.presentation.http.report_front import FrontPage, front_page
from aerobim.tools import demo_package
from aerobim.tools.check_folder import (
    Folder,
    FolderError,
    check,
    describe,
    main,
    read_folder,
    report_data,
)

ROOT = Path(__file__).resolve().parents[2]
PACKAGES = ROOT / "samples" / "packages"
PLANTED = json.loads((PACKAGES / "house-with-errors.json").read_text(encoding="utf-8"))
ANSWERS = {row["answer"] for row in PLANTED["planted"]}


def _page(folder: Folder, report: ValidationReport) -> FrontPage:
    return front_page(report_data(report, folder))


@pytest.fixture(scope="module")
def with_errors() -> tuple[Folder, ValidationReport]:
    folder = read_folder(PACKAGES / "house-with-errors")
    return folder, check(folder)


def test_every_planted_error_is_named_and_nothing_else(
    with_errors: tuple[Folder, ValidationReport],
) -> None:
    page = _page(*with_errors)
    assert {row.essence for row in page.rows} == ANSWERS
    assert len(page.rows) == len(ANSWERS)
    assert page.verdict == "Не пройдено"
    assert all(row.basis and row.guid for row in page.rows)
    asked = " ".join(page.for_a_person)
    assert PLANTED["left_for_a_person"] in asked
    assert "графику чертежа программа не проверяет" in asked


def test_the_correct_house_has_no_mismatch_and_still_asks_for_a_person() -> None:
    folder = read_folder(PACKAGES / "house-correct")
    page = _page(folder, check(folder))
    assert page.rows == ()
    assert (page.verdict, page.css_class) == ("Нужен взгляд эксперта", "review-required")
    assert page.lead.startswith("Расхождений не найдено")
    assert len(page.compared) == 5
    assert all("расходится 0" in line or "нарушено 0" in line for line in page.compared)


@pytest.mark.parametrize("house", demo_package.HOUSES, ids=lambda house: house.folder)
def test_committed_files_come_from_the_builder(house: demo_package.House, tmp_path: Path) -> None:
    from openpyxl import load_workbook

    fresh, committed = demo_package.build(house, tmp_path / "house"), PACKAGES / house.folder
    names = sorted(path.name for path in fresh.iterdir())
    assert names == sorted(path.name for path in committed.iterdir())
    for name in names:
        if name.endswith(".xlsx"):
            one, two = (
                [[cell.value for cell in row] for row in load_workbook(folder / name).active]
                for folder in (fresh, committed)
            )
            assert one == two, name
        elif name.endswith((".ifc", ".pdf")):
            assert (fresh / name).read_bytes() == (committed / name).read_bytes(), name


def test_the_ready_report_says_what_the_program_says_now(
    with_errors: tuple[Folder, ValidationReport],
) -> None:
    text = (ROOT / "docs" / "demo" / "house-with-errors.html").read_text(encoding="utf-8")
    first_page = text.partition('<details id="technical">')[0]
    named = re.findall(r"<td><b>(.*?)</b>", first_page)
    assert [unescape(name) for name in named] == [row.essence for row in _page(*with_errors).rows]
    assert "<script" not in text


def test_the_demo_command_compares_the_answer_with_the_planted_list(tmp_path: Path) -> None:
    answers = [demo_package.check_house(house, tmp_path) for house in demo_package.HOUSES]
    assert all(answer.is_right for answer in answers)
    assert "Подброшено ошибок: 7, названо: 7." in str(answers[0])
    assert "Подброшено" not in str(answers[1])
    assert all(answer.report.is_file() for answer in answers)
    silent = replace(answers[0], named=answers[0].named[:-1])
    noisy = replace(answers[1], named=("лишнее",))
    assert not silent.is_right and "названо: 6" in str(silent)
    assert not noisy.is_right and "Лишних расхождений: 1" in str(noisy)


def test_files_find_their_place_by_kind_and_name(tmp_path: Path) -> None:
    inner = tmp_path / "Листы"
    inner.mkdir()
    for name in (
        "Дом.ifc",
        "Правила.ids",
        "Лист АР-1.pdf",
        "ТЗ на проект.pdf",
        "Ведомость.xlsx",
        "Заметки.txt",
        "Скан.png",
        "План.dwg",
        "Письмо.doc",
        "Песня.mp3",
        "~$Ведомость.xlsx",
        ".скрытый.txt",
    ):
        (tmp_path / name).touch()
    (inner / "Лист АР-2.pdf").touch()
    folder = read_folder(tmp_path)
    assert folder.model is not None and folder.model.name == "Дом.ifc"
    assert folder.rules is not None and folder.rules.name == "Правила.ids"
    assert {path.name for path in folder.sheets} == {"Лист АР-1.pdf", "Лист АР-2.pdf", "Скан.png"}
    assert {path.name for path in folder.documents} == {
        "ТЗ на проект.pdf",
        "Ведомость.xlsx",
        "Заметки.txt",
    }
    assert dict(folder.skipped) == {
        "План.dwg": "сохраните чертёж как PDF",
        "Письмо.doc": "сохраните как .docx",
        "Песня.mp3": "такой файл программа не читает",
    }


def test_a_folder_that_cannot_be_checked_says_why(tmp_path: Path) -> None:
    with pytest.raises(FolderError, match="Папки .* нет"):
        read_folder(tmp_path / "нет такой")
    with pytest.raises(FolderError, match="нет файлов, которые программа умеет читать"):
        read_folder(tmp_path)
    (tmp_path / "А.ifc").touch()
    (tmp_path / "Б.ifc").touch()
    with pytest.raises(FolderError, match="несколько моделей IFC: «А.ifc», «Б.ifc»"):
        read_folder(tmp_path)


def test_the_command_writes_a_report_and_leaves_the_folder_as_it_was(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "Школа"
    folder.mkdir()
    model_file(folder / "Школа.ifc", [Item("IfcWall", "Стена", "СТ-1", width=200)])
    xlsx_file(folder / "Ведомость стен.xlsx", [["Марка", "Толщина, мм"], ["СТ-1", 250]])
    docx_file(folder / "Письмо.docx", ["Добрый день! Высылаем файлы."])
    (folder / "План.dwg").touch()
    before = {path.name: path.read_bytes() for path in folder.iterdir()}

    assert main([str(folder), "--pdf", "--strict"]) == 1
    said = capsys.readouterr().out
    assert "Не пройдено. Расхождений: 1, из них ошибок: 1." in said
    assert "Стена СТ-1: в документе «Ведомость стен.xlsx» толщина 250 мм, в модели 200 мм" in said
    assert "План.dwg: сохраните чертёж как PDF" in said
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == before

    page = (tmp_path / "Школа. Отчёт AeroBIM.html").read_text(encoding="utf-8")
    assert "Комплект: Школа" in page
    assert str(tmp_path) not in page
    assert (tmp_path / "Школа. Отчёт AeroBIM.pdf").read_bytes().startswith(b"%PDF")

    assert main([str(folder), "--out", str(tmp_path / "отчёт.html")]) == 0
    assert (tmp_path / "отчёт.html").is_file()
    capsys.readouterr()
    assert main([str(tmp_path / "нет такой")]) == 2
    assert "нет" in capsys.readouterr().err


def test_short_answer_lists_what_is_left_for_a_person(
    with_errors: tuple[Folder, ValidationReport],
) -> None:
    folder, report = with_errors
    said = describe(report, folder)
    assert said.startswith("Не пройдено. Расхождений: 7")
    assert "Посмотрите сами:" in said
    assert "Не прочитано:" not in said
