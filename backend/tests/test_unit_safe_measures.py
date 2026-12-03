"""RTA-05, RTA-07, RTA-11: a unit keeps its prefix, readings compare in SI, inf passes nothing."""

from __future__ import annotations

import math

import pytest

from aerobim.domain.drawing_measure_disagree import disagreeing_drawing_measures
from aerobim.domain.models import DrawingAnnotation
from aerobim.domain.quantity import (
    greater_or_equal_within,
    less_or_equal_within,
    parse_quantity,
    si_scale,
    spans_overlap,
    within_epsilon,
)

# Spelling -> (UCUM code, dimension), or None when the spelling cannot tell
# milli from mega. Written from GOST 8.417, not from the registry.
SPELLINGS: dict[str, tuple[str, str] | None] = {
    "мПа": ("mPa", "pressure"),
    "МПа": ("MPa", "pressure"),
    "mPa": ("mPa", "pressure"),
    "MPa": ("MPa", "pressure"),
    "МПА": None,
    "мпа": None,
    "mpa": None,
    "MPA": None,
    "кПа": ("kPa", "pressure"),
    "КПА": ("kPa", "pressure"),
    "Па": ("Pa", "pressure"),
    "ПА": ("Pa", "pressure"),
    "мН": ("mN", "force"),
    "МН": ("MN", "force"),
    "Мн": None,
    "мн": None,
    "кН": ("kN", "force"),
    "КН": ("kN", "force"),
    "Н": ("N", "force"),
    "мм": ("mm", "length"),
    "mm": ("mm", "length"),
    "Мм": None,
    "ММ": None,
    "MM": None,
    "м": ("m", "length"),
    "М": ("m", "length"),
    "м2": ("m2", "area"),
    "М2": ("m2", "area"),
    "м³": ("m3", "volume"),
    "кН/м2": ("kN/m2", "pressure"),
}


@pytest.mark.parametrize(("spelling", "expected"), sorted(SPELLINGS.items()))
def test_each_spelling_keeps_its_prefix_or_stays_unknown(
    spelling: str, expected: tuple[str, str] | None
) -> None:
    quantity = parse_quantity(1.0, spelling)
    if expected is None:
        assert quantity.si_value is None, spelling
        assert si_scale(spelling) is None
        return
    assert (quantity.ucum_code, quantity.dimension) == expected


def test_milli_and_mega_never_meet() -> None:
    for milli, mega in (("мПа", "МПа"), ("мН", "МН"), ("mPa", "MPa"), ("mN", "MN")):
        small, large = parse_quantity(1.0, milli).si_value, parse_quantity(1.0, mega).si_value
        assert small is not None and large is not None
        assert large / small == pytest.approx(1e9)


NON_FINITE = (math.inf, -math.inf, math.nan)


@pytest.mark.parametrize("bad", NON_FINITE)
@pytest.mark.parametrize(
    "predicate", [within_epsilon, greater_or_equal_within, less_or_equal_within]
)
def test_non_finite_input_satisfies_no_tolerance_check(predicate: object, bad: float) -> None:
    check = predicate  # type: ignore[assignment]
    assert check(bad, 100.0, 0.1) is False  # type: ignore[operator]
    assert check(100.0, bad, 0.1) is False  # type: ignore[operator]
    assert check(100.0, 100.0, bad) is False  # type: ignore[operator]


def test_open_spans_still_overlap() -> None:
    # Two minimums are compatible; cross-document checks build [30, inf).
    assert spans_overlap(30.0, math.inf, 0.1) is True
    assert spans_overlap(-math.inf, 5.0, 0.1) is True
    assert spans_overlap(math.inf, 5.0, 0.1) is False
    assert spans_overlap(50.0, 40.0, 1.0) is False
    assert spans_overlap(40.5, 40.0, 1.0) is True
    assert spans_overlap(math.nan, 5.0, 0.1) is False
    assert spans_overlap(1.0, 5.0, math.inf) is False


def _reading(annotation_id: str, sheet: str, value: str, unit: str) -> DrawingAnnotation:
    return DrawingAnnotation(annotation_id, sheet, "WALL-01", "cover", value, unit)


@pytest.mark.parametrize(
    ("left", "right"),
    [
        (("30", "мм"), ("0.04", "м")),
        (("30", "мм"), ("40", "mm")),
        (("30", "мм"), ("4", "см")),
        (("30", "foo"), ("40", "foo")),
    ],
)
def test_one_measure_two_values_warns_whatever_the_spelling(
    left: tuple[str, str], right: tuple[str, str]
) -> None:
    issues = disagreeing_drawing_measures(
        [_reading("a1", "S-1", *left), _reading("a2", "S-2", *right)]
    )
    assert len(issues) == 1


@pytest.mark.parametrize(
    ("left", "right"),
    [
        (("30", "мм"), ("0.03", "м")),
        (("30", "мм"), ("3", "см")),
        (("30", "мм"), ("30,0", "mm")),
        (("90", "deg"), ("1.5707963267949", "rad")),
        (("30", "foo"), ("40", "bar")),
    ],
)
def test_one_value_in_two_spellings_is_quiet(left: tuple[str, str], right: tuple[str, str]) -> None:
    assert not disagreeing_drawing_measures(
        [_reading("a1", "S-1", *left), _reading("a2", "S-2", *right)]
    )


def test_mixed_units_are_printed_and_one_unit_keeps_the_old_message() -> None:
    mixed = disagreeing_drawing_measures(
        [_reading("a1", "S-1", "30", "мм"), _reading("a2", "S-2", "0.04", "м")]
    )
    assert "30 мм (S-1); 0.04 м (S-2)" in mixed[0].message
    assert mixed[0].unit is None
    same = disagreeing_drawing_measures(
        [_reading("a1", "S-1", "30", "мм"), _reading("a2", "S-2", "40", "мм")]
    )
    assert "30 (S-1); 40 (S-2)" in same[0].message
    assert same[0].unit == "мм"
