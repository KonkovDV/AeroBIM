"""Checks the sentences of a design brief against the model.

Every sentence ends in one of three ways: the elements that break it are named,
the elements the model says too little about are named, or nothing is left to
ask. Only the last one may count as passed.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from aerobim.domain.clause_judgement import (
    Verdict,
    belongs,
    set_aside,
    source_of,
    value_of,
    verdict_of,
)
from aerobim.domain.mark_tables import ElementKind, is_mark, mark_key
from aerobim.domain.model_elements import ModelElement
from aerobim.domain.models import (
    CapabilityState,
    CapabilityStatus,
    ComparisonOperator,
    ConflictKind,
    FindingCategory,
    ParsedRequirement,
    Severity,
    ValidationIssue,
)
from aerobim.domain.requirement_clauses import (
    ALLOWED_KINDS,
    GRADES,
    ClauseQuantity,
    RequirementClause,
    Trait,
    subject_words,
)

RULE_CLAUSES_CHECKED = "AEROBIM-CLAUSE-CHECKED"
RULE_CLAUSES_NOT_CHECKED = "AEROBIM-CLAUSE-NOT-CHECKED"

_NUMBER = re.compile(r"\s*(?:п\.|пункт)?\s*(\d+(?:\.\d+)*)[.)]?\s+[^\W\d]")
_MAX_GROUPS = 30
_MAX_GUIDS = 50
_MAX_LISTED = 6
_NUMBERED = frozenset({ElementKind.ROOM, ElementKind.FLAT})
_OPENINGS = frozenset({ElementKind.DOOR, ElementKind.WINDOW})
_NAMES = {
    ElementKind.WALL: ("Стена", "Стены", "стен"),
    ElementKind.SLAB: ("Плита", "Плиты", "плит"),
    ElementKind.ROOM: ("Помещение", "Помещения", "помещений"),
    ElementKind.FLAT: ("Квартира", "Квартиры", "квартир"),
    ElementKind.DOOR: ("Дверь", "Двери", "дверей"),
    ElementKind.WINDOW: ("Окно", "Окна", "окон"),
    ElementKind.COLUMN: ("Колонна", "Колонны", "колонн"),
    ElementKind.BEAM: ("Балка", "Балки", "балок"),
}
_QUANTITIES = {
    ClauseQuantity.AREA: ("площадь", "не указана"),
    ClauseQuantity.THICKNESS: ("толщина", "не указана"),
    ClauseQuantity.HEIGHT: ("высота", "не указана"),
    ClauseQuantity.WIDTH: ("ширина", "не указана"),
    ClauseQuantity.FIRE_RATING: ("предел огнестойкости", "не указан"),
    ClauseQuantity.CONCRETE_CLASS: ("класс бетона", "не указан"),
    ClauseQuantity.THERMAL_RESISTANCE: ("сопротивление теплопередаче", "не указано"),
    ClauseQuantity.THERMAL_TRANSMITTANCE: ("коэффициент теплопередачи", "не указан"),
}
_TRAITS = {
    Trait.LOAD_BEARING: "несущие",
    Trait.EXTERNAL: "наружные",
    Trait.INTERNAL: "внутренние",
    Trait.FIRE_BARRIER: "противопожарные",
    Trait.PARTITION: "перегородки",
    Trait.LIVING: "жилые",
}


@dataclass(frozen=True)
class DocumentClause:
    clause: RequirementClause
    requirement: ParsedRequirement
    """The same demand in the list of requirements. Quotes the sentence."""
    document: str
    place: str = ""


@dataclass(frozen=True)
class ClauseCheck:
    issues: tuple[ValidationIssue, ...] = ()
    capability: CapabilityStatus | None = None


@dataclass
class _Outcome:
    clause: DocumentClause
    checked: int = 0
    broken: int = 0
    questions: int = 0
    aside: list[ModelElement] = field(default_factory=list)
    issues: list[ValidationIssue] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)

    @property
    def left_open(self) -> bool:
        return bool(self.reasons or self.questions)


def needed_kinds(clauses: Iterable[DocumentClause]) -> frozenset[ElementKind]:
    return frozenset(kind for item in clauses for kind in clause_kinds(item.clause))


def check_clauses(
    clauses: Sequence[DocumentClause], elements: Sequence[ModelElement]
) -> ClauseCheck:
    if not clauses:
        return ClauseCheck()
    by_kind: dict[ElementKind, list[ModelElement]] = defaultdict(list)
    for element in elements:
        by_kind[element.kind].append(element)
    outcomes = [_check(item, by_kind) for item in clauses]
    issues: list[ValidationIssue] = []
    for document in dict.fromkeys(item.document for item in clauses):
        own = [outcome for outcome in outcomes if outcome.clause.document == document]
        issues.extend(issue for outcome in own for issue in outcome.issues)
        issues.extend(_notes(document, own))
    left_open = sum(outcome.left_open for outcome in outcomes)
    reason = f"sentences of the documents compared with the model: {len(outcomes)}"
    if left_open:
        reason = f"{reason}, left open: {left_open}"
    state = CapabilityState.NOT_VERIFIED if left_open else CapabilityState.OK
    return ClauseCheck(tuple(issues), CapabilityStatus(state, reason))


def clause_kinds(clause: RequirementClause) -> frozenset[ElementKind]:
    return clause.subject.kinds or ALLOWED_KINDS[clause.quantity]


def _check(item: DocumentClause, by_kind: Mapping[ElementKind, list[ModelElement]]) -> _Outcome:
    outcome = _Outcome(item)
    clause = item.clause
    kinds = sorted(clause_kinds(clause))
    pool = [element for kind in kinds for element in by_kind.get(kind, ())]
    if not pool:
        outcome.reasons.append(f"в модели нет {', '.join(_NAMES[kind][2] for kind in kinds)}")
        return outcome
    if clause.subject.marks:
        pool = _marked(clause.subject.marks, pool, outcome)
    unknown: list[ModelElement] = []
    without_value: list[ModelElement] = []
    judged: list[tuple[ModelElement, Verdict]] = []
    for element in pool:
        if not clause.subject.marks and set_aside(element, clause.subject):
            outcome.aside.append(element)
            continue
        member = True if clause.subject.marks else belongs(element, clause.subject)
        if member is False:
            continue
        verdict = verdict_of(element, clause)
        if member is None:
            # An element that meets the demand anyway leaves no question.
            if verdict is not Verdict.MEETS:
                unknown.append(element)
        elif verdict is Verdict.NO_VALUE:
            without_value.append(element)
        else:
            judged.append((element, verdict))
    outcome.checked = len(judged)
    _report(outcome, _one_number_many_rooms(clause, judged))
    members = len(judged) + len(without_value)
    outcome.reasons.extend(_gaps(clause, members, without_value, unknown))
    return outcome


def _marked(
    marks: Sequence[str], pool: Sequence[ModelElement], outcome: _Outcome
) -> list[ModelElement]:
    found: dict[str, ModelElement] = {}
    absent: list[str] = []
    for mark in marks:
        own = [element for element in pool if mark_key(mark) in element.keys]
        found.update((element.global_id, element) for element in own)
        if not own:
            absent.append(mark)
    if absent:
        what = {
            frozenset({ElementKind.ROOM}): "помещения с номером",
            frozenset({ElementKind.FLAT}): "квартиры с номером",
        }.get(frozenset(element.kind for element in pool), "элемента с маркой")
        outcome.reasons.append(f"в модели нет {what} {', '.join(absent)}")
    return list(found.values())


def _one_number_many_rooms(
    clause: RequirementClause, judged: list[tuple[ModelElement, Verdict]]
) -> list[tuple[ModelElement, Verdict]]:
    """Rooms are numbered anew on every floor, and the brief does not name the floor."""

    if not (clause.subject.marks and clause.subject.kinds and clause.subject.kinds <= _NUMBERED):
        return judged
    met = {key for element, verdict in judged if verdict is Verdict.MEETS for key in element.keys}
    return [
        (element, Verdict.QUESTION if verdict is Verdict.BREAKS and element.keys & met else verdict)
        for element, verdict in judged
    ]


def _report(outcome: _Outcome, judged: Sequence[tuple[ModelElement, Verdict]]) -> None:
    item = outcome.clause
    groups: dict[tuple[object, ...], list[ModelElement]] = defaultdict(list)
    for element, verdict in judged:
        if verdict is not Verdict.MEETS:
            broken = verdict is Verdict.BREAKS
            outcome.broken += broken
            outcome.questions += not broken
            groups[(not broken, *_group_key(element, item.clause))].append(element)
    ordered = sorted(groups.items(), key=lambda group: group[0][0] is True)
    for (question, *_key), elements in ordered[:_MAX_GROUPS]:
        outcome.issues.append(_finding(item, elements, question=question is True))
    for question in (False, True):
        rest = [e for (asked, *_k), own in ordered[_MAX_GROUPS:] if asked is question for e in own]
        if rest:
            outcome.issues.append(_remaining(item, rest, question=question))


def _group_key(element: ModelElement, clause: RequirementClause) -> tuple[object, ...]:
    shown = _shown(element, clause)
    if element.kind in _NUMBERED:
        # Every room has its own area. Heights repeat, so equal ones are one finding.
        own = element.global_id if clause.quantity is ClauseQuantity.AREA else ""
        return element.kind, own, shown
    return element.kind, element.traits.label or element.global_id, shown, element.layers_m


def _gaps(
    clause: RequirementClause,
    members: int,
    without_value: Sequence[ModelElement],
    unknown: Sequence[ModelElement],
) -> list[str]:
    """Why the sentence stays open, in the words of the reader of the report."""

    reasons: list[str] = []
    noun, absent = _QUANTITIES[clause.quantity]
    if without_value:
        written = [text for e in without_value if (text := _grade_text(e, clause))]
        what = f"в модели {absent} {noun}"
        if clause.clear:
            what = f"в модели есть только {noun} по коробке, размера в свету нет"
        if written:
            what = f"программа не разобрала {noun} в модели: {_listed(written)}"
        if len(without_value) < members or written:
            what = f"{what} (элементов {len(without_value)} из {members}: {_labels(without_value)})"
        reasons.append(what)
    if unknown:
        doubts = [_TRAITS[trait] for trait in sorted(clause.subject.traits)]
        what = "по названию не понять, что это за помещения"
        if doubts:
            what = f"в модели не отмечено, {' и '.join(doubts)} ли это"
        reasons.append(f"{what} ({_labels(unknown)}), а {noun} у них не подходит или {absent}")
    if not members and not unknown and not clause.subject.marks:
        kinds = " и ".join(_NAMES[kind][1].casefold() for kind in sorted(clause_kinds(clause)))
        reasons.append(f"в модели нет таких элементов: {subject_words(clause.subject) or kinds}")
    return reasons


# ---- what the report says ----


def _finding(
    item: DocumentClause, elements: Sequence[ModelElement], *, question: bool
) -> ValidationIssue:
    clause, first = item.clause, elements[0]
    shown = _shown(first, clause)
    needed = f"{'в документе ' if clause.plain else ''}{needed_text(clause)}"
    frame, clear = (" по коробке", " в свету") if clause.clear else ("", "")
    noun = _QUANTITIES[clause.quantity][0]
    parts = [f"{_subject(elements)}: {noun}{frame} {shown}, {needed}{clear}."]
    if question:
        parts.append(_question(first, clause))
    parts.append(f"Пункт документа «{item.document}»: {quoted_clause(item)}.")
    if len(elements) > 1:
        parts.append(f"Таких элементов: {len(elements)}.")
    return _issue(item, " ".join(parts), elements, question=question, observed=shown)


def _remaining(
    item: DocumentClause, elements: Sequence[ModelElement], *, question: bool
) -> ValidationIssue:
    what = "под вопросом по пункту" if question else "не отвечают пункту"
    message = (
        f"Элементов, которые {what} документа «{item.document}», ещё {len(elements)}: "
        f"{_labels(elements)}. Пункт: {quoted_clause(item)}."
    )
    return _issue(item, message, elements, question=question, observed=None)


def _question(element: ModelElement, clause: RequirementClause) -> str:
    if clause.quantity is ClauseQuantity.FIRE_RATING:
        return "Буква R нужна только несущей стене, а в модели не отмечено, несущая ли она."
    if clause.quantity is ClauseQuantity.THICKNESS and len(element.layers_m) > 1:
        layers = " + ".join(_number(layer * 1000) for layer in element.layers_m)
        return f"Стена состоит из слоёв {layers} мм. Проверьте, о каком слое речь."
    if element.kind is ElementKind.FLAT and element.traits.open_air_area_m2:
        extra = _number(element.traits.open_air_area_m2)
        return f"Ещё {extra} м² занимают балконы и лоджии. Проверьте, считать ли их."
    if clause.subject.marks and element.kind in _NUMBERED:
        many = _NAMES[element.kind][2].capitalize()
        return f"{many} с этим номером в модели несколько. Проверьте, о чём речь."
    return "Проверьте, допустимо ли такое отличие."


def _subject(elements: Sequence[ModelElement]) -> str:
    kind = elements[0].kind
    noun, many, _genitive = _NAMES[kind]
    labels = _distinct(elements)
    if len(labels) > 1:
        return f"{many} {_listed(labels)}"
    label = labels[0]
    if noun.casefold() in label.casefold():
        return label
    in_words = kind not in _NUMBERED and label and not is_mark(label)
    return f"{noun} «{label}»" if in_words else f"{noun} {label}".strip()


def _distinct(elements: Iterable[ModelElement]) -> list[str]:
    return list(dict.fromkeys(element.traits.label or element.name for element in elements))


def _labels(elements: Iterable[ModelElement]) -> str:
    return _listed([label or "без имени" for label in _distinct(elements)])


def _listed(values: Iterable[str]) -> str:
    distinct = list(dict.fromkeys(values))
    more = f" и ещё {len(distinct) - _MAX_LISTED}" if len(distinct) > _MAX_LISTED else ""
    return ", ".join(distinct[:_MAX_LISTED]) + more


def _shown(element: ModelElement, clause: RequirementClause) -> str:
    if clause.quantity is ClauseQuantity.FIRE_RATING:
        return element.traits.fire_rating
    value = value_of(element, clause.quantity)
    return "" if value is None else _with_unit(value, clause)


def _grade_text(element: ModelElement, clause: RequirementClause) -> str:
    if clause.quantity is ClauseQuantity.FIRE_RATING:
        return element.traits.fire_rating
    return element.traits.concrete if clause.quantity is ClauseQuantity.CONCRETE_CLASS else ""


def _with_unit(value: float, clause: RequirementClause) -> str:
    if clause.quantity is ClauseQuantity.CONCRETE_CLASS:
        return f"B{_number(value)}"
    if clause.quantity is ClauseQuantity.AREA:
        return f"{_number(value)} м²"
    if clause.quantity is ClauseQuantity.THERMAL_RESISTANCE:
        return f"{_number(value)} м²·°С/Вт"
    if clause.quantity is ClauseQuantity.THERMAL_TRANSMITTANCE:
        return f"{_number(value, digits=3)} Вт/(м²·°С)"
    if clause.quantity is ClauseQuantity.THICKNESS or "мм" in clause.written:
        return f"{_number(value * 1000)} мм"
    return f"{_number(value, digits=3)} м"


def _number(value: float, *, digits: int = 2) -> str:
    text = f"{value:.{digits}f}"
    return (text.rstrip("0").rstrip(".") if "." in text else text).replace(".", ",")


def expected_text(clause: RequirementClause) -> str:
    if clause.quantity is ClauseQuantity.FIRE_RATING:
        return clause.written.upper()
    return _with_unit(clause.number or 0.0, clause)


def needed_text(clause: RequirementClause) -> str:
    if clause.plain:
        return f"указано {expected_text(clause)}"
    low, high = ("не ниже", "не выше") if clause.quantity in GRADES else ("не менее", "не более")
    at_least = clause.operator is ComparisonOperator.GREATER_OR_EQUAL
    return f"требуется {low if at_least else high} {expected_text(clause)}"


def quoted_clause(item: DocumentClause) -> str:
    place = f" ({item.place})" if item.place else ""
    return f"«{item.clause.text.rstrip('.')}»{place}"


def clause_number(item: DocumentClause) -> str:
    """«п. 4.2» when the sentence carries its own number, otherwise its place in the file."""

    number = _NUMBER.match(item.clause.text)
    return f"п. {number[1]}" if number else item.place


def clause_reference(item: DocumentClause) -> str:
    return f"document:{item.document}#{item.place or f'line-{item.clause.line}'}"


def _issue(
    item: DocumentClause,
    message: str,
    elements: Sequence[ModelElement],
    *,
    question: bool,
    observed: str | None,
) -> ValidationIssue:
    requirement, first = item.requirement, elements[0]
    sources = list(dict.fromkeys(filter(None, (source_of(e, item.clause) for e in elements))))
    property_set, _dot, property_name = (sources[0] if sources else "").rpartition(".")
    labels = _distinct(elements)
    return ValidationIssue(
        rule_id=requirement.rule_id,
        severity=Severity.WARNING if question else Severity.ERROR,
        message=message,
        ifc_entity=first.ifc_entity,
        category=FindingCategory.IFC_VALIDATION,
        target_ref=labels[0] if len(labels) == 1 else requirement.target_ref,
        property_set=property_set or requirement.property_set,
        property_name=property_name or requirement.property_name,
        operator=requirement.operator,
        expected_value=expected_text(item.clause),
        observed_value=observed,
        element_guid=first.global_id,
        conflict_kind=ConflictKind.AMBIGUOUS_MAPPING if question else ConflictKind.HARD_CONFLICT,
        source_id=requirement.source,
        evidence_modality=requirement.evidence_modality,
        confidence=requirement.confidence,
        norm_source=requirement.norm_source or item.document,
        norm_clause=requirement.norm_clause or clause_number(item) or None,
        evidence_refs=(
            clause_reference(item),
            *(f"ifc:source:{source}" for source in sources),
            *(f"ifc:guid:{element.global_id}" for element in elements[:_MAX_GUIDS]),
        ),
        origin="deterministic",
        match_method="clause",
        answer_nature="deterministic",
        gate_class="quality",
    )


def _notes(document: str, outcomes: Sequence[_Outcome]) -> list[ValidationIssue]:
    notes: list[ValidationIssue] = []
    reasons: dict[str, list[str]] = defaultdict(list)
    for outcome in outcomes:
        if outcome.reasons:
            reasons[quoted_clause(outcome.clause)].extend(outcome.reasons)
    if reasons:
        lead = f"В документе «{document}» есть пункты, которые не удалось сверить: {len(reasons)}."
        texts = [f"{quote}: {'; '.join(dict.fromkeys(why))}." for quote, why in reasons.items()]
        message = " ".join([lead, *texts])
        notes.append(_note(document, RULE_CLAUSES_NOT_CHECKED, Severity.WARNING, message))
    if checked := [outcome for outcome in outcomes if outcome.checked]:
        message = " ".join([_checked_lead(document, checked), *_checked_details(checked)])
        notes.append(_note(document, RULE_CLAUSES_CHECKED, Severity.INFO, message))
    return notes


def _checked_lead(document: str, checked: Sequence[_Outcome]) -> str:
    broken = sum(bool(outcome.broken) for outcome in checked)
    return f"Документ «{document}» сверен с моделью: требований {len(checked)}, нарушено {broken}."


def _checked_details(checked: Sequence[_Outcome]) -> list[str]:
    details = [
        f"{quoted_clause(outcome.clause)}, {_QUANTITIES[outcome.clause.clause.quantity][0]}: "
        f"элементов {outcome.checked}, не подходят {outcome.broken}."
        for outcome in checked[:_MAX_GROUPS]
    ]
    if aside := [element for outcome in checked for element in outcome.aside]:
        details.append(f"К стенам и плитам не отнесены отделка и перегородки: {_labels(aside)}.")
    measured = {ClauseQuantity.HEIGHT, ClauseQuantity.WIDTH}
    clauses = [outcome.clause.clause for outcome in checked]
    if any(clause.quantity in measured and clause_kinds(clause) & _OPENINGS for clause in clauses):
        details.append("Размеры дверей и окон взяты по коробке, а не в свету.")
    return details


def _note(document: str, rule_id: str, severity: Severity, message: str) -> ValidationIssue:
    return ValidationIssue(
        rule_id=rule_id,
        severity=severity,
        message=message,
        category=FindingCategory.CROSS_DOCUMENT,
        source_id=document,
        evidence_refs=(f"document:{document}#clauses",),
        origin="deterministic",
        match_method="clause",
        answer_nature="deterministic",
        gate_class="quality",
    )


__all__ = [
    "RULE_CLAUSES_CHECKED",
    "RULE_CLAUSES_NOT_CHECKED",
    "ClauseCheck",
    "DocumentClause",
    "check_clauses",
    "clause_kinds",
    "clause_number",
    "clause_reference",
    "expected_text",
    "needed_kinds",
    "needed_text",
    "quoted_clause",
]
