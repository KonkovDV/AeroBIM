"""Checks the sentences of the documents against the model and the other documents."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from pathlib import Path

from aerobim.application.services.document_reading import PackageDocument
from aerobim.domain.clause_check import (
    RULE_CLAUSES_NOT_CHECKED,
    DocumentClause,
    check_clauses,
    needed_kinds,
)
from aerobim.domain.clause_documents import compare_with_documents
from aerobim.domain.drawing_ifc_consistency import (
    length_measure_annotations,
    parse_annotation_length,
)
from aerobim.domain.mark_tables import ElementKind, TableFact, TableQuantity
from aerobim.domain.model_elements import ModelElement
from aerobim.domain.models import (
    CapabilityState,
    CapabilityStatus,
    DrawingAnnotation,
    FindingCategory,
    Severity,
    ValidationIssue,
)
from aerobim.domain.ports import MarkedElementReader

_logger = logging.getLogger("aerobim.analyze")


class ElementsOfRun:
    """Reads the elements of a model once for all checks of one run.

    ``also`` names the kinds that later checks need, so that the first reading
    takes them too: opening a large model twice costs seconds.
    """

    def __init__(self, reader: MarkedElementReader, also: Iterable[ElementKind] = ()) -> None:
        self._reader = reader
        self._also = frozenset(also)
        self._known: dict[ElementKind, tuple[ModelElement, ...]] = {}

    def read(self, ifc_path: Path, kinds: Iterable[ElementKind]) -> tuple[ModelElement, ...]:
        wanted = frozenset(kinds)
        if missing := (wanted | self._also) - self._known.keys():
            found = self._reader.read(ifc_path, missing)
            for kind in missing:
                self._known[kind] = tuple(item for item in found if item.kind is kind)
        return tuple(item for kind in sorted(wanted) for item in self._known[kind])


class ClauseConsistencyService:
    def __init__(self, reader: MarkedElementReader | None = None) -> None:
        self._reader = reader

    def evaluate(
        self,
        *,
        ifc_path: Path | None,
        documents: Sequence[PackageDocument],
        annotations: Sequence[DrawingAnnotation] = (),
    ) -> tuple[tuple[ValidationIssue, ...], CapabilityStatus | None]:
        clauses = clauses_of(documents)
        if not clauses:
            return (), None
        facts = _stated_values(documents, annotations)
        if ifc_path is None:
            return compare_with_documents(clauses, facts, None), None
        if self._reader is None:
            return compare_with_documents(clauses, facts, None), CapabilityStatus(
                CapabilityState.NOT_VERIFIED, "no reader of model elements is configured"
            )
        try:
            elements = self._reader.read(ifc_path, needed_kinds(clauses))
        except Exception as exc:
            _logger.warning("Elements of the model were not read: %s", type(exc).__name__)
            return (_model_unread(clauses),), CapabilityStatus(
                CapabilityState.NOT_VERIFIED, f"elements of the model were not read: {exc}"
            )
        result = check_clauses(clauses, elements)
        between = compare_with_documents(clauses, facts, elements)
        return (*result.issues, *between), result.capability


def clauses_of(documents: Iterable[PackageDocument]) -> list[DocumentClause]:
    return [clause for document in documents for clause in document.clauses]


def _stated_values(
    documents: Sequence[PackageDocument], annotations: Sequence[DrawingAnnotation]
) -> list[TableFact]:
    """Values of tables and sheets. A sheet read by eye has only annotations."""

    facts = [fact for document in documents for fact in (*document.facts, *document.callouts)]
    known = {(fact.quantity, fact.key) for fact in facts}
    for note in length_measure_annotations(annotations):
        length = parse_annotation_length(note)
        if length is None or length.si_value is None or not note.target_ref:
            continue
        fact = TableFact(
            mark=note.target_ref,
            quantity=TableQuantity.THICKNESS,
            value=length.si_value,
            tolerance=0.0,
            document=note.sheet_id,
            zone=note.problem_zone,
        )
        if (fact.quantity, fact.key) not in known:
            facts.append(fact)
    return facts


def _model_unread(clauses: Sequence[DocumentClause]) -> ValidationIssue:
    names = ", ".join(f"«{name}»" for name in dict.fromkeys(item.document for item in clauses))
    return ValidationIssue(
        rule_id=RULE_CLAUSES_NOT_CHECKED,
        severity=Severity.WARNING,
        message=(
            f"Требования документов не сверены с моделью: {names}. "
            "Программа не смогла прочитать свойства элементов модели."
        ),
        category=FindingCategory.CROSS_DOCUMENT,
        origin="deterministic",
        evidence_refs=("cannot_verify:elements_of_model",),
        answer_nature="deterministic",
        gate_class="quality",
    )


__all__ = ["ClauseConsistencyService", "ElementsOfRun", "clauses_of"]
