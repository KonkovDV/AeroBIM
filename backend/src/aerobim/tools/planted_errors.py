"""Испытание на подброшенных ошибках: что программа находит, а что пропускает.

Каждый опыт это пара учебных комплектов. В обоих одна и та же модель IFC. Во втором
документе все числа верны, в первом одно число изменено. Программа проверяет оба, и опыт
отвечает на три вопроса: названа ли ошибка, не прошёл ли испорченный комплект молча и нет ли
ложных замечаний на исправном.

Заголовки таблиц и фразы составлены авторами по образцу обычных ведомостей и заданий. Это не
выборка из настоящих проектов, поэтому доли отсюда нельзя переносить на проекты заказчиков.

    python -m aerobim.tools.planted_errors                # оба набора целиком
    python -m aerobim.tools.planted_errors --per-cell 1   # быстрая проба

Наборов формулировок два. По рабочему набору программу чинили. Отложенный написан до починки, и
первый его прогон отвечает на вопрос, чего ждать от новых формулировок. Он записан отдельно, в
first-run.json: после него промахи разобрали, и сегодняшний итог по этому набору уже завышен.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, NamedTuple

from aerobim.domain.mark_tables import mark_key
from aerobim.domain.models import Severity, ValidationReport
from aerobim.domain.package_outcome import PackageOutcome
from aerobim.domain.study_design import wilson_interval
from aerobim.tools.package_files import (
    Item,
    check_package,
    csv_file,
    docx_file,
    model_file,
    pdf_file,
    pdf_table,
    xlsx_file,
)

SEED = 20261224
PER_CELL = 12
SCHEMA_VERSION = "1.0.0"
REPORT_PATH = Path("docs") / "evidence" / "planted-errors.json"
WORDINGS_PATH = Path("samples") / "benchmarks" / "planted-errors" / "wordings.json"
FIRST_RUN_PATH = WORDINGS_PATH.with_name("first-run.json")
SETS = {"working": "рабочий", "held_out": "отложенный"}

# Замечание о том, что в окружении нет необязательной библиотеки пересечений, есть в каждом отчёте.
_NOT_ABOUT_DOCUMENTS = frozenset({"AEROBIM-CLASH-CAPABILITY"})
_HONEST_REFUSALS = (
    "AEROBIM-MARK-NOT-CHECKED",
    "AEROBIM-CLAUSE-NOT-CHECKED",
    "AEROBIM-DOC-UNREAD",
    "AEROBIM-DOC-PARTIAL",
    "AEROBIM-DOC-NOTHING-TO-CHECK",
    "AEROBIM-MODEL-UNREAD",
)
_PASSED = frozenset({PackageOutcome.PASS.value, PackageOutcome.PASS_WITH_WARNINGS.value})

Rows = list[list[str]]
Report = dict[str, Any]
Wording = Any
"""Строка из wordings.json: описание столбцов таблицы или фраза с местами для чисел."""


class Pair(NamedTuple):
    """Модель и два содержимых документа к ней: с ошибкой и без."""

    items: list[Item]
    mark: str
    broken: Any
    clean: Any


@dataclass(frozen=True)
class Cell:
    """Вид ошибки в одном виде файла."""

    kind: str
    file_kind: str
    pair: Callable[[random.Random, Wording], Pair]
    write: Callable[[Path, Any], Path]
    role: str = "others"
    wordings: str = ""
    """Раздел в файле формулировок, если он называется не так, как вид ошибки."""


@dataclass(frozen=True)
class Verdict:
    """Чем закончилась пара комплектов."""

    case_id: str
    kind: str
    file_kind: str
    wording: str
    outcome: str
    named: bool
    refused: bool
    extra: int
    clean_outcome: str
    false_alarms: int
    clean_refused: bool

    @property
    def silent(self) -> bool:
        """Худший случай: ошибка есть, а программа ничего о ней не сказала."""

        return not self.named and not self.refused and self.outcome in _PASSED


# --- Марки и числа -------------------------------------------------------------------------

_WALL_MARKS = ("СН", "СТ", "НС", "ВС", "ПГ")
_THICKNESSES = (80, 100, 120, 140, 160, 180, 200, 220, 250, 300, 380, 400, 510, 640)
_LATIN = str.maketrans("АВЕКМНОРСТХ", "ABEKMHOPCTX")


def _other_spelling(rng: random.Random, mark: str) -> str:
    """Марку в документе часто пишут не так, как в модели."""

    return rng.choice(
        (mark, mark, mark.replace("-", " "), mark.replace("-", ""), mark.translate(_LATIN))
    )


def _ru(value: float, digits: int) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


# --- Таблицы -------------------------------------------------------------------------------

_UNIT_SHARE = {"мм": (1.0, 0), "см": (0.1, 1), "м": (0.001, 3)}


def _table(wording: Wording, marks: Sequence[str], values: Sequence[str], names: Rows) -> Rows:
    """Строки ведомости: марка и число в своих столбцах, остальное заполнено по смыслу."""

    columns, own = wording["columns"], wording.get("cell", "{}")
    rows = [list(columns)]
    for number, (mark, value, name) in enumerate(zip(marks, values, names, strict=True), start=1):
        row = [_filler(column, name, number) for column in columns]
        row[wording["mark"]] = mark
        row[wording["value"]] = own.format(value)
        rows.append(row)
    return rows


def _filler(column: str, name: Sequence[str], number: int) -> str:
    if column == "№ п/п":
        return str(number)
    return {
        "Обозначение": "ГОСТ 475-2016",
        "Размер": "900×2100",
        "Материал": "Газобетон D500",
        "Состав": "Кирпич",
        "Масса ед., кг": "-",
        "Примечание": "-",
        "Кат. помещения": "В4",
    }.get(column, name[0])


def _walls(rng: random.Random, count: int) -> tuple[list[str], list[int], int, list[Item]]:
    prefix = rng.choice(_WALL_MARKS)
    marks = [f"{prefix}-{number}" for number in range(1, count + 1)]
    sizes = rng.sample(_THICKNESSES, count)
    wrong = rng.choice([size for size in _THICKNESSES if abs(size - sizes[0]) >= 20])
    items = [
        Item("IfcWall", f"Стена {number}", mark, width=size)
        for number, (mark, size) in enumerate(zip(marks, sizes, strict=True), start=1)
    ]
    return marks, sizes, wrong, items


def _thickness_table(rng: random.Random, wording: Wording) -> Pair:
    marks, sizes, wrong, items = _walls(rng, 4)
    shown = [_other_spelling(rng, mark) for mark in marks]
    share, digits = _UNIT_SHARE[wording["unit"]]

    def rows(values: Sequence[int]) -> Rows:
        written = [_ru(value * share, digits) for value in values]
        return _table(wording, shown, written, [["Стена"]] * len(marks))

    return Pair(items, marks[0], rows([wrong, *sizes[1:]]), rows(sizes))


def _area_table(rng: random.Random, wording: Wording) -> Pair:
    floor = rng.randint(1, 9)
    marks = [f"{floor}{number:02d}" for number in rng.sample(range(1, 40), 4)]
    areas = [round(rng.uniform(5, 90), 2) for _ in marks]
    share = rng.uniform(0.03, 0.3) * rng.choice((-1, 1))
    names = rng.sample(["Кабинет", "Коридор", "Кладовая", "Санузел", "Тамбур", "Гардероб"], 4)
    items = [Item("IfcSpace", mark, area=area) for mark, area in zip(marks, areas, strict=True)]

    def rows(values: Sequence[float]) -> Rows:
        written = [_ru(value, wording["digits"]) for value in values]
        return _table(wording, marks, written, [[name] for name in names])

    return Pair(items, marks[0], rows([areas[0] * (1 + share), *areas[1:]]), rows(areas))


def _count_table(rng: random.Random, wording: Wording) -> Pair:
    door = rng.random() < 0.6
    prefix = rng.choice(("ДГ", "Д", "ДН") if door else ("ОК", "О", "ВТ"))
    marks = [f"{prefix}-{number}" for number in range(1, 4)]
    counts = [rng.randint(2, 7) for _ in marks]
    wrong = counts[0] + rng.choice((-1, 1, 2))
    name = "Дверь внутренняя" if door else "Окно"
    items = [
        Item("IfcDoor" if door else "IfcWindow", f"{name} {mark} {number}", mark)
        for mark, count in zip(marks, counts, strict=True)
        for number in range(count)
    ]
    shown = [_other_spelling(rng, mark) for mark in marks]

    def rows(values: Sequence[int]) -> Rows:
        return _table(wording, shown, [str(value) for value in values], [[name]] * len(marks))

    return Pair(items, marks[0], rows([wrong, *counts[1:]]), rows(counts))


def _callouts(rng: random.Random, wording: str) -> Pair:
    """Выноски на плане: марка стены и её толщина."""

    marks, sizes, wrong, items = _walls(rng, 3)

    def lines(values: Sequence[int]) -> list[str]:
        shown = [wording.format(mark=m, n=size) for m, size in zip(marks, values, strict=True)]
        return ["План этажа на отм. 0,000", *shown, "Масштаб 1:100"]

    return Pair(items, marks[0], lines([wrong, *sizes[1:]]), lines(sizes))


# --- Пункты задания ------------------------------------------------------------------------

_MINUTES = (30, 45, 60, 90, 120, 150)


def _fire_clause(rng: random.Random, wording: str) -> Pair:
    required = rng.choice(_MINUTES[1:])
    worse = rng.choice([minutes for minutes in _MINUTES if minutes < required])
    better = rng.choice([minutes for minutes in _MINUTES if minutes >= required])
    mark = f"{rng.choice(_WALL_MARKS)}-{rng.randint(1, 9)}"
    spelling = rng.choice(("REI {}", "REI{}", "REI-{}"))

    def items(minutes: int) -> list[Item]:
        shown = {"FireRating": spelling.format(minutes), "LoadBearing": True}
        return [Item("IfcWall", "Стена", mark, width=200, properties={"Pset_WallCommon": shown})]

    text = wording.format(mark=mark, n=required)
    return _clause_pair(mark, text, items(worse), items(better))


def _door_clause(rng: random.Random, wording: str) -> Pair:
    required = rng.choice((800, 900, 1000, 1200))
    narrow = float(required - rng.choice((50, 100, 150, 200)))
    wide = float(required + rng.choice((0, 0, 100, 200)))
    mark = f"{rng.choice(('ДГ', 'Д', 'ДН'))}-{rng.randint(1, 9)}"

    def items(width: float) -> list[Item]:
        size = {"OverallWidth": width, "OverallHeight": 2100.0}
        return [Item("IfcDoor", "Дверь", mark, attributes=size)]

    text = wording.format(mark=mark, n=required, m=_ru(required / 1000, 1))
    return _clause_pair(mark, text, items(narrow), items(wide))


def _heat_clause(rng: random.Random, wording: str) -> Pair:
    required = round(rng.uniform(2.4, 4.4), 1)
    mark = f"НС-{rng.randint(1, 9)}"

    def items(resistance: float) -> list[Item]:
        shown = {"ThermalTransmittance": round(1 / resistance, 4), "IsExternal": True}
        return [Item("IfcWall", "Стена", mark, width=400, properties={"Pset_WallCommon": shown})]

    cold, warm = required * rng.uniform(0.55, 0.9), required * rng.uniform(1.03, 1.5)
    text = wording.format(mark=mark, r=_ru(required, 1), u=_ru(1 / required, 3))
    return _clause_pair(mark, text, items(cold), items(warm))


def _clause_pair(mark: str, text: str, broken: list[Item], clean: list[Item]) -> Pair:
    """Здесь меняется модель, а не документ: пункт один, стена то годная, то нет."""

    lines = ["Общие указания", text, "Чертежи читать совместно с пояснительной запиской."]
    return Pair(broken, mark, lines, (clean, lines))


# --- Файлы ---------------------------------------------------------------------------------


def _xlsx(path: Path, rows: Rows) -> Path:
    return xlsx_file(path.with_suffix(".xlsx"), [[_number(cell) for cell in row] for row in rows])


def _number(cell: str) -> object:
    """В Excel число лежит числом, а номер помещения и марка текстом."""

    if "," in cell and cell.replace(",", "", 1).isdigit():
        return float(cell.replace(",", "."))
    return cell


def _docx_table(path: Path, rows: Rows) -> Path:
    return docx_file(path.with_suffix(".docx"), ["Ведомость", rows])


def _csv(path: Path, rows: Rows) -> Path:
    # В кодировке cp1251, в которой Excel сохраняет CSV, нет знаков «²» и «×».
    plain = [[cell.replace("²", "2").replace("×", "х") for cell in row] for row in rows]
    return csv_file(path.with_suffix(".csv"), plain)


def _drawn_table(path: Path, rows: Rows) -> Path:
    widths = [
        max(60.0, 8.0 * max(len(row[column]) for row in rows)) for column in range(len(rows[0]))
    ]
    return pdf_table(path.with_suffix(".pdf"), "Ведомость", rows, widths=widths)


def _docx_text(path: Path, lines: Sequence[str]) -> Path:
    return docx_file(path.with_suffix(".docx"), list(lines))


def _pdf_text(path: Path, lines: Sequence[str]) -> Path:
    return pdf_file(path.with_suffix(".pdf"), lines)


def _txt(path: Path, lines: Sequence[str]) -> Path:
    path = path.with_suffix(".txt")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


_TABLES = (("Excel", _xlsx), ("Word", _docx_table), ("CSV", _csv), ("PDF", _drawn_table))
_TEXTS = (("Word", _docx_text), ("PDF", _pdf_text), ("TXT", _txt))
CELLS: tuple[Cell, ...] = (
    *(Cell("толщина стены", name, _thickness_table, write) for name, write in _TABLES),
    *(Cell("площадь помещения", name, _area_table, write) for name, write in _TABLES),
    *(Cell("число дверей и окон", name, _count_table, write) for name, write in _TABLES),
    Cell("толщина стены", "выноска на листе", _callouts, _pdf_text, "drawings", "выноска толщины"),
    *(Cell("предел огнестойкости", name, _fire_clause, write, "spec") for name, write in _TEXTS),
    *(Cell("ширина двери", name, _door_clause, write, "spec") for name, write in _TEXTS),
    *(Cell("теплозащита стены", name, _heat_clause, write, "spec") for name, write in _TEXTS),
)


# --- Прогон --------------------------------------------------------------------------------


@cache
def _wordings(name: str) -> dict[str, list[Wording]]:
    root = Path(__file__).resolve().parents[4]
    found = json.loads((root / WORDINGS_PATH).read_text(encoding="utf-8"))[name]
    return {str(kind): list(items) for kind, items in found.items()}


def run_case(name: str, cell_number: int, number: int, seed: int = SEED) -> Verdict:
    cell = CELLS[cell_number]
    case_id = f"{name}-{cell_number:02d}-{number:02d}"
    section = cell.wordings or cell.kind
    choices = _wordings(name)[section]
    choice = number % len(choices)
    pair = cell.pair(random.Random(f"{seed}:{case_id}"), choices[choice])
    clean_items, clean = pair.clean if cell.role == "spec" else (pair.items, pair.clean)
    with TemporaryDirectory(prefix="aerobim-planted-") as name:
        folder = Path(name)
        broken = _check(folder / "broken", cell, pair.items, pair.broken)
        fixed = _check(folder / "clean", cell, clean_items, clean)
    named, extra = _named(broken, pair.mark)
    return Verdict(
        case_id=case_id,
        kind=cell.kind,
        file_kind=cell.file_kind,
        wording=f"{section} {choice + 1}",
        outcome=_outcome(broken),
        named=named,
        refused=_refused(broken),
        extra=extra,
        clean_outcome=_outcome(fixed),
        false_alarms=sum(1 for _ in _remarks(fixed)),
        clean_refused=_refused(fixed),
    )


def _check(folder: Path, cell: Cell, items: Sequence[Item], content: Any) -> ValidationReport:
    folder.mkdir()
    model = model_file(folder / "model.ifc", items)
    document = cell.write(folder / "document", content)
    if cell.role == "drawings":
        return check_package(ifc=model, drawings=[document])
    if cell.role == "spec":
        return check_package(ifc=model, technical_spec=document)
    return check_package(ifc=model, others=[document])


def _remarks(report: ValidationReport) -> Iterable[str]:
    """Первые слова замечаний о содержании: «Стена СН-1», «Помещение 101»."""

    for issue in report.issues:
        if issue.severity is Severity.INFO or issue.rule_id in _NOT_ABOUT_DOCUMENTS:
            continue
        if not str(issue.rule_id).startswith(_HONEST_REFUSALS):
            yield issue.message.split(":", 1)[0]


def _named(report: ValidationReport, mark: str) -> tuple[bool, int]:
    keys = [mark_key(subject) for subject in _remarks(report)]
    return mark_key(mark) in keys, sum(1 for key in keys if key != mark_key(mark))


def _outcome(report: ValidationReport) -> str:
    outcome = report.summary.outcome
    return outcome.value if outcome is not None else "none"


def _refused(report: ValidationReport) -> bool:
    return any(str(issue.rule_id).startswith(_HONEST_REFUSALS) for issue in report.issues)


def run_all(
    name: str, per_cell: int = PER_CELL, seed: int = SEED, workers: int | None = None
) -> list[Verdict]:
    tasks = [(name, cell, number, seed) for number in range(per_cell) for cell in range(len(CELLS))]
    workers = workers if workers is not None else min(4, os.cpu_count() or 1)
    if workers <= 1:
        return [run_case(*task) for task in tasks]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(run_case, *zip(*tasks, strict=True), chunksize=4))


def _share(successes: int, trials: int) -> dict[str, float | int]:
    interval = wilson_interval(successes, trials)
    return {
        "count": successes,
        "of": trials,
        "share": round(successes / trials, 4),
        "low": round(interval.lower, 4),
        "high": round(interval.upper, 4),
    }


def summarize(verdicts: Sequence[Verdict]) -> dict[str, Any]:
    """Итог одного набора: доли с доверительными интервалами Уилсона на 95 %."""

    def table(key: Callable[[Verdict], str]) -> dict[str, dict[str, float | int]]:
        totals, named = Counter(map(key, verdicts)), Counter(key(v) for v in verdicts if v.named)
        return {name: _share(named[name], total) for name, total in totals.items()}

    trials = len(verdicts)
    wordings = {v.wording for v in verdicts}
    lost = {v.wording for v in verdicts if not v.named}
    return {
        "pairs": trials,
        "packages": 2 * trials,
        "named": _share(sum(v.named for v in verdicts), trials),
        # Пары с одной формулировкой похожи друг на друга, поэтому честнее считать формулировки.
        "wordings_named": _share(len(wordings - lost), len(wordings)),
        "said_not_checked": _share(sum(not v.named and v.refused for v in verdicts), trials),
        "silent": _share(sum(v.silent for v in verdicts), trials),
        "passed_with_error": _share(sum(v.outcome in _PASSED for v in verdicts), trials),
        "false_alarm": _share(sum(v.false_alarms > 0 for v in verdicts), trials),
        "extra_remarks": sum(v.extra for v in verdicts),
        "by_kind": table(lambda v: v.kind),
        "by_file": table(lambda v: v.file_kind),
        "missed": [
            {
                "case": v.case_id,
                "kind": v.kind,
                "file": v.file_kind,
                "outcome": v.outcome,
                "said_not_checked": v.refused,
            }
            for v in verdicts
            if not v.named
        ],
        "false_alarms": [v.case_id for v in verdicts if v.false_alarms],
    }


def build_report(per_cell: int = PER_CELL, seed: int = SEED, workers: int | None = None) -> Report:
    root = Path(__file__).resolve().parents[4]
    return {
        "artifact_type": "planted_errors",
        "schema_version": SCHEMA_VERSION,
        "command": "python -m aerobim.tools.planted_errors",
        "seed": seed,
        "pairs_per_cell": per_cell,
        "wordings": WORDINGS_PATH.as_posix(),
        "wordings_sha256": hashlib.sha256((root / WORDINGS_PATH).read_bytes()).hexdigest(),
        "corpus": "synthetic",
        "customer_data": False,
        "held_out_first_run": json.loads((root / FIRST_RUN_PATH).read_text(encoding="utf-8")),
        "sets": {name: summarize(run_all(name, per_cell, seed, workers)) for name in SETS},
        "limits": [
            "Комплекты учебные, фразы и заголовки составлены авторами.",
            "Доли нельзя переносить на проекты заказчиков.",
            "Проверяются шесть видов расхождений, а не все ошибки проекта.",
        ],
    }


def describe(report: Report) -> str:
    """Итог для человека, который запустил испытание в терминале."""

    lines: list[str] = []
    results = {f"Набор «{title}»": report["sets"][name] for name, title in SETS.items()}
    results["Набор «отложенный», первый прогон"] = report["held_out_first_run"]
    for title, found in results.items():
        named, alarm, silent = found["named"], found["false_alarm"], found["silent"]
        read = found["wordings_named"]
        lines += [
            f"{title}: пар комплектов {found['pairs']}.",
            f"  названо ошибок: {named['count']} из {named['of']} "
            f"({_percent(named['share'])}, от {_percent(named['low'])} до {_percent(named['high'])})",
            f"  формулировок понято во всех файлах: {read['count']} из {read['of']} "
            f"(от {_percent(read['low'])} до {_percent(read['high'])})",
            f"  сказано «не сверено»: {found['said_not_checked']['count']}",
            f"  пропущено молча: {silent['count']} (не более {_percent(silent['high'])})",
            f"  ложных замечаний: {alarm['count']} (не более {_percent(alarm['high'])})",
        ]
    return "\n".join([*lines, *report["limits"]])


def _percent(share: float) -> str:
    return f"{100 * share:.1f} %".replace(".", ",")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Испытание на подброшенных ошибках.")
    parser.add_argument("--per-cell", type=int, default=PER_CELL, help="пар на вид ошибки и файла")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--workers", type=int, default=None)
    parser.add_argument("--out", type=Path, default=None, help="файл JSON для полного итога")
    args = parser.parse_args(argv)
    report = build_report(args.per_cell, args.seed, args.workers)
    if args.out is not None:
        text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        args.out.write_text(text, encoding="utf-8")
    sys.stdout.write(describe(report) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
