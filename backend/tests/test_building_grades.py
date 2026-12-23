"""Grades are compared by meaning: REI 90 satisfies a demand of REI 60."""

from __future__ import annotations

from pathlib import Path

import pytest
from customer_files import Item, model_file

from aerobim.domain.building_grades import (
    compare_fire_ratings,
    parse_concrete_class,
    parse_fire_rating,
)
from aerobim.domain.models import ComparisonOperator, ParsedRequirement, Severity
from aerobim.infrastructure.adapters.ifc_open_shell_validator import IfcOpenShellValidator

GE = ComparisonOperator.GREATER_OR_EQUAL
LE = ComparisonOperator.LESS_OR_EQUAL
EQ = ComparisonOperator.EQUALS


@pytest.mark.parametrize(
    ("observed", "required", "operator", "expected"),
    [
        ("REI 90", "REI60", GE, True),
        ("REI-60", "REI 60", GE, True),
        ("REI 60", "REI60", EQ, True),
        ("REI45", "REI60", GE, False),
        ("EI 90", "REI60", GE, False),
        ("REI 90", "EI60", GE, True),
        ("EIS 60", "EI 60", GE, True),
        ("REI90", "REI60", EQ, False),
        ("RЕI 60", "REI 60", EQ, True),  # the letter Е is Cyrillic
        ("60", "REI60", GE, None),
        ("F60", "REI60", GE, None),
        ("REI 120 / EI 60", "REI60", GE, None),
        ("нет данных", "REI60", GE, None),
    ],
)
def test_fire_ratings_are_ordered(
    observed: str, required: str, operator: ComparisonOperator, expected: bool | None
) -> None:
    assert compare_fire_ratings(observed, required, operator) is expected


def test_only_the_bearing_part_counts_for_columns_and_beams() -> None:
    have, need = parse_fire_rating("R 60"), parse_fire_rating("REI 45")
    assert have is not None and need is not None
    assert have.satisfies(need, bearing_only=True)
    assert not have.satisfies(need)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("B25", 25.0),
        ("Бетон В25 F150 W6", 25.0),  # the letter В is Cyrillic
        ("C20/25", 25.0),
        ("С30/37", 37.0),
        ("B7,5", 7.5),
        ("Арматура B500С", None),
        ("Кирпич М150", None),
        ("B25 или B30", None),
        ("ПГ-B10", None),
    ],
)
def test_concrete_class_is_the_cube_strength(text: str, expected: float | None) -> None:
    assert parse_concrete_class(text) == expected


def _findings(tmp_path: Path, item: Item, **rule: object) -> list[str]:
    path = model_file(tmp_path / "model.ifc", [item])
    requirement = ParsedRequirement(rule_id="R-1", ifc_entity="IfcWall", **rule)  # type: ignore[arg-type]
    issues = IfcOpenShellValidator().validate(path, [requirement])
    return [issue.message for issue in issues if issue.severity is not Severity.INFO]


def _wall(**properties: object) -> Item:
    return Item("IfcWall", "СТ-1", properties={"Pset_WallCommon": properties})


@pytest.mark.parametrize(
    ("rating", "broken"), [("REI 90", False), ("REI 60", False), ("REI 45", True)]
)
def test_a_better_wall_is_not_a_violation(tmp_path: Path, rating: str, broken: bool) -> None:
    findings = _findings(
        tmp_path,
        _wall(FireRating=rating),
        property_set="Pset_WallCommon",
        property_name="FireRating",
        operator=GE,
        expected_value="REI60",
    )
    assert bool(findings) is broken


@pytest.mark.parametrize(("transmittance", "broken"), [(0.25, False), (0.5, True), (5.0, True)])
def test_resistance_is_compared_with_transmittance(
    tmp_path: Path, transmittance: float, broken: bool
) -> None:
    """R 3.5 is demanded. U 0.25 means R 4, and U 5 means R 0.2."""

    findings = _findings(
        tmp_path,
        _wall(ThermalTransmittance=transmittance),
        property_set="Pset_WallCommon",
        property_name="ThermalTransmittance",
        operator=GE,
        expected_value="3.5",
        unit="m2K/W",
    )
    assert bool(findings) is broken
    assert not any("unit not recognized" in message for message in findings)
