"""First page of an exported report, in words of a designer and not of the program.

It answers four questions in a fixed order: what is the result, what does not match,
what was compared, what nobody has checked yet. Every line is taken from the stored
report. The records themselves (rule ids, GUIDs, states) follow in the technical part
of the same file, so the first page can be short without hiding anything.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

from aerobim.domain.finding_layer import HITL_RULE_ID, classify_finding_layer
from aerobim.domain.package_outcome import PackageOutcome
from aerobim.domain.remark_shape import UNBOUND_MARKERS
from aerobim.domain.review_projection import review_partition_of
from aerobim.presentation.http.verdict_headline import summary_headline

_READ: Final = "AEROBIM-DOC-READ"
_COMPARED: Final = ("AEROBIM-MARK-CHECKED", "AEROBIM-CLAUSE-CHECKED")
_LAYOUT_NOTE: Final = "Layout priors"
_CAPABILITY_RULE: Final = "-CAPABILITY"
_IN_QUOTES: Final = re.compile(r"«([^»]+)»")
_NEXT_CLAUSE: Final = re.compile(r"\.\s+(?=«|Размеры дверей)")
_LEFT_OPEN: Final = re.compile(r"left open: (\d+)")

_CSS: Final[dict[str, str]] = {
    PackageOutcome.PASS.name: "pass",
    PackageOutcome.PASS_WITH_WARNINGS.name: "pass",
    "PASSED": "pass",
    PackageOutcome.REVIEW_REQUIRED.name: "review-required",
}


@dataclass(frozen=True)
class Words:
    title: str
    verdicts: Mapping[str, tuple[str, str]]
    nothing_found: str
    note: str
    mismatches: str
    columns: tuple[str, str, str, str]
    severities: Mapping[str, str]
    states: Mapping[str, str]
    compared: str
    for_a_person: str
    not_run: str
    beyond: str
    rejected: str
    hints: str
    technical: str
    technical_note: str
    package: str
    checked_at: str
    report: str


RU: Final = Words(
    title="Отчёт о проверке комплекта",
    verdicts={
        "FAILED": (
            "Не пройдено",
            "Расхождений: {rows}, из них ошибок: {errors}. Ниже у каждого указано место в "
            "документе и элемент модели.",
        ),
        "BLOCKED": (
            "Проверить не удалось",
            "Обязательная проверка не состоялась, поэтому принять комплект нельзя. "
            "Замечаний к комплекту: {rows}.",
        ),
        "REVIEW_REQUIRED": (
            "Нужен взгляд эксперта",
            "В том, что программа сверила, ошибок нет. Вопросов к комплекту: {rows}. Осталось "
            "посмотреть то, что программа проверить не может.",
        ),
        "PASS_WITH_WARNINGS": (
            "Пройдено с предупреждениями",
            "Заданные проверки выполнены, ошибок нет. Предупреждений: {warnings}.",
        ),
        "PASS": ("Пройдено", "Заданные проверки выполнены, расхождений нет."),
        "PASSED": ("Пройдено", "Заданные проверки выполнены, ошибок нет."),
    },
    nothing_found=(
        "Расхождений не найдено. Осталось посмотреть то, что программа проверить не может."
    ),
    note=(
        "Итог ставят правила сверки. Он говорит только о выполненных проверках и не заменяет "
        "решения эксперта."
    ),
    mismatches="Что не сходится",
    columns=("№", "Расхождение", "Где это написано", "Элемент модели"),
    severities={"error": "ошибка", "warning": "предупреждение", "info": "к сведению"},
    states={"confirmed": "подтверждено экспертом", "edited": "текст эксперта"},
    compared="Что сверено",
    for_a_person="Что посмотреть человеку",
    not_run="Что в этой проверке не выполнялось",
    beyond="Чего программа не делает",
    rejected="Отклонено экспертом: {count}. Эти записи сохранены в технической части.",
    hints="Подсказок для планировщика: {count}. На итог они не влияют, список в технической части.",
    technical="Техническая запись проверки",
    technical_note=(
        "Все записи программы без сокращений: коды правил, номера элементов, состояния проверок. "
        "Раздел нужен, чтобы перепроверить вывод."
    ),
    package="Комплект",
    checked_at="Проверен",
    report="Номер отчёта",
)

EN: Final = Words(
    title="Package check report",
    verdicts={
        "FAILED": (
            "Not passed",
            "Mismatches: {rows}, errors among them: {errors}. Each one names the place in the "
            "document and the element of the model.",
        ),
        "BLOCKED": (
            "Could not be checked",
            "A mandatory check did not run, so the package cannot be accepted. "
            "Remarks to the package: {rows}.",
        ),
        "REVIEW_REQUIRED": (
            "An expert has to look",
            "No errors in what the program compared. Open questions: {rows}. The rest is what "
            "the program cannot check by itself.",
        ),
        "PASS_WITH_WARNINGS": (
            "Passed with warnings",
            "The configured checks ran, no errors. Warnings: {warnings}.",
        ),
        "PASS": ("Passed", "The configured checks ran, no mismatches."),
        "PASSED": ("Passed", "The configured checks ran, no errors."),
    },
    nothing_found="No mismatches found. The rest is what the program cannot check by itself.",
    note=(
        "The result is set by comparison rules. It speaks only about the checks that ran and "
        "does not replace the decision of an expert."
    ),
    mismatches="What does not match",
    columns=("No.", "Mismatch", "Where it is written", "Element of the model"),
    severities={"error": "error", "warning": "warning", "info": "note"},
    states={"confirmed": "confirmed by expert", "edited": "expert text"},
    compared="What was compared",
    for_a_person="What a person should look at",
    not_run="What did not run this time",
    beyond="What the program does not do",
    rejected="Rejected by the expert: {count}. The records are kept in the technical part.",
    hints="Hints for the planner: {count}. They do not affect the result, see the technical part.",
    technical="Technical record of the check",
    technical_note=(
        "Every record of the program in full: rule ids, element ids, states of checks. "
        "It is here to re-check the conclusion."
    ),
    package="Package",
    checked_at="Checked at",
    report="Report",
)

# Checks that run or not depending on the package and the installation.
_NAMES_RU: Final[dict[str, str]] = {
    "ifc_validation": "свойства элементов модели",
    "ifc_schema": "соответствие файла схеме IFC",
    "unit_scale": "единицы измерения модели",
    "ids": "требования из файла IDS",
    "quantity": "размеры, площади и количество",
    "raster": "надписи на листах",
    "clash": "пересечения элементов",
    "norm_rule_packs": "правила по нормам",
    "calculation_match": "сверка с расчётом",
    "package_completeness": "состав комплекта",
    "section_pairing": "сшивка проектной и рабочей документации",
    "office_ingest": "чтение Word и Excel",
    "extraction_integrity": "целостность текста PDF",
    "llm_advisory": "подсказки языковой модели",
}
# Gaps of the product itself: the same for every package.
_BEYOND_RU: Final[dict[str, str]] = {
    "cv_human_level": "не проверяет графику чертежа: линии, узлы, условные обозначения",
    "dwg_dxf": "не читает чертежи DWG",
    "mep_system_clash": "не ищет пересечения инженерных систем",
    "calculation_correctness": "не пересчитывает расчёты",
    "qualified_signature": "не проверяет, действительна ли электронная подпись",
}
_BEYOND_EN: Final[dict[str, str]] = {
    "cv_human_level": "does not check the graphics of a sheet: lines, details, symbols",
    "dwg_dxf": "does not read DWG drawings",
    "mep_system_clash": "does not look for clashes of engineering systems",
    "calculation_correctness": "does not recalculate structural calculations",
    "qualified_signature": "does not verify that an electronic signature is valid",
}
_REASONS_RU: Final[tuple[tuple[str, str], ...]] = (
    ("IDS validation not requested", "файл IDS не приложен"),
    ("ifc_path omitted", "модель не приложена"),
    ("IfcClash unavailable", "на этом компьютере не установлен модуль IfcClash"),
    ("clash detector not configured", "на этом компьютере не установлен модуль IfcClash"),
    ("norm rule packs not requested", "набор правил не приложен"),
    ("PD/RD section pairing not requested", "сшивку не запрашивали"),
    ("package completeness not requested", "опись комплекта не приложена"),
    ("numeric calculation match not evaluated", "расчёт с заявленными значениями не приложен"),
    ("quantity consistency not evaluated", "в документах нет размеров, площадей и количества"),
    ("no raster drawing sources", "листы не приложены"),
    ("raster drawing analysis produced zero annotations", "надписей на листах не найдено"),
    ("no IFC property requirements", "правил для свойств модели не задано"),
    ("no PDF drawing sources", "листы PDF не приложены"),
    ("SPF FILE_SCHEMA pre-gate only", "проверен заголовок файла, вся схема не проверялась"),
    ("IFC unit scale not probed", "отдельно не проверялись"),
    ("llm advisory", "выключены, на итог они не влияют"),
    ("MS Office ingest not evaluated", "файлов Word и Excel в комплекте нет"),
)
_STATES_RU: Final[dict[str, str]] = {
    "failed": "проверка завершилась ошибкой, причина в технической части",
    "missing": "в этой установке проверки нет",
    "skipped": "не запускалась",
    "not_verified": "выполнена не полностью, причина в технической части",
    "not_implemented": "такой проверки в программе нет",
}


@dataclass(frozen=True)
class FrontRow:
    severity: str
    essence: str
    basis: str
    element: str
    guid: str
    state: str


@dataclass(frozen=True)
class FrontPage:
    words: Words
    verdict: str
    lead: str
    css_class: str
    rows: tuple[FrontRow, ...]
    compared: tuple[str, ...]
    for_a_person: tuple[str, ...]
    not_run: tuple[str, ...]
    beyond: tuple[str, ...]
    remarks: tuple[str, ...]


def front_page(data: Mapping[str, Any], *, locale: str = "ru") -> FrontPage:
    words = EN if locale == "en" else RU
    summary: Mapping[str, Any] = data.get("summary") or {}
    issues = [item for item in data.get("issues") or () if isinstance(item, Mapping)]
    rejected = [item for item in issues if review_partition_of(item) == "rejected"]
    active = [item for item in issues if review_partition_of(item) != "rejected"]
    findings = sorted(
        (item for item in active if classify_finding_layer(item) == "pack_finding"),
        key=lambda item: -int(item.get("priority") or 0),
    )
    hints = sum(classify_finding_layer(item) == "advisory_candidate" for item in active)
    label, _css = summary_headline(summary)
    verdict, lead = words.verdicts[label]
    if not findings and label == PackageOutcome.REVIEW_REQUIRED.name:
        lead = words.nothing_found
    pack_errors = sum(item.get("severity") == "error" for item in findings)
    summary_errors = int(summary.get("error_count") or 0)
    effective_errors = max(pack_errors, summary_errors)
    counted = {
        "rows": len(findings) if findings else effective_errors,
        "errors": effective_errors,
        "warnings": sum(item.get("severity") == "warning" for item in findings),
    }
    not_run, beyond = _checks(data.get("capabilities"), locale)
    remarks = []
    if not findings and effective_errors and label in {"FAILED", "BLOCKED"}:
        extra_note = (
            "Причина отказа — техническая или блокирующая ошибка проверки (см. раздел ниже)."
            if locale != "en"
            else "Failure is caused by a blocking technical/capability error (see section below)."
        )
        remarks.append(extra_note)
    if rejected:
        remarks.append(words.rejected.format(count=len(rejected)))
    if hints:
        remarks.append(words.hints.format(count=hints))
    return FrontPage(
        words=words,
        verdict=verdict,
        lead=lead.format(**counted),
        css_class=_CSS.get(label, "fail"),
        rows=tuple(_row(item, words) for item in findings),
        compared=_compared(active),
        for_a_person=_for_a_person(active),
        not_run=not_run,
        beyond=beyond,
        remarks=tuple(remarks),
    )


def _row(issue: Mapping[str, Any], words: Words) -> FrontRow:
    severity = str(issue.get("severity") or "")
    essence, details = _said(issue)
    source = str(issue.get("norm_source") or "").strip()
    clause = _clause(issue)
    basis = [clause] if clause and not (source and source in details) else []
    if details:
        basis.append(details)
    zone = issue.get("problem_zone")
    sheet = str(zone.get("sheet_id") or "").strip() if isinstance(zone, Mapping) else ""
    if sheet and sheet not in " ".join((essence, *basis)):
        basis.append(f"{'лист' if words is RU else 'sheet'} {sheet}")
    places = (issue.get("storey_name"), issue.get("grid_axis"), issue.get("element_name"))
    return FrontRow(
        severity=words.severities.get(severity, severity),
        essence=essence,
        basis=" ".join(basis),
        element=", ".join(str(place) for place in places if place),
        guid=str(issue.get("element_guid") or ""),
        state=words.states.get(review_partition_of(issue), ""),
    )


def _said(issue: Mapping[str, Any]) -> tuple[str, str]:
    """The finding in one sentence and what the record adds to it."""

    from aerobim.presentation.http.report_html import issue_display_text

    essence = issue_display_text(dict(issue)).strip()
    message = str(issue.get("message") or "").strip()
    rest = message.removeprefix(essence) if message.startswith(essence) else ""
    return essence, rest.lstrip(". ").strip()


def _clause(issue: Mapping[str, Any]) -> str:
    from aerobim.presentation.http.report_html import issue_clause_label

    clause = issue_clause_label(dict(issue))
    return "" if clause.casefold() in {marker.casefold() for marker in UNBOUND_MARKERS} else clause


def _compared(issues: Sequence[Mapping[str, Any]]) -> tuple[str, ...]:
    """One line for a document: how much of it was compared, or only that it was read."""

    records = [(str(item.get("rule_id") or ""), str(item.get("message") or "")) for item in issues]
    compared = [message for rule, message in records if rule in _COMPARED]
    named = {match[1] for message in compared if (match := _IN_QUOTES.search(message))}
    read = [
        message
        for rule, message in records
        if rule == _READ and (match := _IN_QUOTES.search(message)) and match[1] not in named
    ]
    return _distinct([*map(_by_clause, compared), *read])


def _by_clause(message: str) -> str:
    """The clauses of a design brief on lines of their own."""

    return _NEXT_CLAUSE.sub(".\n", message)


def _for_a_person(issues: Sequence[Mapping[str, Any]]) -> tuple[str, ...]:
    lines = []
    for item in issues:
        rule, severity = str(item.get("rule_id") or ""), item.get("severity")
        layer = classify_finding_layer(item)
        open_question = layer in {"coverage_note", "service_record"} and severity != "info"
        is_cap_error = rule.endswith(_CAPABILITY_RULE) and severity == "error"
        if (rule.endswith(_CAPABILITY_RULE) and not is_cap_error) or not (
            open_question or rule == HITL_RULE_ID or is_cap_error
        ):
            continue
        if str(item.get("message") or "").startswith(_LAYOUT_NOTE):
            continue
        lines.append(". ".join(part.rstrip(".") for part in _said(item) if part) + ".")
    return _distinct(lines)


def checked_at(data: Mapping[str, Any], *, locale: str = "ru") -> str:
    """«24.12.2026 08:12 UTC», or the stored text when it is not a time."""

    stored = str(data.get("created_at") or "")
    try:
        moment = datetime.fromisoformat(stored)
    except ValueError:
        return stored
    if moment.tzinfo is not None:
        moment = moment.astimezone(UTC)
    return moment.strftime("%Y-%m-%d %H:%M UTC" if locale == "en" else "%d.%m.%Y %H:%M UTC")


def _distinct(lines: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(lines))


def _checks(capabilities: object, locale: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    if not isinstance(capabilities, Mapping):
        missing_msg = (
            "Таблица выполненных проверок отсутствует — комплект заблокирован (fail-closed)."
            if locale != "en"
            else "Capabilities table is absent — package blocked (fail-closed)."
        )
        return (missing_msg,), ()
    states = {
        str(name): (
            str(getattr(payload.get("status"), "value", payload.get("status")) or ""),
            str(payload.get("reason") or ""),
        )
        for name, payload in capabilities.items()
        if isinstance(payload, Mapping)
    }
    limits = _BEYOND_EN if locale == "en" else _BEYOND_RU
    beyond = tuple(
        _capital(words) for name, words in limits.items() if states.get(name, ("ok",))[0] != "ok"
    )
    order = [*_NAMES_RU, *(name for name in states if name not in _NAMES_RU)]
    not_run = tuple(
        _not_run(name, *states[name], locale)
        for name in order
        if name in states and name not in limits and states[name][0] != "ok"
    )
    return not_run, beyond


def _not_run(name: str, status: str, reason: str, locale: str) -> str:
    if locale == "en":
        return _capital(f"{name.replace('_', ' ')}: {reason or status}")
    left_open = _LEFT_OPEN.search(reason)
    if left_open:
        why = f"сверены не полностью, осталось без ответа: {left_open[1]}"
    else:
        known = (words for start, words in _REASONS_RU if reason.startswith(start))
        why = next(known, _STATES_RU.get(status, status))
        if not why:
            why = _STATES_RU["failed"]
    return _capital(f"{_NAMES_RU.get(name, name.replace('_', ' '))}: {why}")


def _capital(line: str) -> str:
    return line[:1].upper() + line[1:]


__all__ = ["EN", "RU", "FrontPage", "FrontRow", "Words", "checked_at", "front_page"]
