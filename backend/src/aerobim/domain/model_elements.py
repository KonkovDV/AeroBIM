"""What the model says about an element that a document names by its mark."""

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


def keys_of_marks(marks: Iterable[str], *, numbers: bool) -> set[str]:
    return {
        mark_key(mark)
        for mark in marks
        if is_mark(mark) and (numbers or any(char.isalpha() for char in mark))
    }


__all__ = ["ModelElement", "keys_of_marks", "keys_of_names"]
