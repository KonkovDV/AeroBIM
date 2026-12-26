"""Grades that project texts write in letters: fire resistance and concrete class.

«REI 60», «REI60» and «REI-60» are one rating, and a wall rated REI 90 satisfies
a demand of REI 60. A comparison of the labels gets both wrong.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from aerobim.domain.label_identity import fold_homoglyphs
from aerobim.domain.models import ComparisonOperator

# R: bearing capacity, E: integrity, I: insulation, W: radiation, S: smoke.
_FIRE_RATING = re.compile(r"(?<![A-Z0-9])(R?E?I?W?S?)[ -]?(\d{2,3})(?![\d.,]*\d)")
_CUBE_CLASS = re.compile(r"(?<![A-Z0-9-])B ?(\d{1,3}(?:[.,]\d)?)(?!\d)")
_CYLINDER_CLASS = re.compile(r"(?<![A-Z0-9-])L?C ?\d{1,3}/(\d{1,3})(?!\d)")
# B500 is a class of reinforcement, not of concrete.
_STRONGEST_CONCRETE = 150.0


@dataclass(frozen=True)
class FireRating:
    criteria: frozenset[str]
    minutes: int

    def satisfies(self, required: FireRating, *, bearing_only: bool = False) -> bool:
        """``bearing_only`` is for columns and beams: only R is set for them."""

        demanded = required.criteria
        if bearing_only and "R" in demanded:
            demanded = frozenset("R")
        return demanded <= self.criteria and self.minutes >= required.minutes


def _plain(text: str) -> str:
    normalized = (
        fold_homoglyphs(text.upper()).replace("–", "-").replace("—", "-").replace("\u2011", "-")
    )
    return " ".join(normalized.split())


def parse_fire_rating(text: str) -> FireRating | None:
    """The only rating of a label. None for «60 min», «F60» and two different ratings."""

    found = {
        FireRating(frozenset(letters), int(minutes))
        for letters, minutes in _FIRE_RATING.findall(_plain(text))
        if letters and set(letters) & set("REI")
    }
    return found.pop() if len(found) == 1 else None


def parse_concrete_class(text: str) -> float | None:
    """Cube strength class: 25 for «B25», «Бетон В25 F150» and «C20/25»."""

    plain = _plain(text)
    found = {
        float(number.replace(",", "."))
        for pattern in (_CUBE_CLASS, _CYLINDER_CLASS)
        for number in pattern.findall(plain)
    }
    found = {number for number in found if number <= _STRONGEST_CONCRETE}
    return found.pop() if len(found) == 1 else None


def compare_fire_ratings(observed: str, expected: str, operator: ComparisonOperator) -> bool | None:
    """None when one of the labels is not a rating: it is compared as text."""

    have, need = parse_fire_rating(observed), parse_fire_rating(expected)
    if have is None or need is None:
        return None
    if operator is ComparisonOperator.GREATER_OR_EQUAL:
        return have.satisfies(need)
    if operator is ComparisonOperator.LESS_OR_EQUAL:
        return need.satisfies(have)
    return have == need


__all__ = [
    "FireRating",
    "compare_fire_ratings",
    "parse_concrete_class",
    "parse_fire_rating",
]
