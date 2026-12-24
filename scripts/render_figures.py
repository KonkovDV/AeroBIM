#!/usr/bin/env python3
"""Рисунки для README и документов: светлый и тёмный вариант.

    backend/.venv/bin/python scripts/render_figures.py

Числа берутся из учебного дома и из файла замера, руками их здесь нет. Тест
backend/tests/test_figures.py рисует всё заново и сравнивает с docs/figures.
"""

from __future__ import annotations

import html
import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from aerobim.domain.study_design import wilson_interval  # noqa: E402

OUT = ROOT / "docs" / "figures"
HOUSE = ROOT / "samples" / "packages" / "house-with-errors"
MEASURED = ROOT / "docs" / "evidence" / "planted-errors.json"
FONT = "'Segoe UI', 'Helvetica Neue', Arial, 'Liberation Sans', sans-serif"
THEMES = {
    "light": {
        "card": "#ffffff",
        "ink": "#191919",
        "soft": "#666666",
        "grid": "#e7e7e7",
        "axis": "#c2c2c2",
        "wall": "#e9edf2",
        "alarm": "#c92f30",
        "mark": "#fdecec",
        "first": "#257de0",
        "after": "#f47230",
    },
    "dark": {
        "card": "#191919",
        "ink": "#efefef",
        "soft": "#9c9c9c",
        "grid": "#303030",
        "axis": "#474747",
        "wall": "#2b3036",
        "alarm": "#eb6263",
        "mark": "#3a2224",
        "first": "#338ced",
        "after": "#e76624",
    },
}
Theme = dict[str, str]


def _text(x: float, y: float, words: str, color: str, *, size: int = 15, more: str = "") -> str:
    return f'<text x="{x:g}" y="{y:g}" font-size="{size}" fill="{color}"{more}>{html.escape(words)}</text>'


def _line(x1: float, y1: float, x2: float, y2: float, color: str, width: float = 1) -> str:
    return (
        f'<line x1="{x1:g}" y1="{y1:g}" x2="{x2:g}" y2="{y2:g}" stroke="{color}" '
        f'stroke-width="{width:g}"/>'
    )


def _svg(width: int, height: int, title: str, body: list[str]) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" font-family="{FONT}">\n'
        f"<title>{html.escape(title)}</title>\n" + "\n".join(body) + "\n</svg>\n"
    )


def _card(x: float, width: float, height: float, name: str, theme: Theme) -> list[str]:
    return [
        f'<rect x="{x + 0.5:g}" y="0.5" width="{width - 1:g}" height="{height - 1:g}" rx="8" '
        f'fill="{theme["card"]}" stroke="{theme["axis"]}"/>',
        _text(x + 18, 28, name, theme["soft"], size=14),
    ]


def mismatch(theme: Theme) -> str:
    """Одна стена в модели и та же стена в ведомости."""

    planted = json.loads(HOUSE.with_suffix(".json").read_text(encoding="utf-8"))["planted"][0]
    found = re.search(r"Стена (\S+):.*толщина (\d+) мм, в модели (\d+) мм", planted["answer"])
    if found is None:
        raise SystemExit(f"не разобран ответ: {planted['answer']}")
    mark, written, drawn = found[1], int(found[2]), int(found[3])
    bold = ' font-weight="600"'
    middle, end = ' text-anchor="middle"', ' text-anchor="end"'

    body = _card(0, 330, 226, "Модель дома.ifc", theme)
    top, thick = 88.0, drawn * 0.36
    body.append(
        f'<rect x="18" y="{top:g}" width="188" height="{thick:g}" fill="{theme["wall"]}" '
        f'stroke="{theme["soft"]}" stroke-width="1.5"/>'
    )
    for step in range(8):
        x = 26 + step * 23
        body.append(_line(x, top + thick, min(x + 14, 206), top, theme["axis"]))
    body.append(_text(112, top - 14, mark, theme["ink"], more=middle + bold))
    for y in (top, top + thick):
        body.append(_line(210, y, 232, y, theme["soft"]))
        body.append(_line(221, y - 5, 231, y + 5, theme["soft"], 1.5))
    body.append(_line(226, top - 8, 226, top + thick + 8, theme["soft"]))
    body.append(_text(242, top + thick / 2 + 6, f"{drawn} мм", theme["ink"], size=17, more=bold))

    body += _card(430, 330, 226, planted["file"], theme)
    sheet = openpyxl.load_workbook(HOUSE / planted["file"], read_only=True).worksheets[0]
    rows = [row[:2] for row in sheet.iter_rows(values_only=True) if row[1] is not None]
    for number, (name, value) in enumerate(rows):
        y = 64 + number * 34
        hit = name == mark
        if hit:
            body.append(f'<rect x="440" y="{y - 22}" width="310" height="32" fill="{theme["mark"]}"/>')
        color = theme["soft"] if number == 0 else theme["alarm"] if hit else theme["ink"]
        weight = bold if hit else ""
        body.append(_text(456, y, str(name), color, more=weight))
        body.append(_text(734, y, str(value), color, more=end + weight))
        body.append(_line(440, y + 11, 750, y + 11, theme["grid"]))

    body.append(f'<circle cx="380" cy="113" r="25" fill="{theme["alarm"]}"/>')
    body.append(_text(380, 122, "≠", "#ffffff", size=28, more=middle + bold))
    answer = f"Стена {mark}: в ведомости {written} мм, в модели {drawn} мм"
    body.append(_text(380, 262, answer, theme["alarm"], size=18, more=middle + bold))
    return _svg(760, 280, answer, body)


