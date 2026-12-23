"""Says whether an IFC file opens as a whole model before anything is compared with it.

ifcopenshell reads a file that was cut off without a word: the part that arrived
opens as a smaller building. An unknown schema or junk raises from the first
check that needs the model, and the person sees an engine error.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from aerobim.domain.package_composition import ModelProblem, ModelReading
from aerobim.infrastructure.adapters.ifc_file_open import (
    IfcPreFinalSchemaError,
    IfcTruncatedError,
    open_ifc_session,
)

_logger = logging.getLogger("aerobim.analyze")
_SCHEMA_NAME = re.compile(r"\bIFC\w+", re.IGNORECASE)


class IfcModelReadingProbe:
    """Implements ``ModelReadingProbe``."""

    def probe(self, ifc_path: Path) -> ModelReading:
        try:
            import ifcopenshell
        except ModuleNotFoundError as exc:
            raise RuntimeError("ifcopenshell is required to open IFC models") from exc
        try:
            with open_ifc_session(ifc_path) as session:
                if not session.model.by_type("IfcProduct"):
                    return ModelReading(ModelProblem.EMPTY)
        except IfcTruncatedError:
            return ModelReading(ModelProblem.TRUNCATED)
        except ifcopenshell.SchemaError as exc:
            named = _SCHEMA_NAME.search(str(exc))
            return ModelReading(ModelProblem.UNKNOWN_SCHEMA, named.group(0) if named else "")
        except (IfcPreFinalSchemaError, ifcopenshell.Error) as exc:
            _logger.warning("The model file did not open: %s", type(exc).__name__)
            return ModelReading(ModelProblem.DAMAGED)
        return ModelReading()


__all__ = ["IfcModelReadingProbe"]
