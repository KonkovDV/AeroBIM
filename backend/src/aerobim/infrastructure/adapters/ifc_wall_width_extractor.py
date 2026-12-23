"""Widths of the walls of a model, for the comparison with the notes of a sheet.

The exported ``Qto_WallBaseQuantities.Width`` comes first, then the material
layers, then a thickness property. A wall without any of them stays in the list
without a value: it was found and it is not checked. A model whose length unit is
not readable stops the reading with «LENGTHUNIT scale NOT_VERIFIED».
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from aerobim.domain.drawing_ifc_consistency import QTO_WIDTH, IfcQuantityObservation
from aerobim.domain.mark_tables import ElementKind
from aerobim.domain.quantity import QuantityValue, parse_quantity
from aerobim.infrastructure.adapters.ifc_file_open import open_ifc_session
from aerobim.infrastructure.adapters.ifc_marked_elements import marked_elements


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


class IfcWallWidthExtractor:
    """Read wall widths with the marks of the walls. A missing width is never 0."""

    def extract(
        self,
        ifc_path: Path,
        *,
        ifc_revision: str | None = None,
    ) -> list[IfcQuantityObservation]:
        if not ifc_path.exists():
            raise FileNotFoundError(ifc_path)
        with open_ifc_session(ifc_path) as session:
            walls = marked_elements(session.model, (ElementKind.WALL,))
        if not walls:
            return []
        digest = _sha256_file(ifc_path)
        return [
            IfcQuantityObservation(
                global_id=wall.global_id,
                name=wall.name,
                quantity_name=QTO_WIDTH,
                value=(
                    parse_quantity(wall.thickness_m, "m")
                    if wall.thickness_m is not None
                    else QuantityValue(value=0.0, unit="")
                ),
                ifc_path=ifc_path,
                ifc_sha256=digest,
                ifc_revision=ifc_revision,
                marks=wall.keys,
                layers_m=wall.layers_m,
                width_source=wall.thickness_source,
            )
            for wall in walls
        ]


__all__ = ["IfcWallWidthExtractor"]
