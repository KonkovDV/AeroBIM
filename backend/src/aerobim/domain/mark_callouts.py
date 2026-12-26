"""A thickness written beside a mark on a sheet: «СТ-1 t=250», «СТ-1, 250 мм», «СТ-1 250»."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from aerobim.domain.document_cells import TextCell
from aerobim.domain.mark_tables import TableFact, TableQuantity

_CALLOUT = re.compile(
    r"^(?:(?:стена|перегородка|wall)[ -]+)?"
    r"(?P<mark>[^\W\d_]{1,5}[-–. ]?\d{1,3}[^\W\d_]?(?:[./]\d{1,2})?)"
    r"(?:\s*[,;:(–—-]\s*|\s+)"
    r"(?P<name>толщ(?:ина|иной|\.)?|[tδb](?=\s*=))?\s*[=:–—-]?\s*"
    r"(?P<value>\d{2,3})\s*(?:мм|mm)?\s*\)?\.?$",
    re.IGNORECASE,
)
# Outside this range the number is a dimension, not a thickness of a wall.
_RANGE_MM = (50, 600)


def scan_callouts(cells: Sequence[TextCell], *, document: str) -> tuple[TableFact, ...]:
    """Millimetres that stand on one line with a mark."""

    facts: list[TableFact] = []
    for cell in cells:
        match = _CALLOUT.match(" ".join(unicodedata.normalize("NFKC", cell.text).split()))
        if match is None or not _RANGE_MM[0] <= int(match["value"]) <= _RANGE_MM[1]:
            continue
        facts.append(
            TableFact(
                mark=match["mark"],
                quantity=TableQuantity.THICKNESS,
                value=int(match["value"]) / 1000,
                tolerance=0.0005,
                document=document,
                place=cell.place,
                zone=cell.zone,
                assumed=match["name"] is None,
            )
        )
    return tuple(facts)


__all__ = ["scan_callouts"]
