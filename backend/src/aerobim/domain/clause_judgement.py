"""Whether one element of the model meets one sentence of the brief.

Both answers have three values. A wall that nobody marked as load-bearing is
neither inside nor outside of «несущие стены», and a missing rating is not a
violation. Turning «cannot tell» into yes or no is how false findings appear.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from enum import Enum

from aerobim.domain.building_grades import parse_concrete_class, parse_fire_rating
from aerobim.domain.mark_consistency import layer_sums
from aerobim.domain.mark_tables import ElementKind
from aerobim.domain.model_elements import ModelElement
from aerobim.domain.models import ComparisonOperator
from aerobim.domain.requirement_clauses import (
    GRADES,
    ClauseQuantity,
    ClauseSubject,
    RequirementClause,
    Trait,
)

_TOLERANCE = {
    ClauseQuantity.AREA: 0.005,
    ClauseQuantity.THERMAL_RESISTANCE: 0.005,
    ClauseQuantity.CONCRETE_CLASS: 0.0,
}
_LENGTH_TOLERANCE = 0.0005
# Areas are rounded and measured to finishes: a small shift from a plain value is a question.
_SMALL_AREA_SHARE = 0.01
_EPSILON = 1e-9
_ROOM_WORDS = {
    "спал": ("спал", "bedroom"),
    "кухн": ("кухн", "kitchen"),
    "сануз": ("сануз", "с/у", "санитарн"),
    "коридор": ("коридор", "corridor"),
    "ванн": ("ванн", "bathroom"),
}
_LIVING_WORDS = ("жил", "спал", "гостин", "детск", "bedroom", "living")
_WORD = re.compile(r"[^\W\d_]{3,}")
_BARRIER = re.compile(r"противопожарн")
_PARTITION = re.compile(r"перегород|partition")
_FINISH = re.compile(
    r"отделк|штукатурк|облицовк|утеплител|стяжк|(?<![а-я])пол(?:ы|а)?(?![а-я])|plaster|finish"
)
_PRIMARY_STRUCTURE = re.compile(r"\bстен|\bперекрыт|\bплит|\bwall|\bslab")
_NOT_FLOORS = frozenset({"ROOF", "LANDING", "BASESLAB", "PAVING", "SIDEWALK", "WEARING"})


class Verdict(Enum):
    MEETS = "meets"
    BREAKS = "breaks"
    QUESTION = "question"
    """The value is there, but only a person can tell whether it is allowed."""
    NO_VALUE = "no value"


def belongs(element: ModelElement, subject: ClauseSubject) -> bool | None:
    """Three answers: yes, no and «the model does not say»."""

    if element.kind is ElementKind.SLAB and element.traits.predefined in _NOT_FLOORS:
        return False
    answers = [_TRAIT_CHECKS[trait](element) for trait in sorted(subject.traits)]
    if subject.room:
        answers.append(_room_kind(element, subject.room))
    if any(answer is False for answer in answers):
        return False
    return None if any(answer is None for answer in answers) else True


def set_aside(element: ModelElement, subject: ClauseSubject) -> bool:
    """Finishes and partitions are walls and slabs in IFC. Nobody means them by «стены»."""

    if element.kind not in (ElementKind.WALL, ElementKind.SLAB):
        return False
    words = element.traits.words
    if _FINISH.search(words):
        # Primary structural/envelope elements often carry «с утеплителем», «с облицовкой»,
        # or «перекрытия пола» in their name; never silently drop them from checks.
        is_cladding = element.traits.predefined == "CLADDING"
        primary_carrier = (
            not is_cladding
            and (
                element.traits.load_bearing is True
                or element.traits.external is True
                or bool(_PRIMARY_STRUCTURE.search(words))
            )
            and (
                "с утеплител" in words
                or "с облицовк" in words
                or "перекрыт" in words
                or "плит" in words
                or "наружн" in words
            )
        )
        if not primary_carrier:
            return True
    meant = subject.traits & {Trait.PARTITION, Trait.INTERNAL}
    return element.kind is ElementKind.WALL and not meant and bool(_is_partition(element))


def _is_partition(element: ModelElement) -> bool | None:
    traits = element.traits
    if traits.predefined == "PARTITIONING" or _PARTITION.search(traits.words):
        return True
    return False if traits.load_bearing else None


def _is_barrier(element: ModelElement) -> bool | None:
    traits = element.traits
    if traits.compartment is not None:
        return traits.compartment
    if _BARRIER.search(traits.words):
        return True
    # Only a fire door has a rating of its own. A wall has one for being load-bearing.
    rated = element.kind is ElementKind.DOOR and parse_fire_rating(traits.fire_rating)
    return True if rated else None


def _is_internal(element: ModelElement) -> bool | None:
    external = element.traits.external
    return None if external is None else not external


def _is_living(element: ModelElement) -> bool | None:
    words = element.traits.words
    if not _WORD.search(words):
        return None
    if any(word in words for word in _LIVING_WORDS):
        return None if "кухн" in words else "нежил" not in words
    return False


_TRAIT_CHECKS: dict[Trait, Callable[[ModelElement], bool | None]] = {
    Trait.LOAD_BEARING: lambda element: element.traits.load_bearing,
    Trait.EXTERNAL: lambda element: element.traits.external,
    Trait.INTERNAL: _is_internal,
    Trait.FIRE_BARRIER: _is_barrier,
    Trait.PARTITION: _is_partition,
    Trait.LIVING: _is_living,
}


def _room_kind(element: ModelElement, room: str) -> bool | None:
    words = element.traits.words
    if not _WORD.search(words) and "с/у" not in words:
        return None
    stems = room.split("+")
    found = [any(word in words for word in _ROOM_WORDS.get(stem, (stem,))) for stem in stems]
    if not all(found):
        return False
    # «Кухня-гостиная» may follow the rule for kitchens or have one of its own.
    mixed = len(stems) == 1 and "кухн" in words and "гостин" in words
    return None if mixed else True


def verdict_of(element: ModelElement, clause: RequirementClause) -> Verdict:
    if clause.quantity is ClauseQuantity.FIRE_RATING:
        return _fire_verdict(element, clause)
    value = value_of(element, clause.quantity)
    if value is None or clause.number is None:
        return Verdict.NO_VALUE
    if clause.quantity is ClauseQuantity.THICKNESS and len(element.layers_m) > 1:
        return _layered_verdict(value, element.layers_m, clause)
    if element.kind is ElementKind.FLAT and element.traits.open_air_area_m2:
        whole = number_verdict(value + element.traits.open_air_area_m2, clause)
        heated = number_verdict(value, clause)
        return heated if heated is whole else Verdict.QUESTION
    return number_verdict(value, clause)


def number_verdict(value: float, clause: RequirementClause) -> Verdict:
    import math
    from decimal import Decimal

    from aerobim.domain.quantity import measured_delta, within_epsilon

    if not math.isfinite(value):
        return Verdict.BREAKS
    need = clause.number or 0.0
    if not math.isfinite(need):
        return Verdict.BREAKS
    allowed = _TOLERANCE.get(clause.quantity, _LENGTH_TOLERANCE) + _EPSILON
    delta = measured_delta(value, need)
    if delta is None:
        return Verdict.BREAKS
    if clause.operator is ComparisonOperator.GREATER_OR_EQUAL:
        return Verdict.MEETS if delta >= -Decimal(str(allowed)) else Verdict.BREAKS
    if clause.operator is ComparisonOperator.LESS_OR_EQUAL:
        return Verdict.MEETS if delta <= Decimal(str(allowed)) else Verdict.BREAKS
    if within_epsilon(value, need, allowed):
        return Verdict.MEETS
    small = clause.quantity is ClauseQuantity.AREA and abs(delta) <= Decimal(
        str(need * _SMALL_AREA_SHARE)
    )
    if small:
        return Verdict.QUESTION
    # «Толщина стены СТ-1 — 250 мм» is exact. «Высота помещений 3 м» allows more.
    exact = bool(clause.subject.marks) and clause.quantity not in GRADES
    return Verdict.BREAKS if delta < 0 or exact else Verdict.QUESTION


def _layered_verdict(total: float, layers: Sequence[float], clause: RequirementClause) -> Verdict:
    """The brief may mean the whole wall or the masonry alone."""

    whole = number_verdict(total, clause)
    parts = [number_verdict(part, clause) for part in layer_sums(layers)]
    if clause.operator is ComparisonOperator.EQUALS:
        return Verdict.MEETS if Verdict.MEETS in (whole, *parts) else whole
    if clause.operator is ComparisonOperator.LESS_OR_EQUAL:
        return whole if whole is Verdict.MEETS else Verdict.QUESTION
    if whole is Verdict.BREAKS:
        return whole
    single = any(number_verdict(layer, clause) is Verdict.MEETS for layer in layers)
    return Verdict.MEETS if single else Verdict.QUESTION


def _fire_verdict(element: ModelElement, clause: RequirementClause) -> Verdict:
    need = clause.rating
    have = parse_fire_rating(element.traits.fire_rating)
    if have is None or need is None:
        return Verdict.NO_VALUE
    frame = element.kind in (ElementKind.COLUMN, ElementKind.BEAM)
    if have.satisfies(need, bearing_only=frame):
        return Verdict.MEETS
    if have.minutes >= need.minutes and need.criteria - have.criteria == {"R"}:
        # R is set only for a wall that carries load.
        bearing = element.traits.load_bearing
        if element.kind is ElementKind.WALL and not bearing:
            return Verdict.MEETS if bearing is False else Verdict.QUESTION
    return Verdict.BREAKS


def value_of(element: ModelElement, quantity: ClauseQuantity) -> float | None:
    traits = element.traits
    if quantity is ClauseQuantity.AREA:
        return element.area_m2
    if quantity is ClauseQuantity.THICKNESS:
        return element.thickness_m
    if quantity is ClauseQuantity.HEIGHT:
        return traits.height.value if traits.height else None
    if quantity is ClauseQuantity.WIDTH:
        return traits.width.value if traits.width else None
    if quantity is ClauseQuantity.CONCRETE_CLASS:
        return parse_concrete_class(traits.concrete)
    import math

    u_val = traits.transmittance
    if u_val is None or not math.isfinite(u_val) or u_val <= 0:
        return None
    resistance = 1.0 / u_val
    return resistance if math.isfinite(resistance) else None


def source_of(element: ModelElement, clause: RequirementClause) -> str:
    traits = element.traits
    measure = {
        ClauseQuantity.HEIGHT: traits.height,
        ClauseQuantity.WIDTH: traits.width,
    }.get(clause.quantity)
    if measure is not None:
        return measure.source
    if clause.quantity is ClauseQuantity.AREA:
        return element.area_source
    if clause.quantity is ClauseQuantity.THICKNESS:
        return element.thickness_source
    return ""


__all__ = [
    "Verdict",
    "belongs",
    "number_verdict",
    "set_aside",
    "source_of",
    "value_of",
    "verdict_of",
]
