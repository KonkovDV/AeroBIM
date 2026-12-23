"""A person reads the essence of a finding: it is Russian, short and made of its own facts."""

from __future__ import annotations

import ast
import importlib
from collections.abc import Iterator, Mapping
from pathlib import Path

import pytest

import aerobim
from aerobim.domain.models import (
    ComparisonOperator,
    FindingCategory,
    ProblemZone,
    Severity,
    ValidationIssue,
)
from aerobim.domain.plain_remarks import first_sentence, plain_essence
from aerobim.domain.plain_words import field_words, kind_words, plain_value, speaks_russian
from aerobim.infrastructure.adapters.template_remark_generator import TemplateRemarkGenerator

_ROOT = Path(aerobim.__file__).parent
_CALLS = {"ValidationIssue", "issue_from_requirement"}


def _issue(message: str, **fields: object) -> ValidationIssue:
    values: dict[str, object] = {
        "rule_id": "AREA-1",
        "severity": Severity.ERROR,
        "ifc_entity": "IFCSPACE",
        "property_set": "Qto_SpaceBaseQuantities",
        "property_name": "NetFloorArea",
        "operator": ComparisonOperator.GREATER_OR_EQUAL,
        "expected_value": "25",
        "observed_value": "20.0",
        "unit": "m2",
    }
    values.update(fields)
    return ValidationIssue(message=message, **values)  # type: ignore[arg-type]


_MISMATCH = "Property Qto_SpaceBaseQuantities.NetFloorArea does not match the expected value"


@pytest.mark.parametrize(
    ("issue", "essence"),
    [
        (
            _issue(_MISMATCH, target_ref="101"),
            "Помещение 101: площадь 20 м², требуется не менее 25 м²",
        ),
        (
            _issue(
                _MISMATCH,
                ifc_entity="IFCWALL",
                element_name="Wall Bad Fire",
                property_set="Pset_WallCommon",
                property_name="FireRating",
                operator=ComparisonOperator.EQUALS,
                expected_value="REI60",
                observed_value="REI30",
                unit=None,
            ),
            "Стена «Wall Bad Fire»: предел огнестойкости REI30, требуется REI60",
        ),
        (
            _issue(
                _MISMATCH,
                ifc_entity="IFCWALL",
                property_set="Pset_WallCommon",
                property_name="IsExternal",
                operator=ComparisonOperator.EQUALS,
                expected_value="True",
                observed_value="False",
                unit=None,
            ),
            "Стена: признак «наружная конструкция» — нет, требуется да",
        ),
        (
            _issue(
                "Property Pset_WallCommon.FireRating is missing on 1 of 3 IFCWALL instances",
                ifc_entity="IFCWALL",
                property_set="Pset_WallCommon",
                property_name="FireRating",
                operator=ComparisonOperator.EXISTS,
                expected_value=None,
                observed_value=None,
                unit=None,
            ),
            "У 1 из 3 стен в модели нет значения «предел огнестойкости»",
        ),
        (
            _issue(
                "Property Project_Fields.Мастерская was not found on any IFCWALL",
                ifc_entity="IFCWALL",
                property_set="Project_Fields",
                property_name="Мастерская",
                operator=ComparisonOperator.EXISTS,
                expected_value=None,
                observed_value=None,
                unit=None,
            ),
            "У всех стен в модели нет значения поля «Project_Fields.Мастерская»",
        ),
        (
            _issue("No elements found for entity IFCSPACE", observed_value=None),
            "В модели нет помещений, а правило проверяет именно их",
        ),
        (
            _issue("No elements found for entity IFCSPACE", target_ref="305", observed_value=None),
            "Помещение 305: такого элемента в модели нет",
        ),
        (
            _issue(
                "Drawing annotation does not match requirement",
                category=FindingCategory.DRAWING_VALIDATION,
                ifc_entity="IFCWALL",
                target_ref="WALL-01",
                property_set=None,
                property_name="thickness",
                operator=ComparisonOperator.EQUALS,
                expected_value="200",
                observed_value="180",
                unit="mm",
                problem_zone=ProblemZone(sheet_id="A-101"),
            ),
            "Стена WALL-01: на листе A-101 толщина 180 мм, требуется 200 мм",
        ),
        (
            _issue(
                "Load match failed for L-1: expected=5.0 observed=4.5 kN/m2",
                rule_id="AEROBIM-LOAD-MISMATCH",
                category=FindingCategory.CROSS_DOCUMENT,
            ),
            "Нагрузка L-1: в задании 5 кН/м², в расчёте 4,5 кН/м²",
        ),
    ],
)
def test_essence_is_one_sentence_of_the_facts(issue: ValidationIssue, essence: str) -> None:
    assert plain_essence(issue) == essence
    remark = TemplateRemarkGenerator(locale="ru").generate(issue)
    assert remark.essence == essence
    # The English record is kept for support, after the facts.
    assert remark.detail.endswith(issue.message)


