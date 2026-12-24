"""Sentences of design briefs: which are read as requirements and which are left for a person."""

from __future__ import annotations

import time

import pytest

from aerobim.domain.mark_tables import ElementKind
from aerobim.domain.models import ComparisonOperator, RequirementSource, RuleScope, SourceKind
from aerobim.domain.requirement_clauses import (
    RequirementClause,
    Trait,
    read_clauses,
    requirement_of,
    subject_words,
)


def _shown(clause: RequirementClause) -> str:
    value = clause.number if clause.rating is None else clause.rating.minutes
    sign = {"gte": "≥", "lte": "≤", "eq": "="}[clause.operator.value]
    kinds = "+".join(sorted(clause.subject.kinds))
    return f"{kinds} {clause.quantity} {sign} {round(value or 0.0, 4):g}"


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ("4.1 Площадь жилых помещений должна быть не менее 18.5 м2.", ["room area ≥ 18.5"]),
        ("4.2 Общая площадь квартиры 101 должна быть не менее 42 м2.", ["flat area ≥ 42"]),
        ("4.3 Высота помещений — от 2.7 м.", ["room height ≥ 2.7"]),
        ("4.4 Противопожарные стены — REI60.", ["wall fire-rating ≥ 60"]),
        (
            "5.2 Несущие стены — бетон B25, толщина не менее 200 мм.",
            ["wall concrete = 25", "wall thickness ≥ 0.2"],
        ),
        ("Помещение 215 — площадь 34,5 м²", ["room area = 34.5"]),
        ("Площадь санузла не более 5 м²", ["room area ≤ 5"]),
        ("Помещение ROOM-101 должно иметь площадь не менее 42 м2.", ["room area ≥ 42"]),
        ("Толщина наружных стен — 510 мм", ["wall thickness = 0.51"]),
        ("толщина плиты-220 мм", ["slab thickness = 0.22"]),
        ("Высота жилых комнат 2,7 м и более", ["room height ≥ 2.7"]),
        ("Плита ПП-2 толщиной 180 мм", ["slab thickness = 0.18"]),
        ("Предел огнестойкости двери Д-5 — EI 60", ["door fire-rating ≥ 60"]),
        ("Двери шириной 900 мм и высотой 2100 мм.", ["door width = 0.9", "door height = 2.1"]),
        ("Класс бетона колонн не ниже B35", ["column concrete ≥ 35"]),
        ("Сопротивление теплопередаче окон не менее 0,65 м2·К/Вт", ["window thermal ≥ 0.65"]),
        (
            "Площадь кухни не менее 8 м², санузла — не менее 3,8 м²",
            ["room area ≥ 8", "room area ≥ 3.8"],
        ),
        ("Толщина стен и перегородок не менее 80 мм", ["wall thickness ≥ 0.08"] * 2),
        (
            "Толщина внутренних несущих стен ≥ 200 мм (СП 70.13330.2012, п. 5.2)",
            ["wall thickness ≥ 0.2"],
        ),
        ("External walls thickness shall be not less than 300 mm", ["wall thickness ≥ 0.3"]),
        ("Двери шириной менее 900 мм не допускаются.", ["door width ≥ 0.9"]),
        ("Запрещаются окна шире 1,5 м.", ["window width ≤ 1.5"]),
        ("Стены не тоньше 200 мм", ["wall thickness ≥ 0.2"]),
        ("Двери не уже 900 мм и высотой 2100 мм", ["door width ≥ 0.9", "door height = 2.1"]),
        ("Ширина дверных блоков ДГ-1 от 900 мм", ["door width ≥ 0.9"]),
        ("Ширина дверей в свету не менее 900 мм", ["door width ≥ 0.9"]),
        ("Для стен марки СТ-1 принять предел огнестойкости REI 90", ["wall fire-rating ≥ 90"]),
        ("Степень огнестойкости стен СТ-1 не ниже REI 90", ["wall fire-rating ≥ 90"]),
        ("Стены СТ-1 должны соответствовать REI 90", ["wall fire-rating ≥ 90"]),
        ("Наружные стены: R не менее 3,2 м²·°С/Вт", ["wall thermal ≥ 3.2"]),
        ("R0 наружных стен не менее 3,2 м²·К/Вт", ["wall thermal ≥ 3.2"]),
        # A required value is a limit: a warmer wall is not a violation.
        ("Требуемое сопротивление теплопередаче стен 3,2 м²·°С/Вт", ["wall thermal ≥ 3.2"]),
        (
            "Коэффициент теплопередачи наружных стен не более 0,31 Вт/(м²·°С)",
            ["wall transmittance ≤ 0.31"],
        ),
        ("Коэффициент теплопередачи окон 1,4 Вт/(м²·К)", ["window transmittance ≤ 1.4"]),
    ],
)
def test_ordinary_sentence_is_read(sentence: str, expected: list[str]) -> None:
    scan = read_clauses(sentence)

    assert [_shown(clause) for clause in scan.clauses] == expected
    assert not scan.rest.strip()


