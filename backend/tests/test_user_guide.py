"""Примеры из инструкции обязаны работать: программа читает их так, как там написано."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from aerobim.domain.document_cells import TextCell
from aerobim.domain.mark_callouts import scan_callouts
from aerobim.domain.mark_tables import TableQuantity, scan_tables
from aerobim.domain.requirement_clauses import read_clauses

GUIDE = (Path(__file__).resolve().parents[2] / "docs" / "user-guide.md").read_text("utf-8")


def _section(title: str) -> str:
    return GUIDE.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0]


def _table(title: str) -> dict[str, list[str]]:
    rows = [line.strip("| ").split("|") for line in _section(title).splitlines() if "|" in line]
    return {name.strip(): re.findall(r"«([^»]+)»", rest) for name, rest in rows[2:]}


REQUIREMENTS = [
    (name, phrase) for name, all_ in _table("Как писать требования").items() for phrase in all_
]
HEADERS = _table("Как назвать столбцы в таблицах")
QUANTITIES = {
    "Толщина": (TableQuantity.THICKNESS, "250", 0.25),
    "Площадь": (TableQuantity.AREA, "17,54", 17.54),
    "Количество": (TableQuantity.COUNT, "3", 3),
}


@pytest.mark.parametrize(("name", "phrase"), REQUIREMENTS)
def test_every_example_of_a_requirement_is_understood(name: str, phrase: str) -> None:
    clauses = read_clauses(phrase).clauses
    assert len(clauses) == 1, phrase
    quantity = {
        "Толщина": {"thickness"},
        "Площадь": {"area"},
        "Высота": {"height"},
        "Ширина": {"width"},
        "Огнестойкость": {"fire-rating"},
        "Класс бетона": {"concrete"},
        "Теплозащита": {"thermal", "transmittance"},
    }[name]
    assert clauses[0].quantity.value in quantity


def _facts(mark_header: str, value_header: str, mark: str, value: str, title: str) -> list[float]:
    rows = [(title, ""), (mark_header, value_header), (mark, value)]
    cells = [
        TextCell(text=text, block="Лист1", row=row, left=column, right=column + 1, place="")
        for row, line in enumerate(rows)
        for column, text in enumerate(line)
        if text
    ]
    return [fact.value for fact in scan_tables(cells, document="Файл.xlsx").facts]


@pytest.mark.parametrize("header", HEADERS["Марка"])
def test_every_header_of_the_mark_column_is_understood(header: str) -> None:
    assert _facts(header, "Толщина, мм", "СТ-1", "250", "Ведомость стен") == [0.25]


@pytest.mark.parametrize("header", HEADERS["Номер помещения"])
def test_every_header_of_the_room_column_is_understood(header: str) -> None:
    assert _facts(header, "Площадь, м²", "102", "17,54", "Экспликация помещений") == [17.54]


@pytest.mark.parametrize(
    ("name", "header"), [(name, header) for name in QUANTITIES for header in HEADERS[name]]
)
def test_every_header_of_a_value_column_is_understood(name: str, header: str) -> None:
    title = {
        "Толщина": "Ведомость стен",
        "Площадь": "Экспликация помещений",
        "Количество": "Спецификация дверей",
    }[name]
    _quantity, written, value = QUANTITIES[name]
    mark = {"Толщина": "СТ-1", "Площадь": "102", "Количество": "ДГ-1"}[name]
    column = "Номер помещения" if name == "Площадь" else "Марка"
    assert _facts(column, header, mark, written, title) == [value]


def test_every_example_of_a_callout_is_understood() -> None:
    line = next(line for line in GUIDE.splitlines() if line.startswith("На листе понятны выноски"))
    examples = re.findall(r"«([^»]+)»", line)
    assert len(examples) == 3
    for example in examples:
        cell = TextCell(text=example, block="p1", row=0, left=0, right=1, place="")
        facts = scan_callouts([cell], document="Лист АР-5.pdf")
        assert [fact.value for fact in facts] == [0.25], example