def test_russian_record_is_shown_as_it_is() -> None:
    issue = _issue("Стена СТ-1: на листе толщина 250 мм, в модели 200 мм. Разница 50 мм.")
    assert plain_essence(issue) is None
    remark = TemplateRemarkGenerator(locale="ru").generate(issue)
    assert remark.essence == "Стена СТ-1: на листе толщина 250 мм, в модели 200 мм"
    assert remark.detail == issue.message


def test_nothing_expected_means_no_word_about_it() -> None:
    issue = ValidationIssue(
        rule_id="AEROBIM-CLASH-CAPABILITY",
        severity=Severity.WARNING,
        message="Clash detection capability skipped: IfcClash unavailable: no module",
        category=FindingCategory.CROSS_DOCUMENT,
    )
    for locale in ("ru", "en"):
        remark = TemplateRemarkGenerator(locale=locale).generate(issue)
        for noise in ("None", "не найдено", "not found"):
            assert noise not in remark.body


@pytest.mark.parametrize(
    ("text", "sentence"),
    [
        ("Стена СТ-1 тоньше. Проверьте лист.", "Стена СТ-1 тоньше"),
        ("Пункт из ТЗ, п. 4.2, не сверен. Причина ниже.", "Пункт из ТЗ, п. 4.2, не сверен"),
        ("Файл «План. Стены.pdf» не прочитан. Он пуст.", "Файл «План. Стены.pdf» не прочитан"),
        ("Место: стр. 3, рис. 2", "Место: стр. 3, рис. 2"),
        ("", ""),
    ],
)
def test_first_sentence_keeps_abbreviations_and_file_names(text: str, sentence: str) -> None:
    assert first_sentence(text) == sentence


@pytest.mark.parametrize(
    ("value", "unit", "shown"),
    [
        ("20.0", "m2", "20 м²"),
        ("14.50", "м2", "14,5 м²"),
        ("0.25", "W/(m2*K)", "0,25 Вт/(м²·°С)"),
        ("0.00004", None, "4e-05"),
        ("250 мм", "мм", "250 мм"),
        ("True", None, "да"),
        ("REI60", None, "REI60"),
        (None, "m2", "не указано"),
    ],
)
def test_values_read_as_in_a_russian_document(
    value: str | None, unit: str | None, shown: str
) -> None:
    assert plain_value(value, unit) == shown


def test_width_is_thickness_only_where_it_is() -> None:
    assert field_words("Width", ifc_entity="IfcWallStandardCase") == "толщина"
    assert field_words("Width", ifc_entity="IfcDoor") == "ширина"
    assert kind_words("IFCWALLSTANDARDCASE").one == "Стена"
    assert kind_words("IfcUnheardOf").many == "элементов"


def _written(node: ast.AST | None, filling: str, names: Mapping[str, object]) -> str | None:
    """The text of a message with ``filling`` in place of every value."""

    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else filling
    if isinstance(node, ast.Name):
        value = names.get(node.id)
        return value if isinstance(value, str) else None
    if isinstance(node, ast.JoinedStr):
        parts = [
            _written(getattr(part, "value", None), filling, names)
            if isinstance(part, ast.FormattedValue)
            else _written(part, filling, names)
            for part in node.values
        ]
        return "".join(filling if part is None else part for part in parts)
    if isinstance(node, ast.IfExp):
        return _written(node.body, filling, names)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        sides = [_written(side, filling, names) for side in (node.left, node.right)]
        return None if sides == [None, None] else "".join(side or filling for side in sides)
    return None


def _records() -> Iterator[tuple[str, str, list[str]]]:
    """(place, rule, the message with two different fillings) of every finding in the code."""

    for path in sorted(_ROOT.rglob("*.py")):
        relative = path.relative_to(_ROOT)
        source = path.read_text(encoding="utf-8")
        if relative.parts[0] == "tools" or not any(call in source for call in _CALLS):
            continue
        module = importlib.import_module(".".join(("aerobim", *relative.with_suffix("").parts)))
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.Call) or getattr(node.func, "id", "") not in _CALLS:
                continue
            keywords = {item.arg: item.value for item in node.keywords}
            texts = [_written(keywords.get("message"), fill, vars(module)) for fill in ("3", "X1")]
            rule_id = _written(keywords.get("rule_id"), "X", vars(module)) or ""
            yield f"{relative.as_posix()}:{node.lineno}", rule_id, [text for text in texts if text]


def test_every_english_record_of_the_program_has_a_russian_sentence() -> None:
    english = 0
    silent: list[str] = []
    for where, rule_id, texts in _records():
        # A record that only repeats another one is judged where that one is written.
        if not texts or texts[0].removeprefix("[advisory-agent] ") == "3":
            continue
        if speaks_russian(texts[0]):
            continue
        english += 1
        said = [plain_essence(_issue(text, rule_id=rule_id)) for text in texts]
        if not any(sentence and speaks_russian(sentence) for sentence in said):
            silent.append(f"{where} {rule_id}: {texts[0][:120]}")
    assert english > 100, "the scan no longer sees the records"
    assert not silent, "English records a person would see as they are:\n" + "\n".join(silent)