@pytest.mark.parametrize(
    "sentence",
    [
        # A word that narrows the subject must not be skipped.
        "Стены подвала толщиной не менее 400 мм",
        "Стены из кирпича толщиной 380 мм",
        "Предел огнестойкости стен лестничных клеток не менее REI 120",
        "Лестничные клетки — стены REI 150, двери EI 60.",
        "Стены помещения 101 — REI 60",
        "Стены, кроме перегородок, REI 60",
        "Стены толщиной не менее 200 мм не допускаются",
        "Двери шириной 800 мм не допускаются",
        "Двери уже 900 мм",
        "Высота дверей не уже 900 мм",
        # The model does not show which doors stand on the escape routes.
        "Ширина дверей на путях эвакуации не менее 0,9 м",
        "Сопротивление теплопередаче стен в свету 3,2 м²·°С/Вт",
        "Толщина стен в осях 1-5 не менее 200 мм",
        # The value belongs to something else.
        "Толщина защитного слоя бетона не менее 30 мм",
        "Толщина стяжки 50 мм",
        "Площадь остекления не менее 2 м²",
        "Ширина коридоров не менее 1,4 м",
        "Бетон В25 W6 F150",
        # More than one reading.
        "Толщина стен от 200 до 250 мм",
        "Толщина стен 200 мм или 250 мм",
        "Общая площадь помещений не менее 500 м²",
        "Площадь помещений не менее 8 м²",
        "Стены из бетона толщиной 200 мм",
        "Помещение 101, кухня: площадь не менее 10 м²",
        "Стены — REI 60, двери",
        # No value at all.
        "Двери эвакуационных выходов должны иметь маркировку пожарной безопасности.",
        "Площадь помещения должна соответствовать экспликации",
    ],
)
def test_unclear_sentence_is_left_for_a_person(sentence: str) -> None:
    scan = read_clauses(sentence)

    assert scan.clauses == ()
    assert scan.rest == sentence


def test_understood_sentence_leaves_the_rest_of_its_line() -> None:
    text = "Общие указания.\n\nВысота помещений не менее 2,7 м. Окна открываются внутрь.\n№ | a | b"

    scan = read_clauses(text)

    assert [clause.line for clause in scan.clauses] == [3]
    assert scan.rest.splitlines() == [
        "Общие указания.",
        "",
        "Окна открываются внутрь.",
        "№ | a | b",
    ]


def test_subject_keeps_marks_traits_and_rooms() -> None:
    [walls] = read_clauses("Толщина внутренних несущих стен 200 мм").clauses
    [rooms] = read_clauses("Помещения 101, 102 и 103 — не менее 12 м²").clauses
    [kitchen] = read_clauses("Площадь кухни — не менее 10 м²").clauses
    [mark] = read_clauses("СТ-1: толщина 250 мм").clauses

    assert walls.subject.traits == {Trait.LOAD_BEARING, Trait.INTERNAL}
    assert rooms.subject.marks == ("101", "102", "103")
    assert mark.subject.kinds == frozenset()
    assert [subject_words(item.subject) for item in (walls, rooms, kitchen, mark)] == [
        "несущие внутренние стены",
        "101, 102, 103",
        "кухни",
        "СТ-1",
    ]


def test_bare_value_and_bound_are_told_apart() -> None:
    [bare] = read_clauses("Толщина стен 200 мм").clauses
    [bound] = read_clauses("Толщина стен не менее 200 мм").clauses

    assert (bare.plain, bare.operator) == (True, ComparisonOperator.EQUALS)
    assert (bound.plain, bound.operator) == (False, ComparisonOperator.GREATER_OR_EQUAL)


@pytest.mark.parametrize(
    "sentence",
    ["Ширина дверей в свету не менее 900 мм", "Двери шириной не менее 900 мм в свету"],
)
def test_clear_width_is_kept_apart_from_the_width_of_the_frame(sentence: str) -> None:
    [clear] = read_clauses(sentence).clauses
    [frame] = read_clauses("Ширина дверей не менее 900 мм").clauses

    assert clear.clear
    assert not frame.clear


def test_clause_becomes_a_row_of_the_requirement_list() -> None:
    source = RequirementSource(text="x", source_kind=SourceKind.TECHNICAL_SPECIFICATION)
    [area] = read_clauses("Площадь кухни — не менее 10,5 м²").clauses
    [fire] = read_clauses("Предел огнестойкости колонн — не менее R 120").clauses

    row = requirement_of(area, source, rule_id="tz-area-001")
    grade = requirement_of(fire, source, rule_id="tz-fire-001")

    assert (row.ifc_entity, row.property_name, row.target_ref) == (
        "IFCSPACE",
        "NetFloorArea",
        "кухни",
    )
    assert (row.expected_value, row.unit, row.rule_scope) == ("10.5", "м2", RuleScope.IFC_QUANTITY)
    assert row.evidence_text == "Площадь кухни — не менее 10,5 м²"
    assert (grade.ifc_entity, grade.expected_value, grade.unit) == ("IFCCOLUMN", "R 120", None)


def test_long_and_hostile_text_is_read_in_bounded_time() -> None:
    lines = ["стен " * 20_000, "1 " * 20_000, "а" * 100_000, "п. 1.1.1.1" * 5_000]
    started = time.perf_counter()

    scan = read_clauses("\n".join([*lines, "Толщина стен 200 мм"]))

    assert time.perf_counter() - started < 5.0
    assert [clause.line for clause in scan.clauses] == [5]


def test_columns_and_beams_share_one_value() -> None:
    clauses = read_clauses("Колонны и балки: предел огнестойкости R 90").clauses

    assert [clause.subject.kinds for clause in clauses] == [
        {ElementKind.COLUMN},
        {ElementKind.BEAM},
    ]