def planted_errors(theme: Theme) -> str:
    """Доля названных ошибок по видам: первый прогон и прогон после разбора промахов."""

    report = json.loads(MEASURED.read_text(encoding="utf-8"))
    first, after = report["held_out_first_run"], report["sets"]["held_out"]
    rows = [("Все виды", first["named"], after["named"])]
    rows += [
        (kind[:1].upper() + kind[1:], first["by_kind"][kind], after["by_kind"][kind])
        for kind in first["by_kind"]
    ]
    left, right, top, pitch = 236.0, 726.0, 74.0, 46.0

    def at(share: float) -> float:
        return left + (right - left) * share

    bottom = top + pitch * len(rows) - 12
    body = [
        f'<rect x="0.5" y="0.5" width="759" height="{bottom + 47:g}" rx="8" '
        f'fill="{theme["card"]}" stroke="{theme["axis"]}"/>'
    ]
    for x, name, words in (
        (left, "first", "первый прогон"),
        (left + 160, "after", "после разбора промахов"),
    ):
        body.append(f'<circle cx="{x + 6:g}" cy="31" r="6" fill="{theme[name]}"/>')
        body.append(_text(x + 20, 36, words, theme["ink"], size=14))
    for tick in range(0, 101, 25):
        x = at(tick / 100)
        body.append(_line(x, top - 18, x, bottom, theme["grid"]))
        body.append(
            _text(x, bottom + 22, f"{tick} %", theme["soft"], size=13, more=' text-anchor="middle"')
        )
    for number, (kind, *runs) in enumerate(rows):
        y = top + number * pitch
        weight = ' font-weight="600"' if number == 0 else ""
        body.append(_text(20, y + 9, kind, theme["ink"], more=weight))
        for shift, name, run in zip((-3, 11), ("first", "after"), runs, strict=True):
            share = run["count"] / run["of"]
            interval = wilson_interval(run["count"], run["of"])
            body.append(
                _line(at(interval.lower), y + shift, at(interval.upper), y + shift, theme[name], 2)
            )
            body.append(
                f'<circle cx="{at(share):.4g}" cy="{y + shift:g}" r="5.5" fill="{theme[name]}" '
                f'stroke="{theme["card"]}" stroke-width="2"/>'
            )
    title = "Доля названных ошибок на незнакомых формулировках и 95-процентный интервал"
    return _svg(760, round(bottom) + 48, title, body)


def figures() -> Iterator[tuple[str, str]]:
    for theme, colors in THEMES.items():
        yield f"mismatch-{theme}.svg", mismatch(colors)
        yield f"planted-errors-{theme}.svg", planted_errors(colors)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, svg in figures():
        (OUT / name).write_text(svg, encoding="utf-8")
        print(f"нарисовано: docs/figures/{name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
