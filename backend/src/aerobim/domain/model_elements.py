"""What the model says about an element that a document names."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from aerobim.domain.mark_tables import ElementKind, is_mark, mark_key

# «B25», «М150» and «REI60» inside a type name are grades of the material.
_GRADE = re.compile(r"^(?:b|в|m|м|d|f|w|c|с|a|а|s|р|p|re|rei|ei|pn|dn)\d+$", re.IGNORECASE)
_NAME_PARTS = re.compile(r"[:/\\|;]")
_NAME_TOKENS = re.compile(r"[\s_,;:()\[\]/\\|]+")


@dataclass(frozen=True)
class Measure:
    """A size in metres and the place in the model where it is written."""

    value: float
    source: str


@dataclass(frozen=True)
class ElementTraits:
    """Properties that the sentences of a design brief speak about.

    ``None`` and an empty string mean that the model does not say. That is never
    the same as «no».
    """

    label: str = ""
    """The name for a person: the mark, or the name of the type or of the room."""
    words: str = ""
    """Names of the element and of its type in lower case."""
    predefined: str = ""
    height: Measure | None = None
    width: Measure | None = None
    fire_rating: str = ""
    concrete: str = ""
    """The strength class, or the names of the materials."""
    transmittance: float | None = None
    load_bearing: bool | None = None
    external: bool | None = None
    compartment: bool | None = None
    open_air_area_m2: float = 0.0
    """Balconies and loggias of a flat. ``area_m2`` does not include them."""


@dataclass(frozen=True)
class ModelElement:
    global_id: str
    kind: ElementKind
    ifc_entity: str
    name: str
    keys: frozenset[str]
    """Every mark of the element in the form of ``mark_key``."""
    thickness_m: float | None = None
    thickness_source: str = ""
    layers_m: tuple[float, ...] = ()
    area_m2: float | None = None
    area_source: str = ""
    traits: ElementTraits = ElementTraits()


def keys_of_names(names: Iterable[str], *, numbers: bool) -> set[str]:
    """Marks written in names: «СТ-1», «Стена:НС-1_Кирпич_380:345678».

    ``numbers`` accepts a bare number, which is a mark for a room only: elsewhere
    it is a counter or an identifier of the authoring tool.
    """

    keys: set[str] = set()
    for name in filter(None, names):
        if numbers or any(char.isalpha() for char in name):
            keys.add(mark_key(name))
        for part in _NAME_PARTS.split(name):
            keys.update(keys_of_marks((part,), numbers=numbers))
        for token in _NAME_TOKENS.split(name):
            if any(char.isdigit() for char in token) and not _GRADE.match(token):
                keys.update(keys_of_marks((token,), numbers=False))
    return keys


def first_mark(names: Iterable[str]) -> str:
    """The first mark written in the names, in its own spelling."""

    for name in filter(None, names):
        for part in (name, *_NAME_PARTS.split(name), *_NAME_TOKENS.split(name)):
            text = part.strip()
            letters = any(char.isalpha() for char in text)
            if letters and is_mark(text) and not _GRADE.match(text):
                return text
    return ""


def keys_of_marks(marks: Iterable[str], *, numbers: bool) -> set[str]:
    return {
        mark_key(mark)
        for mark in marks
        if is_mark(mark) and (numbers or any(char.isalpha() for char in mark))
    }


__all__ = [
    "ElementTraits",
    "Measure",
    "ModelElement",
    "first_mark",
    "keys_of_marks",
    "keys_of_names",
]
