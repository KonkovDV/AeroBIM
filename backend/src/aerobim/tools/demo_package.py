"""Учебный дом для показа: один и тот же комплект с подброшенными ошибками и без них.

В комплекте шесть обычных файлов: модель IFC, лист PDF с планом, ведомость стен и экспликация
помещений в Excel, спецификация дверей и окон и техническое задание в Word. В первом варианте
семь мест, где файлы расходятся. Во втором те же файлы согласованы.

    python -m aerobim.tools.demo_package             # проверить оба дома и сверить с ответами
    python -m aerobim.tools.demo_package --build     # собрать файлы и отчёты docs/demo заново
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any

from aerobim.presentation.http.report_front import front_page
from aerobim.tools.check_folder import check, read_folder, report_data, show, write_reports
from aerobim.tools.package_files import Item, docx_file, model_file, xlsx_file

PACKAGES = Path("samples") / "packages"
REPORTS = Path("docs") / "demo"
ROOT = Path(__file__).resolve().parents[4]
MODEL, SHEET = "Модель дома.ifc", "Лист АР-5.pdf"
WALLS, ROOMS = "Ведомость стен.xlsx", "Экспликация помещений.xlsx"
OPENINGS, BRIEF = "Спецификация дверей и окон.docx", "Техническое задание.docx"
SHEET_ID = "АР-5"


@dataclass(frozen=True)
class House:
    """Числа, которые в двух вариантах комплекта различаются."""

    folder: str
    title: str
    bearing_wall_in_documents: int
    """Толщина стены СТ-1 на листе и в ведомости. В модели всегда 200 мм."""
    room_102_in_list: float
    doors_in_specification: int
    narrow_door: float
    fire_rating: str
    outer_wall_transmittance: float
    unclear_clause: str = ""


WITH_ERRORS = House(
    folder="house-with-errors",
    title="Учебный дом с подброшенными ошибками",
    bearing_wall_in_documents=250,
    room_102_in_list=19.54,
    doors_in_specification=4,
    narrow_door=800.0,
    fire_rating="REI 60",
    outer_wall_transmittance=0.4,
    unclear_clause="Ширина дверей на путях эвакуации в свету не менее 1,2 м.",
)
CORRECT = House(
    folder="house-correct",
    title="Учебный дом без расхождений",
    bearing_wall_in_documents=200,
    room_102_in_list=17.54,
    doors_in_specification=3,
    narrow_door=900.0,
    fire_rating="REI 90",
    outer_wall_transmittance=0.29,
)
HOUSES = (WITH_ERRORS, CORRECT)

# Стены на плане: марка, толщина, x, y, длина и ширина в миллиметрах.
_WALLS = (
    ("НС-1", 400, 0, 0, 12000, 400),
    ("НС-1", 400, 0, 8600, 12000, 400),
    ("НС-1", 400, 0, 400, 400, 8200),
    ("НС-1", 400, 11600, 400, 400, 8200),
    ("СТ-1", 200, 400, 3600, 11200, 200),
    ("СТ-2", 200, 400, 5200, 11200, 200),
    ("ПГ-1", 120, 6000, 400, 120, 3200),
    ("ПГ-1", 120, 6000, 5400, 120, 3200),
)
_ROOMS = (
    ("101", "Кабинет", 17.92, 400, 400, 5600, 3200),
    ("102", "Переговорная", 17.54, 6120, 400, 5480, 3200),
    ("103", "Кабинет", 17.92, 400, 5400, 5600, 3200),
    ("104", "Архив", 17.54, 6120, 5400, 5480, 3200),
    ("105", "Коридор", 15.68, 400, 3800, 11200, 1400),
)
# Двери: марка, ширина, x, y вдоль стены. ДГ-2 стоит в архиве, ДН-1 в торце коридора.
_DOORS = (("ДГ-1", 900, 3000, 3600), ("ДГ-1", 900, 8400, 3600), ("ДГ-1", 900, 3000, 5200))
_WINDOWS = ((2400, 0), (8100, 0), (2400, 8600), (8100, 8600))
_HEIGHT = 3000


def _model_items(house: House) -> list[Item]:
    items: list[Item] = []
    for number, (mark, width, x, y, length, depth) in enumerate(_WALLS, start=1):
        outer, partition = mark == "НС-1", mark == "ПГ-1"
        shown: dict[str, object] = {"IsExternal": outer, "LoadBearing": not partition}
        if outer:
            shown["ThermalTransmittance"] = house.outer_wall_transmittance
        if not partition:
            shown["FireRating"] = house.fire_rating if mark == "СТ-2" else "REI 90"
        items.append(
            Item(
                "IfcWall",
                f"Стена {number}",
                mark,
                width=width,
                properties={"Pset_WallCommon": shown},
                box=(x, y, 0, length, depth, _HEIGHT),
            )
        )
    for room, name, area, x, y, length, depth in _ROOMS:
        items.append(
            Item(
                "IfcSpace",
                room,
                area=area,
                attributes={"LongName": name},
                box=(x, y, 0, length, depth, _HEIGHT - 200),
            )
        )
    for mark, width, x, y in _DOORS:
        items.append(_opening("IfcDoor", mark, width, 2100, (x, y - 20, 0, width, 240, 2100)))
    narrow = house.narrow_door
    items.append(_opening("IfcDoor", "ДГ-2", narrow, 2100, (8400, 5180, 0, narrow, 240, 2100)))
    items.append(_opening("IfcDoor", "ДН-1", 1000, 2100, (-20, 4000, 0, 440, 1000, 2100)))
    for x, y in _WINDOWS:
        items.append(_opening("IfcWindow", "ОК-1", 1500, 1500, (x, y - 20, 900, 1500, 440, 1500)))
    return items


def _opening(
    ifc_class: str,
    mark: str,
    width: float,
    height: float,
    box: tuple[float, float, float, float, float, float],
) -> Item:
    size = {"OverallWidth": float(width), "OverallHeight": float(height)}
    return Item(ifc_class, mark, mark, attributes=size, box=box)


def _brief(house: House) -> list[str]:
    clauses = [
        "Предел огнестойкости несущих стен не менее REI 90.",
        "Сопротивление теплопередаче наружных стен не менее 3,2 м²·°С/Вт.",
        "Ширина дверей не менее 900 мм.",
        "Площадь кабинетов не менее 16 м².",
        *([house.unclear_clause] if house.unclear_clause else []),
    ]
    return [
        "Техническое задание",
        "Учебный комплект. Объект, помещения и все числа придуманы.",
        *(f"{number}. {clause}" for number, clause in enumerate(clauses, start=1)),
    ]


def build(house: House, folder: Path) -> Path:
    """Записать шесть файлов комплекта в папку."""

    folder.mkdir(parents=True, exist_ok=True)
    wall = house.bearing_wall_in_documents
    model_file(folder / MODEL, _model_items(house), project_name="Учебный дом", stable=True)
    _plan_sheet(folder / SHEET, house)
    xlsx_file(
        folder / WALLS,
        [
            ["Ведомость стен и перегородок"],
            ["Марка", "Толщина, мм", "Материал"],
            ["НС-1", 400, "Кирпич с утеплителем"],
            ["СТ-1", wall, "Железобетон"],
            ["СТ-2", 200, "Железобетон"],
            ["ПГ-1", 120, "Кирпич"],
        ],
        title="Стены",
    )
    areas = {number: area for number, _name, area, *_place in _ROOMS}
    areas["102"] = house.room_102_in_list
    xlsx_file(
        folder / ROOMS,
        [
            ["Экспликация помещений"],
            ["Номер помещения", "Наименование", "Площадь, м²"],
            *([number, name, areas[number]] for number, name, *_rest in _ROOMS),
        ],
        title="Помещения",
    )
    docx_file(
        folder / OPENINGS,
        [
            "Спецификация заполнения дверных и оконных проёмов",
            [
                ["Поз.", "Наименование", "Кол.", "Примечание"],
                ["ДГ-1", "Дверь внутренняя 900×2100", house.doors_in_specification, ""],
                ["ДГ-2", f"Дверь внутренняя {house.narrow_door:.0f}×2100", 1, "Архив"],
                ["ДН-1", "Дверь наружная 1000×2100", 1, ""],
                ["ОК-1", "Окно 1500×1500", len(_WINDOWS), ""],
            ],
        ],
    )
    docx_file(folder / BRIEF, _brief(house))
    return folder


# --- Лист с планом -------------------------------------------------------------------------


def _plan_sheet(path: Path, house: House) -> None:
    """План 1:50 на листе А3: стены с марками, двери, окна, помещения, размеры и штамп."""

    from reportlab.lib.pagesizes import A3, landscape
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen.canvas import Canvas

    from aerobim.presentation.http.report_pdf import _FONT_PATH

    pdfmetrics.registerFont(TTFont("Sheet", str(_FONT_PATH)))
    canvas = Canvas(str(path), pagesize=landscape(A3), invariant=1)
    canvas.setTitle(f"{SHEET_ID}. План этажа")
    left, bottom, scale = 72 * mm, 90 * mm, mm / 50

    def at(x: float, y: float) -> tuple[float, float]:
        return left + x * scale, bottom + y * scale

    def text(x: float, y: float, words: str, size: float = 9, *, middle: bool = True) -> None:
        canvas.setFont("Sheet", size)
        draw = canvas.drawCentredString if middle else canvas.drawString
        draw(x, y, words)

    canvas.setLineWidth(1.4)
    canvas.rect(20 * mm, 5 * mm, 395 * mm, 287 * mm)
    text(192 * mm, 280 * mm, "План этажа на отм. 0,000", 13)
    for _mark, _width, x, y, length, depth in _WALLS:
        canvas.setLineWidth(1)
        canvas.setFillGray(0.82)
        canvas.rect(*at(x, y), length * scale, depth * scale, fill=1)
    _draw_openings(canvas, at, scale, house)
    canvas.setFillGray(0)
    for number, name, _area, x, y, length, depth in _ROOMS:
        cx, cy = at(x + length / 2, y + depth / 2)
        shift = 70 * mm if number == "105" else 0
        canvas.setLineWidth(0.7)
        canvas.circle(cx + shift, cy + 1 * mm, 5 * mm)
        text(cx + shift, cy, number, 9)
        text(cx + shift + (24 * mm if number == "105" else 0), cy - (0 if shift else 9 * mm), name)
    # Выноски: марка и толщина стены стоят рядом, как на обычном листе.
    notes = (
        ("НС-1 t=400", 11800, 7000, 12500, 7500),
        (f"СТ-1 t={house.bearing_wall_in_documents}", 5200, 3700, 4500, 2700),
        ("СТ-2 t=200", 9700, 5300, 10100, 6300),
        ("ПГ-1 t=120", 6060, 1700, 6700, 1200),
    )
    for words, x1, y1, x2, y2 in notes:
        canvas.setLineWidth(0.6)
        canvas.line(*at(x1, y1), *at(x2, y2))
        nx, ny = at(x2, y2)
        canvas.line(nx, ny, nx + 24 * mm, ny)
        text(nx + 1 * mm, ny + 1.2 * mm, words, 10, middle=False)
    _axes(canvas, text, at, mm)
    _stamp(canvas, text, mm)
    canvas.showPage()
    canvas.save()


def _draw_openings(canvas: Any, at: Any, scale: float, house: House) -> None:
    canvas.setFillGray(1)
    canvas.setLineWidth(0.7)
    doors = [*_DOORS, ("ДГ-2", house.narrow_door, 8400, 5200)]
    for _mark, width, x, y in doors:
        canvas.rect(*at(x, y - 5), width * scale, 210 * scale, fill=1, stroke=0)
        up = y > 4400
        hinge = at(x, y + (200 if up else 0))
        reach = width * scale
        canvas.line(*hinge, hinge[0], hinge[1] + (reach if up else -reach))
        box = (hinge[0] - reach, hinge[1] - reach, hinge[0] + reach, hinge[1] + reach)
        canvas.arc(*box, startAng=0 if up else 270, extent=90)
    canvas.rect(*at(-5, 4000), 410 * scale, 1000 * scale, fill=1, stroke=0)
    canvas.line(*at(400, 4000), *at(1400, 4000))
    for x, y in _WINDOWS:
        canvas.rect(*at(x, y), 1500 * scale, 400 * scale, fill=1)
        canvas.line(*at(x, y + 200), *at(x + 1500, y + 200))


def _axes(canvas: Any, text: Any, at: Any, mm: float) -> None:
    """Оси здания в кружках и размеры между ними."""

    along, across = (("1", 200), ("2", 6060), ("3", 11800)), (("А", 200), ("Г", 8800))
    canvas.setLineWidth(0.5)
    for name, x in along:
        cx, cy = at(x, -1150)
        canvas.line(*at(x, 0), cx, cy + 4 * mm)
        canvas.circle(cx, cy, 4 * mm)
        text(cx, cy - 3, name, 10)
    for name, y in across:
        cx, cy = at(-1100, y)
        canvas.line(cx + 4 * mm, cy, *at(0, y))
        canvas.circle(cx, cy, 4 * mm)
        text(cx, cy - 3, name, 10)
    for (_one, start), (_two, end) in pairwise(along):
        _dimension(canvas, text, at(start, -600), at(end, -600), str(end - start))


def _dimension(canvas: Any, text: Any, start: Any, end: Any, words: str) -> None:
    canvas.setLineWidth(0.5)
    canvas.line(*start, *end)
    for x, y in (start, end):
        canvas.line(x - 4, y - 4, x + 4, y + 4)
    text((start[0] + end[0]) / 2, start[1] + 4, words, 9)


def _stamp(canvas: Any, text: Any, mm: float) -> None:
    """Основная надпись в правом нижнем углу листа."""

    x, y, width, height = 230 * mm, 5 * mm, 185 * mm, 55 * mm
    canvas.setLineWidth(1.4)
    canvas.rect(x, y, width, height)
    canvas.setLineWidth(0.7)
    for shift in (15, 30, 40):
        canvas.line(x + 65 * mm, y + shift * mm, x + width, y + shift * mm)
    canvas.line(x + 65 * mm, y, x + 65 * mm, y + height)
    canvas.line(x + 135 * mm, y, x + 135 * mm, y + 30 * mm)
    for row, duty in enumerate(("Утв.", "Н. контр.", "Пров.", "Разраб.")):
        canvas.line(x, y + (row + 1) * 5 * mm, x + 65 * mm, y + (row + 1) * 5 * mm)
        text(x + 1.5 * mm, y + row * 5 * mm + 1.4 * mm, duty, 7, middle=False)
    for column in (17, 40, 55):
        canvas.line(x + column * mm, y, x + column * mm, y + 20 * mm)
    text(x + 125 * mm, y + 45 * mm, "Учебный комплект", 12)
    text(x + 125 * mm, y + 33 * mm, "Учебный дом, все числа придуманы", 9)
    text(x + 100 * mm, y + 20 * mm, "Архитектурные решения", 9)
    text(x + 100 * mm, y + 6 * mm, "План этажа. М 1:50", 9)
    text(x + 160 * mm, y + 20 * mm, "Стадия Р", 9)
    text(x + 160 * mm, y + 6 * mm, f"Лист {SHEET_ID}", 11)


# --- Проверка и отчёты ---------------------------------------------------------------------


@dataclass(frozen=True)
class Answer:
    house: House
    report: Path
    planted: frozenset[str]
    """Что подброшено: список составлен вручную и лежит рядом с комплектом."""
    named: tuple[str, ...]

    @property
    def is_right(self) -> bool:
        return len(self.named) == len(self.planted) and set(self.named) == self.planted

    def __str__(self) -> str:
        found = len(self.planted & set(self.named))
        extra = len(self.named) - found
        lines = [f"{self.house.title}. Файлы: {PACKAGES / self.house.folder}"]
        if self.planted:
            lines.append(f"  Подброшено ошибок: {len(self.planted)}, названо: {found}.")
        lines += [f"  {number}. {name}" for number, name in enumerate(self.named, start=1)]
        lines.append(f"  Лишних расхождений: {extra}.")
        lines.append(f"  Отчёт: {self.report}")
        return "\n".join(lines)


def check_house(house: House, reports: Path, packages: Path | None = None) -> Answer:
    packages = packages or ROOT / PACKAGES
    folder = read_folder(packages / house.folder)
    result = check(folder, name=house.title)
    answers = packages / f"{house.folder}.json"
    planted = json.loads(answers.read_text(encoding="utf-8"))["planted"] if answers.exists() else ()
    return Answer(
        house=house,
        report=write_reports(result, folder, reports / f"{house.folder}.html")[0],
        planted=frozenset(row["answer"] for row in planted),
        named=tuple(row.essence for row in front_page(report_data(result, folder)).rows),
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Учебный дом: проверка и сборка файлов.")
    parser.add_argument("--build", action="store_true", help="собрать файлы и отчёты заново")
    parser.add_argument("--open", action="store_true", help="открыть отчёт в браузере")
    args = parser.parse_args(argv)
    if args.build:
        for house in HOUSES:
            build(house, ROOT / PACKAGES / house.folder)
    reports = ROOT / (REPORTS if args.build else Path("artifacts") / "demo")
    answers = [check_house(house, reports) for house in HOUSES]
    sys.stdout.write("\n".join(map(str, answers)) + "\n")
    if args.open:
        show(answers[0].report)
    return 0 if all(answer.is_right for answer in answers) else 1


if __name__ == "__main__":
    raise SystemExit(main())
