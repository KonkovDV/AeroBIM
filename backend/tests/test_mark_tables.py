"""Schedules of different offices: which values are taken for which mark."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from aerobim.domain.document_cells import TextCell, cells_from_delimited_text, cells_from_text
from aerobim.domain.mark_callouts import scan_callouts
from aerobim.domain.mark_tables import ElementKind, TableScan, is_mark, mark_key, scan_tables


def _scan(
    rows: Sequence[Sequence[object]], *, sheet: str = "Лист1", document: str = "файл.xlsx"
) -> TableScan:
    cells = tuple(
        TextCell(
            text=str(value),
            block=f"sheet:{sheet}",
            row=row,
            left=float(column - 1),
            right=float(column),
            place=f"лист «{sheet}», ячейка {chr(64 + column)}{row}",
            column=column,
        )
        for row, values in enumerate(rows, start=1)
        for column, value in enumerate(values, start=1)
        if value not in (None, "")
    )
    return scan_tables(cells, document=document)


def _values(scan: TableScan) -> list[tuple[str, str, float]]:
    return [(fact.mark, fact.quantity.value, round(fact.value, 4)) for fact in scan.facts]


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        pytest.param(
            [
                ["Ведомость стен"],
                ["№ п/п", "Марка", "Толщина, мм", "Материал"],
                [1, "СТ-1", 250, "Кирпич"],
                [2, "СТ-2", "120", "ПГП"],
            ],
            [("СТ-1", "thickness", 0.25), ("СТ-2", "thickness", 0.12)],
            id="wall schedule",
        ),
        pytest.param(
            [["Марка", "Толщина", "Объём"], ["", "мм", "м3"], ["СТ-1", "250", "3,2"]],
            [("СТ-1", "thickness", 0.25)],
            id="unit in the second line of the header",
        ),
        pytest.param(
            [["Ведомость стен"], ["Марка", "Толщина"], ["ПГ-1/2", "0,12"], ["СТ-1, СТ-3", "0,25"]],
            [
                ("ПГ-1/2", "thickness", 0.12),
                ("СТ-1", "thickness", 0.25),
                ("СТ-3", "thickness", 0.25),
            ],
            id="metres and two marks in one cell",
        ),
        pytest.param(
            [
                ["Экспликация помещений"],
                ["Номер помещения", "Наименование", "Площадь, м2", "Кат."],
                ["1", "2", "3", "4"],
                ["101", "Кабинет", "25,3", "В4"],
                ["", "Итого", "25,3", ""],
            ],
            [("101", "area", 25.3)],
            id="room list with column numbers and a total",
        ),
        pytest.param(
            [
                ["Экспликация помещений"],
                ["№ пом.", "Имя", "Площадь", "№ пом.", "Имя", "Площадь"],
                ["101", "Холл", "25,3", "105", "Офис", "18,2"],
            ],
            [("101", "area", 25.3), ("105", "area", 18.2)],
            id="list folded in two halves",
        ),
        pytest.param(
            [
                ["Спецификация элементов заполнения дверных проемов"],
                ["Поз.", "Обозначение", "Наименование", "Кол.", "Масса"],
                ["Д-1", "ГОСТ 475-2016", "ДВ 21-9", "12", ""],
            ],
            [("Д-1", "count", 12.0)],
            id="door schedule",
        ),
        pytest.param(
            [
                ["Ведомость окон"],
                ["Марка", "Кол. на этаж", "", "Всего"],
                ["", "1", "2", ""],
                ["ОК-1", 4, 6, 10],
            ],
            [("ОК-1", "count", 10.0)],
            id="total over floors",
        ),
        pytest.param(
            [
                ["Состав стен"],
                ["Марка", "Материал", "Толщина, мм"],
                ["СТ-1", "Кирпич", 250],
                ["", "Утеплитель", 100],
                ["", "Штукатурка", 20],
                ["СТ-2", "ПГП", 80],
            ],
            [("СТ-1", "thickness", 0.37), ("СТ-2", "thickness", 0.08)],
            id="layers are added up",
        ),
        pytest.param(
            [
                ["Состав стен"],
                ["Тип стены", "Материал", "Толщина, мм"],
                ["СТ-1", "Кирпич", 250],
                ["", "Утеплитель", 100],
                ["", "Итого", 350],
            ],
            [("СТ-1", "thickness", 0.35)],
            id="total of the layers is not added twice",
        ),
        pytest.param(
            [
                ["Экспликация помещений"],
                ["Номер по плану", "Назначение", "Площадь, м2"],
                ["101", "Кабинет", "18,4"],
            ],
            [("101", "area", 18.4)],
            id="number on the plan is the number of a room",
        ),
        pytest.param(
            [["Помещение", "Площадь (м²)"], ["101", "18,42"]],
            [("101", "area", 18.42)],
            id="room and area alone",
        ),
        pytest.param(
            [["Обозначение стены", "Толщина (мм)"], ["СТ-1", 250]],
            [("СТ-1", "thickness", 0.25)],
            id="designation of a wall is its mark",
        ),
        pytest.param(
            [["Марка элемента", "Наименование", "b, мм"], ["СТ-1", "Стена", 250]],
            [("СТ-1", "thickness", 0.25)],
            id="thickness called b",
        ),
        pytest.param(
            [["Марка", "Наименование", "Число"], ["ДГ-1", "Дверь внутренняя", 4]],
            [("ДГ-1", "count", 4.0)],
            id="number of doors",
        ),
        pytest.param(
            [["Обозначение", "Наименование", "Итого, шт."], ["ОК-1", "Окно", 7]],
            [("ОК-1", "count", 7.0)],
            id="grand total of windows",
        ),
    ],
)
def test_values_are_taken(rows: list[list[object]], expected: list[tuple[str, str, float]]) -> None:
    scan = _scan(rows)

    assert _values(scan) == expected
    assert scan.gaps == ()


@pytest.mark.parametrize(
    "rows",
    [
        pytest.param(
            [
                ["Ведомость отделки помещений"],
                ["Номер помещения", "Стены", "Площадь, м2"],
                ["101", "Окраска", "54,2"],
            ],
            id="area of paint is not the area of a room",
        ),
        pytest.param(
            [
                ["Спецификация металлопроката"],
                ["Поз.", "Профиль", "Толщина, мм"],
                ["1", "Лист", 10],
            ],
            id="steel sheets",
        ),
        pytest.param(
            [["Ведомость стен"], ["Марка бетона", "Толщина, мм"], ["В25", 200]],
            id="grade of concrete",
        ),
        pytest.param(
            [
                ["Квартирография"],
                ["№ кв.", "Комнат", "Жилая площадь, м2", "Общая площадь, м2"],
                ["1", 2, "31,5", "58,4"],
            ],
            id="flats",
        ),
        pytest.param([["Марка", "Толщина"], ["1", "5"]], id="a bare number in an unnamed table"),
        pytest.param(
            [["Обозначение документа", "Толщина, мм"], ["ГОСТ 530-2012", 250]],
            id="designation of a document is not a mark",
        ),
    ],
)
def test_other_tables_are_left_alone(rows: list[list[object]]) -> None:
    assert _scan(rows) == TableScan()


def test_unreadable_value_is_named_and_not_guessed() -> None:
    scan = _scan(
        [
            ["Ведомость стен"],
            ["Марка", "Толщина, мм"],
            ["СТ-1", "250/300"],
            ["СТ-2", "По проекту"],
            ["СТ-3", "200"],
        ]
    )

    assert _values(scan) == [("СТ-3", "thickness", 0.2)]
    assert scan.gaps == (
        "В таблице («файл.xlsx», лист «Лист1») не прочитаны значения: "
        "СТ-1: «250/300»; СТ-2: «По проекту».",
    )


def test_subject_of_the_table_comes_from_the_nearest_title() -> None:
    walls = _scan([["Марка", "Толщина"], ["СТ-1", "250"]], sheet="Стены")
    windows = _scan([["Марка", "Кол."], ["ОК-1", "4"]], document="Окна.xlsx")

    assert [fact.kinds for fact in walls.facts] == [frozenset({ElementKind.WALL})]
    assert [fact.kinds for fact in windows.facts] == [frozenset({ElementKind.WINDOW})]


def test_paragraph_above_a_word_table_is_its_title() -> None:
    text = "\n".join(
        [
            "# provenance: paragraph:1",
            "Ведомость стен",
            "# provenance: table:1!R1C1",
            "Марка",
            "# provenance: table:1!R1C2",
            "Толщина, мм",
            "# provenance: table:1!R2C1",
            "СТ-1",
            "# provenance: table:1!R2C2",
            "250",
        ]
    )

    scan = scan_tables(cells_from_text(text), document="ved.docx")

    assert _values(scan) == [("СТ-1", "thickness", 0.25)]
    assert scan.facts[0].place == "таблица 1, строка 2, столбец 2"
    assert scan.facts[0].kinds == {ElementKind.WALL}


@pytest.mark.parametrize("delimiter", [";", "\t", ","])
def test_csv_is_a_table(delimiter: str) -> None:
    rows = [["Ведомость стен", ""], ["Марка", "Толщина"], ["СТ-1", "250"]]
    text = "\n".join(delimiter.join(row) for row in rows)

    scan = scan_tables(cells_from_delimited_text(text), document="ved.csv")

    assert _values(scan) == [("СТ-1", "thickness", 0.25)]
    assert scan.facts[0].place == "строка 3, столбец 2"


@pytest.mark.parametrize(
    "text", ["СТ-1", "Ст 1", "CT1", "СТ–1", "Стена СТ-1", "Стена СТ 1", "тип СТ-1"]
)
def test_spellings_of_one_mark_have_one_key(text: str) -> None:
    assert mark_key(text) == mark_key("СТ-1")


def test_different_marks_keep_different_keys() -> None:
    marks = ["СТ-1", "СТ-11", "СТ-1а", "СТ-1.2", "НС-1", "101", "1.01", "Стена 1"]

    assert len({mark_key(mark) for mark in marks}) == len(marks)


@pytest.mark.parametrize("text", ["СТ-1", "101", "1.02", "ДГ", "ПГ-1/2", "Стена СТ-1", "НСт-1а"])
def test_marks_are_recognised(text: str) -> None:
    assert is_mark(text)


@pytest.mark.parametrize(
    "text",
    [
        "Бетон В25",
        "1 этаж",
        "250 мм",
        "ГОСТ 475-2016",
        "Итого",
        "Лист 5",
        "Наружная стена",
        "900х2100",
    ],
)
def test_other_words_are_not_marks(text: str) -> None:
    assert not is_mark(text)


def _callouts(*texts: str) -> list[tuple[str, float, bool]]:
    cells = [TextCell(text, "page:1", row, 0.0, 1.0, "") for row, text in enumerate(texts)]
    return [(f.mark, f.value, f.assumed) for f in scan_callouts(cells, document="лист.pdf")]


@pytest.mark.parametrize(
    "text", ["СТ-1 t=250", "СТ-1 b=250", "СТ-1 δ = 250 мм", "Стена СТ-1 толщ. 250"]
)
def test_named_thickness_beside_a_mark(text: str) -> None:
    assert _callouts(text) == [("СТ-1", 0.25, False)]


@pytest.mark.parametrize(
    "text", ["СТ-1 250", "СТ-1, 250 мм", "СТ-1 (250)", "СТ-1 / 250", "Тип СТ-1: 250 мм"]
)
def test_bare_number_beside_a_mark_is_only_assumed(text: str) -> None:
    assert _callouts(text) == [("СТ-1", 0.25, True)]


def test_thick_brick_wall_is_not_lost() -> None:
    assert _callouts("СТ-1 толщ. 770 мм", "СТ-2 640") == [
        ("СТ-1", 0.77, False),
        ("СТ-2", 0.64, True),
    ]


@pytest.mark.parametrize(
    "text", ["ОК-1 900", "Д-1 12", "ГОСТ 475-2016", "СТ-1", "СП 54 13330", "В25 F150"]
)
def test_other_notes_are_not_a_thickness(text: str) -> None:
    assert _callouts(text) == []
