"""A page of a PDF as rows and cells, however its text is stored."""

from __future__ import annotations

from pathlib import Path

import pytest
from customer_files import pdf_file, pdf_table

from aerobim.domain.mark_tables import scan_tables
from aerobim.domain.page_text_layout import PageChar, Rulings, rows_of_text
from aerobim.infrastructure.adapters.pdf_text_reader import IsolatedPdfTextReader


def _chars(text: str, left: float, top: float, *, spaced: bool = False) -> list[PageChar]:
    """Letters five points wide and ten points high."""

    chars: list[PageChar] = []
    space = spaced
    for letter in text:
        if letter == " ":
            space, left = True, left + 3
            continue
        chars.append(PageChar(letter, left, top, left + 5, top + 10, spaced=space))
        space, left = False, left + 5
    return chars


def _texts(chars: list[PageChar], rulings: Rulings | None = None) -> list[list[str]]:
    return [[cell.text for cell in row] for row in rows_of_text(chars, rulings or Rulings())]


def test_wide_gap_separates_cells_and_a_word_space_does_not() -> None:
    assert _texts(_chars("Стена наружная", 0, 0) + _chars("250", 100, 0)) == [
        ["Стена наружная", "250"]
    ]


def test_drawn_line_separates_cells_that_stand_close() -> None:
    chars = _chars("1 СТ-1", 0, 0)

    assert _texts(chars) == [["1 СТ-1"]]
    assert _texts(chars, Rulings([(6.5, -5, 15)])) == [["1", "СТ-1"]]


def test_line_through_a_word_does_not_break_it() -> None:
    assert _texts(_chars("Стена", 0, 0), Rulings([(10, -5, 15)])) == [["Стена"]]


def test_order_of_storage_does_not_matter() -> None:
    lower, upper = _chars("СТ-2", 0, 30), _chars("СТ-1", 0, 0)

    assert _texts(lower + _chars("120", 60, 30) + _chars("250", 60, 0) + upper) == [
        ["СТ-1", "250"],
        ["СТ-2", "120"],
    ]


def test_text_printed_twice_is_read_once() -> None:
    assert _texts(_chars("СТ-1", 0, 0) + _chars("СТ-1", 0.4, 0)) == [["СТ-1"]]


def test_turned_text_stays_out_of_the_lines() -> None:
    turned = [PageChar(letter, 40, 60 - 6 * i, 50, 66 - 6 * i) for i, letter in enumerate("Ось")]

    assert _texts(_chars("СТ-1", 0, 30) + turned) == [["СТ-1"], ["Ось"]]


@pytest.mark.parametrize("widths", [(60.0, 160.0, 90.0), (36.0, 120.0, 56.0)])
def test_table_of_a_real_pdf(tmp_path: Path, widths: tuple[float, ...]) -> None:
    path = pdf_table(
        tmp_path / "sheet.pdf",
        "Ведомость стен",
        [
            ["Марка", "Наименование", "Толщ., мм"],
            ["СТ-1", "Наружная", "250"],
            ["СТ-2", "Перегородка", "120"],
        ],
        widths=widths,
        more=[(300, 300, "СТ-1"), (400, 300, "1200"), (120, 280, "6000")],
    )

    (cells,) = IsolatedPdfTextReader().read_many([path])
    assert isinstance(cells, tuple)
    scan = scan_tables(cells, document=path.name)

    assert [(fact.mark, fact.value) for fact in scan.facts] == [("СТ-1", 0.25), ("СТ-2", 0.12)]
    assert scan.gaps == ()
    zone = scan.facts[0].zone
    assert zone is not None and zone.page_number == 1


def test_labels_of_the_drawing_below_a_table_are_not_its_rows(tmp_path: Path) -> None:
    path = pdf_table(
        tmp_path / "sheet.pdf",
        "Экспликация помещений",
        [["Номер", "Наименование", "Площадь, м2"], ["101", "Холл", "25,3"]],
        widths=(60.0, 160.0, 90.0),
        more=[(75, 400, "Б"), (300, 400, "3000"), (82, 380, "Д-1"), (299, 380, "Д-1")],
    )

    (cells,) = IsolatedPdfTextReader().read_many([path])
    assert isinstance(cells, tuple)
    scan = scan_tables(cells, document=path.name)

    assert [(fact.mark, fact.value) for fact in scan.facts] == [("101", 25.3)]
    assert scan.gaps == ()


def test_empty_page_gives_no_cells(tmp_path: Path) -> None:
    assert IsolatedPdfTextReader().read_many([pdf_file(tmp_path / "empty.pdf")]) == [()]
