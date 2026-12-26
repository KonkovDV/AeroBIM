"""Compares the marks of schedules, room lists and sheets with the model."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path

from aerobim.application.services.document_reading import PackageDocument
from aerobim.domain.drawing_ifc_consistency import (
    length_measure_annotations,
    mixed_revision_kind,
)
from aerobim.domain.mark_consistency import (
    RULE_NOT_CHECKED,
    compare_marks,
    needed_kinds,
    other_revision_issue,
)
from aerobim.domain.mark_tables import TableFact, mark_key
from aerobim.domain.models import (
    CapabilityState,
    CapabilityStatus,
    ConflictKind,
    DrawingAnnotation,
    DrawingSource,
    FindingCategory,
    Severity,
    ValidationIssue,
)
from aerobim.domain.ports import MarkedElementReader

_logger = logging.getLogger("aerobim.analyze")


class MarkConsistencyService:
    def __init__(self, reader: MarkedElementReader | None = None) -> None:
        self._reader = reader

    def evaluate(
        self,
        *,
        ifc_path: Path | None,
        documents: Sequence[PackageDocument],
        annotations: Sequence[DrawingAnnotation] = (),
        drawing_sources: Sequence[DrawingSource] = (),
        ifc_revision: str | None = None,
    ) -> tuple[tuple[ValidationIssue, ...], CapabilityStatus | None]:
        # A thickness named beside a mark is an annotation: the drawing check compares it.
        annotated = {mark_key(item.target_ref) for item in length_measure_annotations(annotations)}
        callouts = [fact for document in documents for fact in document.callouts]
        noted = [fact for fact in callouts if fact.key in annotated]
        facts = [
            *(fact for document in documents for fact in document.facts),
            *(fact for fact in callouts if fact.key not in annotated),
        ]
        issues: list[ValidationIssue] = []
        if ifc_path is not None:
            issues, facts = _same_revision(facts, drawing_sources, ifc_revision)
            noted = _same_revision(noted, drawing_sources, ifc_revision)[1]
        if not facts:
            return tuple(issues), None
        if ifc_path is None:
            return compare_marks(facts, None, noted=noted).issues, None
        if self._reader is None:
            return tuple(issues), CapabilityStatus(
                CapabilityState.NOT_VERIFIED, "no reader of marked elements is configured"
            )
        try:
            elements = self._reader.read(ifc_path, needed_kinds(facts))
        except Exception as exc:
            _logger.warning("Marks of the model were not read: %s", type(exc).__name__)
            return (*issues, _model_unread(facts)), CapabilityStatus(
                CapabilityState.NOT_VERIFIED, f"marks of the model were not read: {exc}"
            )
        result = compare_marks(facts, elements, noted=noted)
        return (*issues, *result.issues), result.capability


def _same_revision(
    facts: Sequence[TableFact], sources: Sequence[DrawingSource], ifc_revision: str | None
) -> tuple[list[ValidationIssue], list[TableFact]]:
    """Leave out the tables of a sheet that belongs to another revision."""

    other = {
        source.path.name: (source.revision or "").strip()
        for source in sources
        if source.path is not None
        and mixed_revision_kind(ifc_revision, source.revision) is ConflictKind.VERSION_MISMATCH
    }
    left_out = dict.fromkeys(fact.document for fact in facts if fact.document in other)
    issues = [other_revision_issue(name, other[name], ifc_revision or "") for name in left_out]
    return issues, [fact for fact in facts if fact.document not in other]


def _model_unread(facts: Sequence[TableFact]) -> ValidationIssue:
    names = ", ".join(f"«{name}»" for name in dict.fromkeys(fact.document for fact in facts))
    return ValidationIssue(
        rule_id=RULE_NOT_CHECKED,
        severity=Severity.WARNING,
        message=(
            f"Таблицы документов не сверены с моделью: {names}. "
            "Программа не смогла прочитать марки и размеры в модели."
        ),
        category=FindingCategory.CROSS_DOCUMENT,
        origin="deterministic",
        evidence_refs=("cannot_verify:marks_of_model",),
        answer_nature="deterministic",
        gate_class="quality",
    )


__all__ = ["MarkConsistencyService"]
