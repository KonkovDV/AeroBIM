"""Walls, slabs, rooms, doors and other elements of a model with marks and sizes.

A mark lives in different places: in the name, in the name of the type or in a
property the authoring tool wrote. The source of every size is kept, because a
thickness summed from material layers is not the exported quantity.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from aerobim.domain.mark_tables import ElementKind, mark_key
from aerobim.domain.model_elements import (
    ElementTraits,
    ModelElement,
    keys_of_marks,
    keys_of_names,
)
from aerobim.infrastructure.adapters.ifc_element_traits import read_traits
from aerobim.infrastructure.adapters.ifc_file_open import open_ifc_session

_IFC_CLASSES = {
    ElementKind.WALL: "IfcWall",
    ElementKind.SLAB: "IfcSlab",
    ElementKind.ROOM: "IfcSpace",
    ElementKind.DOOR: "IfcDoor",
    ElementKind.WINDOW: "IfcWindow",
    ElementKind.COLUMN: "IfcColumn",
    ElementKind.BEAM: "IfcBeam",
}
_QUANTITY_SETS = {
    ElementKind.WALL: ("Qto_WallBaseQuantities", "BaseQuantities"),
    ElementKind.SLAB: ("Qto_SlabBaseQuantities", "BaseQuantities"),
    ElementKind.ROOM: ("Qto_SpaceBaseQuantities", "BaseQuantities", "GSA Space Areas"),
}
_AREA_QUANTITIES = ("NetFloorArea", "GrossFloorArea", "GSA BIM Area")
# Names are the ones Revit, ArchiCAD, Renga and the Moscow property sets write.
_INSTANCE_MARKS = frozenset({"марка", "mark", "марка стены", "reference"})
_TYPE_MARKS = frozenset(
    {"type mark", "маркировка типоразмера", "adsk_марка", "adsk_позиция", "позиция", "rus_position"}
)
_ROOM_NUMBERS = frozenset({"номер", "номер помещения", "number", "room number", "rus_number"})
_THICKNESS_NAMES = {
    ElementKind.WALL: frozenset(
        {"толщина", "общая толщина", "толщина стены", "adsk_толщина стены", "rus_thickness"}
        | {"ширина", "width"}
    ),
    ElementKind.SLAB: frozenset({"толщина", "общая толщина", "thickness", "rus_thickness"}),
}
_AREA_NAMES = frozenset({"площадь", "area", "rus_area"})
_METRES_BELOW = 3.0
_FLAT = re.compile(r"квартир|\bкв\.|apartment|\bflat\b", re.IGNORECASE)
_FLAT_NUMBERS = frozenset({"номер квартиры", "adsk_номер квартиры", "apartment number"})
_OPEN_AIR = re.compile(r"балкон|лоджи|террас|веранд|balcon|loggia|terrace", re.IGNORECASE)


class IfcMarkedElementReader:
    """Implements ``MarkedElementReader``."""

    def read(self, ifc_path: Path, kinds: Iterable[ElementKind]) -> tuple[ModelElement, ...]:
        if not ifc_path.exists():
            raise FileNotFoundError(ifc_path)
        with open_ifc_session(ifc_path) as session:
            return marked_elements(session.model, kinds)


def marked_elements(model: Any, kinds: Iterable[ElementKind]) -> tuple[ModelElement, ...]:
    """Read the elements of an open model."""

    wanted = set(kinds)
    length_scale = _unit_scale(model, "LENGTHUNIT")
    has_areas = bool(wanted & {ElementKind.ROOM, ElementKind.FLAT})
    area_scale = _unit_scale(model, "AREAUNIT") if has_areas else 1.0
    elements = [
        _element(item, kind, length_scale, area_scale)
        for kind in sorted(wanted - {ElementKind.FLAT})
        for item in _items(model, _IFC_CLASSES[kind])
        if getattr(item, "GlobalId", None)
    ]
    if ElementKind.FLAT in wanted:
        elements.extend(_flats(model, area_scale))
    return tuple(elements)


def _unit_scale(model: Any, unit: str) -> float:
    """Factor to metres or square metres. An unknown unit is an error, not a one."""

    import math

    from ifcopenshell.util.unit import calculate_unit_scale

    try:
        scale = float(calculate_unit_scale(model, unit))
    except Exception as exc:
        raise RuntimeError(f"{unit} scale NOT_VERIFIED") from exc
    if not math.isfinite(scale) or scale <= 0:
        raise RuntimeError(f"{unit} scale NOT_VERIFIED")
    return scale


def _items(model: Any, ifc_class: str) -> tuple[Any, ...]:
    try:
        return tuple(model.by_type(ifc_class))
    except RuntimeError:
        # The schema of this file has no such class.
        return ()


def _element(item: Any, kind: ElementKind, length_scale: float, area_scale: float) -> ModelElement:
    from ifcopenshell.util.element import get_psets

    psets = get_psets(item)
    layers: tuple[float, ...] = ()
    thickness, thickness_source = None, ""
    area, area_source = None, ""
    if kind in _THICKNESS_NAMES:
        layers = _material_layers(item, length_scale)
        thickness, thickness_source = _thickness(item, kind, psets, layers, length_scale)
    elif kind is ElementKind.ROOM:
        area, area_source = _area(psets, area_scale)
    return ModelElement(
        global_id=str(item.GlobalId),
        kind=kind,
        ifc_entity=str(item.is_a()).upper(),
        name=_text(getattr(item, "Name", None)),
        keys=frozenset(_keys(item, kind, psets)),
        thickness_m=thickness,
        thickness_source=thickness_source,
        layers_m=layers,
        area_m2=area,
        area_source=area_source,
        traits=read_traits(item, kind, psets, length_scale),
    )


def _flats(model: Any, area_scale: float) -> list[ModelElement]:
    """Flats are zones, or a number that several rooms share, or one space each."""

    zones = [
        (zone, _text(zone.Name) or _text(getattr(zone, "LongName", None)), _members(zone))
        for zone in _items(model, "IfcZone")
        if _FLAT.search(f"{zone.Name} {getattr(zone, 'LongName', '')} {zone.ObjectType}")
    ]
    if not zones:
        numbered: dict[str, list[Any]] = {}
        for room in _items(model, "IfcSpace"):
            if number := _flat_number(room):
                numbered.setdefault(number, []).append(room)
        zones = [(rooms[0], number, rooms) for number, rooms in numbered.items()]
    if not zones:
        zones = [
            (room, name, [room])
            for room in _items(model, "IfcSpace")
            if _FLAT.search(name := f"{_text(room.LongName)} {_text(room.Name)}".strip())
        ]
    return [_flat(owner, name, rooms, area_scale) for owner, name, rooms in zones]


def _members(zone: Any) -> list[Any]:
    relations = [*(getattr(zone, "IsGroupedBy", None) or ())]
    return [
        item for relation in relations for item in relation.RelatedObjects if item.is_a("IfcSpace")
    ]


def _flat_number(room: Any) -> str:
    from ifcopenshell.util.element import get_psets

    for properties in get_psets(room, psets_only=True).values():
        for name, value in properties.items():
            if str(name).strip().casefold() in _FLAT_NUMBERS and _text(value):
                return _text(value)
    return ""


def _flat(owner: Any, name: str, rooms: Iterable[Any], area_scale: float) -> ModelElement:
    from ifcopenshell.util.element import get_psets

    heated, open_air, complete, source = 0.0, 0.0, True, ""
    for room in rooms:
        area, area_source = _area(get_psets(room), area_scale)
        if area is None:
            complete = False
        elif _OPEN_AIR.search(f"{_text(room.Name)} {_text(getattr(room, 'LongName', None))}"):
            open_air += area
        else:
            heated, source = heated + area, area_source
    digits = re.findall(r"\d+[\w.-]*", name)
    return ModelElement(
        global_id=str(owner.GlobalId),
        kind=ElementKind.FLAT,
        ifc_entity=str(owner.is_a()).upper(),
        name=name,
        keys=frozenset(keys_of_marks([name, *digits], numbers=True)),
        area_m2=heated if complete and heated else None,
        area_source=source,
        traits=ElementTraits(label=name, words=name.casefold(), open_air_area_m2=open_air),
    )


def _keys(item: Any, kind: ElementKind, psets: Mapping[str, Mapping[str, Any]]) -> set[str]:
    from ifcopenshell.util.element import get_type

    values = [
        (str(name).strip().casefold(), _text(value))
        for properties in psets.values()
        for name, value in properties.items()
    ]
    own = [_text(getattr(item, name, None)) for name in ("Name", "LongName", "Tag", "ObjectType")]
    if kind is ElementKind.ROOM:
        numbers = [value for name, value in values if name in _ROOM_NUMBERS]
        keys = keys_of_marks([own[0], own[1], *numbers], numbers=True)
        return keys | ({mark_key(own[0])} if own[0] else set())
    names = [*own, _text(getattr(get_type(item), "Name", None))]
    keys = keys_of_names(names, numbers=False)
    keys |= keys_of_marks((v for name, v in values if name in _INSTANCE_MARKS), numbers=False)
    keys |= keys_of_marks((v for name, v in values if name in _TYPE_MARKS), numbers=True)
    return keys


def _text(value: object) -> str:
    return "" if value is None or isinstance(value, dict) else str(value).strip()


def _quantity(
    psets: Mapping[str, Mapping[str, Any]], sets: Iterable[str], names: Iterable[str]
) -> tuple[float | None, str]:
    """First positive quantity and where it is written. A missing one is None, never 0."""

    for set_name in sets:
        properties = psets.get(set_name)
        if not properties:
            continue
        for name in names:
            number = _number(properties.get(name))
            if number is not None:
                return number, f"{set_name}.{name}"
    return None, ""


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


def _material_layers(item: Any, length_scale: float) -> tuple[float, ...]:
    from ifcopenshell.util.element import get_material

    material = get_material(item, should_skip_usage=True)
    layers = getattr(material, "MaterialLayers", None) or ()
    thicknesses = (_number(layer.LayerThickness) for layer in layers)
    return tuple(value * length_scale for value in thicknesses if value is not None)


def _thickness(
    item: Any,
    kind: ElementKind,
    psets: Mapping[str, Mapping[str, Any]],
    layers: tuple[float, ...],
    length_scale: float,
) -> tuple[float | None, str]:
    number, source = _quantity(psets, _QUANTITY_SETS[kind], ("Width",))
    if number is not None:
        return number * length_scale, source
    if layers:
        return sum(layers), "IfcMaterialLayerSet"
    number, source, measure = _property(item, _THICKNESS_NAMES[kind])
    if number is None:
        return None, ""
    if "LengthMeasure" in measure:
        return number * length_scale, source
    # A plain number has no unit. No wall is three metres thick or 3 mm thin.
    return number * (1.0 if number < _METRES_BELOW else 0.001), source


def _area(psets: Mapping[str, Mapping[str, Any]], area_scale: float) -> tuple[float | None, str]:
    number, source = _quantity(psets, _QUANTITY_SETS[ElementKind.ROOM], _AREA_QUANTITIES)
    if number is not None:
        return number * area_scale, source
    for set_name, properties in psets.items():
        for name, value in properties.items():
            if str(name).strip().casefold() in _AREA_NAMES and (number := _number(value)):
                return number * area_scale, f"{set_name}.{name}"
    return None, ""


def _property(item: Any, names: frozenset[str]) -> tuple[float | None, str, str]:
    from ifcopenshell.util.element import get_psets

    for set_name, properties in get_psets(item, psets_only=True, verbose=True).items():
        for name, entry in properties.items():
            if str(name).strip().casefold() not in names or not isinstance(entry, dict):
                continue
            number = _number(entry.get("value"))
            if number is not None:
                return number, f"{set_name}.{name}", str(entry.get("value_type") or "")
    return None, "", ""


__all__ = ["IfcMarkedElementReader", "marked_elements"]
