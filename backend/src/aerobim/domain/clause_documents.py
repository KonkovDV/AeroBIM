"""Checks a sentence that names a mark against the schedules and sheets of the package.

The model answers first. Where it has no such mark, no value, or where there is
no model at all, a schedule may still contradict the brief. That is reported here.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence

from aerobim.domain.clause_check import (
    DocumentClause,
    clause_kinds,
    clause_reference,
    expected_text,
    needed_text,
    quoted_clause,
)
from aerobim.domain.clause_judgement import Verdict, number_verdict, value_of
from aerobim.domain.mark_consistency import (
    fact_reference,
    shown_value,
    subject_of_mark,
    tolerance_of,
)
from aerobim.domain.mark_tables import ElementKind, TableFact, TableQuantity, mark_key
from aerobim.domain.model_elements import ModelElement
from aerobim.domain.models import (
    ComparisonOperator,
    ConflictKind,
    FindingCategory,
    Severity,
    ValidationIssue,
)
from aerobim.domain.requirement_clauses import ClauseQuantity, RequirementClause

_QUANTITIES = {
    ClauseQuantity.AREA: (TableQuantity.AREA, "площадь"),
    ClauseQuantity.THICKNESS: (TableQuantity.THICKNESS, "толщина"),
}


def compare_with_documents(
    clauses: Iterable[DocumentClause],
    facts: Sequence[TableFact],
    elements: Sequence[ModelElement] | None,
) -> tuple[ValidationIssue, ...]:
    """Values of tables and sheets that break a sentence. ``elements`` is None without a model."""

    issues: list[ValidationIssue] = []
    for item in clauses:
        clause = item.clause
        if clause.quantity not in _QUANTITIES or not clause.subject.marks:
            continue
        open_marks = {mark_key(mark) for mark in clause.subject.marks}
        open_marks -= _answered(clause, elements or ())
        groups: dict[tuple[str, str], list[TableFact]] = defaultdict(list)
        for fact in facts:
            if fact.key in open_marks and _about_the_same(clause, fact):
                groups[fact.document, fact.key].append(fact)
        for stated in groups.values():
            issue = _disagreement(item, stated, has_model=elements is not None)
            if issue is not None:
                issues.append(issue)
    return tuple(issues)


def _answered(clause: RequirementClause, elements: Iterable[ModelElement]) -> set[str]:
    return {
        key
        for element in elements
        if element.kind in clause_kinds(clause) and value_of(element, clause.quantity) is not None
        for key in element.keys
    }


def _about_the_same(clause: RequirementClause, fact: TableFact) -> bool:
    if fact.assumed or fact.quantity is not _QUANTITIES[clause.quantity][0]:
        return False
    if fact.kinds:
        return bool(fact.kinds & clause_kinds(clause))
    # A table without a title lists rooms as a rule, and flats have numbers of their own.
    return clause.subject.kinds != {ElementKind.FLAT}


def _verdict(clause: RequirementClause, fact: TableFact) -> Verdict:
    from aerobim.domain.quantity import within_epsilon

    plain = clause.operator is ComparisonOperator.EQUALS and clause.number is not None
    if plain and within_epsilon(fact.value, clause.number or 0.0, tolerance_of(fact)):
        return Verdict.MEETS
    return number_verdict(fact.value, clause)


def _disagreement(
    item: DocumentClause, stated: Sequence[TableFact], *, has_model: bool
) -> ValidationIssue | None:
    clause = item.clause
    odd = [fact for fact in stated if _verdict(clause, fact) is not Verdict.MEETS]
    if not odd:
        return None
    fact = odd[0]
    # One number may stand on several floors: a person has to tell which one is meant.
    unsure = len(odd) < len(stated) or _verdict(clause, fact) is Verdict.QUESTION
    values = ", ".join(dict.fromkeys(shown_value(each.quantity, each.value) for each in odd))
    subject = subject_of_mark(fact.mark, clause.subject.kinds or fact.kinds)
    noun = _QUANTITIES[clause.quantity][1]
    parts = [
        f"{subject}: в документе «{fact.document}» {noun} {values}, "
        f"а в документе «{item.document}» {needed_text(clause)}.",
        f"Пункт: {quoted_clause(item)}.",
        f"Место значения: {fact.place}." if fact.place else "",
        "С моделью эти значения сверить не удалось." if has_model else "",
    ]
    requirement = item.requirement
    return ValidationIssue(
        rule_id=requirement.rule_id,
        severity=Severity.WARNING if unsure else Severity.ERROR,
        message=" ".join(part for part in parts if part),
        category=FindingCategory.CROSS_DOCUMENT,
        target_ref=fact.mark,
        property_name=noun,
        operator=requirement.operator,
        expected_value=expected_text(clause),
        observed_value=values,
        problem_zone=fact.zone,
        conflict_kind=ConflictKind.AMBIGUOUS_MAPPING if unsure else ConflictKind.HARD_CONFLICT,
        source_id=requirement.source,
        evidence_modality=requirement.evidence_modality,
        confidence=requirement.confidence,
        norm_source=requirement.norm_source,
        norm_clause=requirement.norm_clause,
        evidence_refs=(clause_reference(item), fact_reference(fact)),
        origin="deterministic",
        match_method="clause",
        answer_nature="deterministic",
        gate_class="quality",
    )


__all__ = ["compare_with_documents"]
