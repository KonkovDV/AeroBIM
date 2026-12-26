"""Properties of a model element that a design brief speaks about in words.

The names are the ones of the IFC standard, of the Moscow property sets and of
the Russian and English versions of Revit.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from aerobim.domain.mark_tables import ElementKind, is_mark
from aerobim.domain.model_elements import ElementTraits, Measure, first_mark

type Properties = Mapping[str, Mapping[str, Any]]

_FIRE_RATING = ("firerating", "rus_firerating", "предел огнестойкости", "огнестойкость")
_STRENGTH_CLASS = ("strengthclass", "rus_strengthclass", "класс бетона")
_TRANSMITTANCE = ("thermaltransmittance",)
_LOAD_BEARING = ("loadbearing", "rus_loadbearing", "несущие конструкции", "structural")
_EXTERNAL = ("isexternal",)
_COMPARTMENT = ("compartmentation",)
_MARKS = ("марка", "mark", "type mark", "маркировка типоразмера", "rus_position")
_YES = frozenset({"true", "да", "yes", ".t.", "1"})
_NO = frozenset({"false", "нет", "no", ".f.", "0"})
_CLEAR_HEIGHT = ("FinishCeilingHeight", "Height")
_ROOM_HEIGHT_NAMES = (
    "rus_finishceilingheight",
    "высота помещения",
    "полная высота",
    "unbounded height",
    "rus_height",
)
_QUANTITY_SETS = {
    ElementKind.ROOM: ("Qto_SpaceBaseQuantities", "BaseQuantities"),
    ElementKind.DOOR: ("Qto_DoorBaseQuantities", "BaseQuantities"),
    ElementKind.WINDOW: ("Qto_WindowBaseQuantities", "BaseQuantities"),
}
_OPENINGS = frozenset({ElementKind.DOOR, ElementKind.WINDOW})
_CAST = frozenset({ElementKind.WALL, ElementKind.SLAB, ElementKind.COLUMN, ElementKind.BEAM})
_METRES_BELOW = 30.0
_METRIC_SCALES = (1.0, 0.1, 0.01, 0.001)
# «Базовая стена:СТ-1:345678»: the last part is the number of the element in Revit.
_ELEMENT_NUMBER = re.compile(r":\d{4,}$")


def read_traits(
    item: Any, kind: ElementKind, psets: Properties, length_scale: float
) -> ElementTraits:
    from ifcopenshell.util.element import get_predefined_type, get_type

    values = _by_name(psets)
    names = [_text(getattr(item, field, None)) for field in ("Name", "LongName", "ObjectType")]
    names.append(_text(getattr(get_type(item), "Name", None)))
    return ElementTraits(
        label=_label(kind, names, values),
        words=" ".join(filter(None, names)).casefold().replace("ё", "е"),
        predefined=_text(get_predefined_type(item)).upper(),
        height=_height(item, kind, psets, values, length_scale),
        width=_opening_size(item, kind, "OverallWidth", "Width", psets, length_scale),
        fire_rating=_first_text(values, _FIRE_RATING),
        concrete=_concrete(item, values) if kind in _CAST else "",
        transmittance=_first_number(values, _TRANSMITTANCE),
        load_bearing=_flag(values, _LOAD_BEARING),
        external=_flag(values, _EXTERNAL),
        compartment=_flag(values, _COMPARTMENT),
    )


def _by_name(psets: Properties) -> dict[str, list[tuple[str, Any]]]:
    values: dict[str, list[tuple[str, Any]]] = {}
    for set_name, properties in psets.items():
        for name, value in properties.items():
            if value is not None and not isinstance(value, dict):
                key = str(name).strip().casefold()
                values.setdefault(key, []).append((f"{set_name}.{name}", value))
    return values


def _text(value: object) -> str:
    return "" if value is None else str(value).strip()


def _first_text(values: Mapping[str, list[tuple[str, Any]]], names: Iterable[str]) -> str:
    return next(
        (
            text
            for name in names
            for _source, value in values.get(name, ())
            if (text := _text(value))
        ),
        "",
    )


def _number(value: object) -> float | None:
    import math

    if isinstance(value, str):
        try:
            value = float(value.strip().replace(",", "."))
        except ValueError:
            return None
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not math.isfinite(float(value))
        or value <= 0
    ):
        return None
    return float(value)


def _first_number(
    values: Mapping[str, list[tuple[str, Any]]], names: Iterable[str]
) -> float | None:
    numbers = (_number(value) for name in names for _source, value in values.get(name, ()))
    return next((number for number in numbers if number is not None), None)


def _flag(values: Mapping[str, list[tuple[str, Any]]], names: Iterable[str]) -> bool | None:
    for name in names:
        for _source, value in values.get(name, ()):
            text = _text(value).casefold()
            if text in _YES or text in _NO:
                return text in _YES
    return None


def _label(kind: ElementKind, names: list[str], values: Mapping[str, list[tuple[str, Any]]]) -> str:
    name, long_name, _object_type, type_name = names
    if kind in (ElementKind.ROOM, ElementKind.FLAT):
        extra = long_name if long_name.casefold() != name.casefold() else ""
        return f"{name} ({extra})" if name and extra else name or extra
    for mark in _MARKS:
        for _source, value in values.get(mark, ()):
            if is_mark(text := _text(value)):
                return text
    plain = _ELEMENT_NUMBER.sub("", name)
    return first_mark((plain, type_name)) or type_name or plain


def _height(
    item: Any,
    kind: ElementKind,
    psets: Properties,
    values: Mapping[str, list[tuple[str, Any]]],
    length_scale: float,
) -> Measure | None:
    if kind is not ElementKind.ROOM:
        return _opening_size(item, kind, "OverallHeight", "Height", psets, length_scale)
    # The clear height comes first: the full one includes the floor and the ceiling.
    for name in _CLEAR_HEIGHT:
        for set_name in _QUANTITY_SETS[kind]:
            number = _number((psets.get(set_name) or {}).get(name))
            if number is not None:
                return Measure(number * length_scale, f"{set_name}.{name}")
    for name in _ROOM_HEIGHT_NAMES:
        for source, value in values.get(name, ()):
            if (number := _number(value)) is not None:
                return Measure(number * _guessed_scale(number, length_scale), source)
    return None


def _guessed_scale(number: float, length_scale: float) -> float:
    """A property often has no unit of its own. No room is thirty metres high."""

    if length_scale not in _METRIC_SCALES:
        return length_scale
    return 1.0 if number < _METRES_BELOW else 0.001


def _opening_size(
    item: Any,
    kind: ElementKind,
    attribute: str,
    quantity: str,
    psets: Properties,
    length_scale: float,
) -> Measure | None:
    if kind not in _OPENINGS:
        return None
    number = _number(getattr(item, attribute, None))
    if number is not None:
        return Measure(number * length_scale, attribute)
    for set_name in _QUANTITY_SETS[kind]:
        number = _number((psets.get(set_name) or {}).get(quantity))
        if number is not None:
            return Measure(number * length_scale, f"{set_name}.{quantity}")
    return None


def _concrete(item: Any, values: Mapping[str, list[tuple[str, Any]]]) -> str:
    from ifcopenshell.util.element import get_materials

    stated = _first_text(values, _STRENGTH_CLASS)
    if stated:
        return stated
    return "; ".join(dict.fromkeys(_text(material.Name) for material in get_materials(item)))


__all__ = ["read_traits"]
