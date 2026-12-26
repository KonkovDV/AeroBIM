"""Values that documents state for a mark, against the model and against each other.

One mark usually names many elements, so a group is compared as a whole: a
difference is reported once for the mark and lists its elements. What could not
be compared is named too, because silence would read as a finished check.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass
from itertools import combinations

from aerobim.domain.mark_tables import ElementKind, TableFact, TableQuantity
from aerobim.domain.model_elements import ModelElement
from aerobim.domain.models import (
    CapabilityState,
    CapabilityStatus,
    ComparisonOperator,
    ConflictKind,
    FindingCategory,
    ProblemZone,
    Severity,
    ValidationIssue,
)

MARK_RULE_PREFIX = "AEROBIM-MARK-"
RULE_THICKNESS = "AEROBIM-MARK-THICKNESS"
RULE_AREA = "AEROBIM-MARK-AREA"
RULE_COUNT = "AEROBIM-MARK-COUNT"
RULE_AMBIGUOUS = "AEROBIM-MARK-AMBIGUOUS"
RULE_NOT_CHECKED = "AEROBIM-MARK-NOT-CHECKED"
RULE_CHECKED = "AEROBIM-MARK-CHECKED"

_RULES = {
    TableQuantity.THICKNESS: RULE_THICKNESS,
    TableQuantity.AREA: RULE_AREA,
    TableQuantity.COUNT: RULE_COUNT,
}
# These findings leave the comparison unfinished: a person has to look.
_OPEN_RULES = frozenset({RULE_NOT_CHECKED, RULE_AMBIGUOUS, RULE_COUNT})
_KINDS = {
    TableQuantity.THICKNESS: frozenset({ElementKind.WALL, ElementKind.SLAB}),
    TableQuantity.AREA: frozenset({ElementKind.ROOM}),
    TableQuantity.COUNT: frozenset({ElementKind.DOOR, ElementKind.WINDOW}),
}
_NOUNS = {
    TableQuantity.THICKNESS: "толщина",
    TableQuantity.AREA: "площадь",
    TableQuantity.COUNT: "количество",
}
_ONE = {
    ElementKind.WALL: "Стена",
    ElementKind.SLAB: "Плита",
    ElementKind.ROOM: "Помещение",
    ElementKind.DOOR: "Дверь",
    ElementKind.WINDOW: "Окно",
    ElementKind.FLAT: "Квартира",
    ElementKind.COLUMN: "Колонна",
    ElementKind.BEAM: "Балка",
}
_MIN_TOLERANCE = {
    TableQuantity.THICKNESS: 0.0005,
    TableQuantity.AREA: 0.01,
    TableQuantity.COUNT: 0.0,
}
# «0,2 м» is not a licence to miss five centimetres.
_MAX_TOLERANCE = {
    TableQuantity.THICKNESS: 0.005,
    TableQuantity.AREA: 0.5,
    TableQuantity.COUNT: 0.0,
}
# Areas are rounded and measured to finishes, so a small shift is not a conflict.
_SMALL_AREA_SHARE = 0.01
_EPSILON = 1e-9
_MAX_LISTED = 8
_MAX_GUIDS = 50


@dataclass(frozen=True)
class MarkComparison:
    issues: tuple[ValidationIssue, ...] = ()
    capability: CapabilityStatus | None = None


@dataclass(frozen=True)
class _Value:
    """One value of the model and the elements that have it."""

    number: float
    elements: tuple[ModelElement, ...]


@dataclass(frozen=True)
class _DocumentResult:
    issues: tuple[ValidationIssue, ...]
    compared: int
    left: tuple[TableFact, ...]
    """Facts for which the model has no mark or no value."""


_Index = dict[tuple[ElementKind, str], list[ModelElement]]


def needed_kinds(facts: Iterable[TableFact]) -> frozenset[ElementKind]:
    kinds: set[ElementKind] = set()
    for fact in facts:
        kinds |= _allowed(fact)
    return frozenset(kinds)


def compare_marks(
    facts: Sequence[TableFact],
    elements: Sequence[ModelElement] | None,
    *,
    noted: Sequence[TableFact] = (),
) -> MarkComparison:
    """Compare the marks of every document with the model.

    What the model cannot confirm is compared between the documents. So is
    everything when the package has no model (``elements`` is None). ``noted`` are
    values of the sheets that another check compares with the model.
    """

    if elements is None:
        named = [fact for fact in (*facts, *noted) if not fact.assumed]
        return MarkComparison(tuple(_between_documents(named, has_model=False)))
    index: _Index = defaultdict(list)
    for element in elements:
        for key in element.keys:
            index[element.kind, key].append(element)
    issues: list[ValidationIssue] = []
    left: list[TableFact] = []
    compared = 0
    for document, own in _grouped(facts, lambda fact: fact.document).items():
        result = _compare_document(document, own, index)
        issues.extend(result.issues)
        left.extend(result.left)
        compared += result.compared
    left.extend(
        fact
        for fact in noted
        if not fact.assumed and not _model_values(fact.quantity, _elements(fact, index))
    )
    issues.extend(_between_documents(left, has_model=True))
    capability = None
    if open_questions := sum(issue.rule_id in _OPEN_RULES for issue in issues):
        reason = f"marks compared with the model: {compared}, left open: {open_questions}"
        capability = CapabilityStatus(CapabilityState.NOT_VERIFIED, reason)
    elif compared:
        reason = f"marks compared with the model: {compared}"
        capability = CapabilityStatus(CapabilityState.OK, reason)
    return MarkComparison(tuple(issues), capability)


def _allowed(fact: TableFact) -> frozenset[ElementKind]:
    return _KINDS[fact.quantity] & (fact.kinds or _KINDS[fact.quantity])


def _grouped[K](
    facts: Iterable[TableFact], key: Callable[[TableFact], K]
) -> dict[K, list[TableFact]]:
    groups: dict[K, list[TableFact]] = defaultdict(list)
    for fact in facts:
        groups[key(fact)].append(fact)
    return groups


def _compare_document(document: str, facts: Sequence[TableFact], index: _Index) -> _DocumentResult:
    issues: list[ValidationIssue] = []
    absent: list[TableFact] = []
    without_value: list[TableFact] = []
    left: list[TableFact] = []
    compared = 0
    named = [fact for fact in facts if not fact.assumed]
    for group in _grouped(named, lambda fact: (fact.quantity, fact.key)).values():
        found = _elements(group[0], index)
        values = _model_values(group[0].quantity, found)
        if values:
            compared += 1
            issues.extend(_compare_group(group, values))
            continue
        left.extend(group)
        (without_value if found else absent).append(group[0])
    conflicts = len(issues)
    seen = {fact.key for fact in named}
    for group in _grouped(facts, lambda fact: fact.key).values():
        if group[0].key in seen:
            continue
        values = _model_values(group[0].quantity, _elements(group[0], index))
        if values and not any(_fits(fact, value) for fact in group for value in values):
            issues.append(_maybe(group[0], values))
    # A table that does not say what it lists may be about anything, so its
    # unknown marks are reported only when other marks of the file were found.
    absent_named = [fact for fact in absent if compared or fact.kinds]
    if absent_named:
        issues.append(_absent(document, absent_named, none_found=not compared))
    if without_value:
        issues.append(_without_value(document, without_value))
    if compared:
        issues.append(_checked(document, compared, conflicts))
    return _DocumentResult(tuple(issues), compared, tuple(left))


def _elements(fact: TableFact, index: _Index) -> list[ModelElement]:
    return [item for kind in sorted(_allowed(fact)) for item in index.get((kind, fact.key), ())]


def _model_values(quantity: TableQuantity, elements: Sequence[ModelElement]) -> list[_Value]:
    """Distinct values of the group, the most frequent first."""

    if quantity is TableQuantity.COUNT:
        return [_Value(float(len(elements)), tuple(elements))] if elements else []
    groups: dict[float, list[ModelElement]] = defaultdict(list)
    for element in elements:
        number = element.thickness_m if quantity is TableQuantity.THICKNESS else element.area_m2
        if number is not None:
            groups[round(number, 4)].append(element)
    ordered = sorted(groups.items(), key=lambda item: (-len(item[1]), item[0]))
    return [_Value(number, tuple(items)) for number, items in ordered]


def tolerance_of(fact: TableFact) -> float:
    low, high = _MIN_TOLERANCE[fact.quantity], _MAX_TOLERANCE[fact.quantity]
    return min(max(fact.tolerance, low), high) + _EPSILON


def _fits(fact: TableFact, value: _Value) -> bool:
    from aerobim.domain.quantity import within_epsilon

    allowed = tolerance_of(fact)
    if within_epsilon(fact.value, value.number, allowed):
        return True
    # A schedule may state the masonry alone, while the model has plaster on it.
    return fact.quantity is TableQuantity.THICKNESS and all(
        any(within_epsilon(fact.value, part, allowed) for part in layer_sums(element.layers_m))
        for element in value.elements
    )


def layer_sums(layers: Sequence[float]) -> list[float]:
    """Thickness of every run of neighbouring layers."""

    return [
        sum(layers[first:last])
        for first in range(len(layers))
        for last in range(first + 1, len(layers) + 1)
    ]


def _compare_group(facts: Sequence[TableFact], values: Sequence[_Value]) -> list[ValidationIssue]:
    odd = [fact for fact in facts if not any(_fits(fact, value) for value in values)]
    fact = odd[0] if odd else facts[0]
    if fact.quantity is TableQuantity.AREA:
        # Rooms are numbered anew on every floor: one number, several rooms.
        if not odd:
            return []
        single = len(values) == 1 and len({round(item.value, 4) for item in facts}) == 1
        return [_conflict(fact, values) if single else _no_such_room(fact, values)]
    if len(odd) == len(facts):
        return [_conflict(fact, values)]
    if odd:
        return [_several_in_document(facts, values)]
    if any(not any(_fits(item, value) for item in facts) for value in values):
        return [_several_in_model(fact, values)]
    return []


def _conflict(fact: TableFact, values: Sequence[_Value]) -> ValidationIssue:
    severity = Severity.ERROR
    tail: list[str] = []
    elements = [element for value in values for element in value.elements]
    if fact.quantity is TableQuantity.COUNT:
        severity = Severity.WARNING
        tail.append("Проверьте, что ведомость относится ко всей модели, а не к одному этажу.")
    elif fact.quantity is TableQuantity.AREA:
        difference = abs(fact.value - values[0].number)
        if values[0].number > 0 and difference / values[0].number <= _SMALL_AREA_SHARE:
            severity = Severity.WARNING
        tail.append(f"Разница {shown_value(fact.quantity, difference)}.")
    else:
        if len(elements) > 1:
            tail.append(f"Элементов с этой маркой: {len(elements)}.")
        if len(layers := elements[0].layers_m) > 1:
            tail.append(f"Слои в модели: {' + '.join(_number(x * 1000) for x in layers)} мм.")
    message = _sentences(
        f"{_subject(fact, elements)}: {_stated(fact)}, в модели {_model_text(fact, values)}.",
        _place(fact),
        *tail,
    )
    kind = ConflictKind.HARD_CONFLICT
    return _issue(_RULES[fact.quantity], severity, message, fact, values, kind)


def _several_in_model(fact: TableFact, values: Sequence[_Value]) -> ValidationIssue:
    elements = [element for value in values for element in value.elements]
    return _unclear(
        fact,
        values,
        f"{_subject(fact, elements)}: {_stated(fact)}, а в модели у этой марки "
        f"значения разные: {_model_text(fact, values)}.",
        "Проверьте марку и размер у этих элементов.",
    )


def _several_in_document(facts: Sequence[TableFact], values: Sequence[_Value]) -> ValidationIssue:
    fact = facts[0]
    stated = dict.fromkeys(shown_value(item.quantity, item.value) for item in facts)
    return _unclear(
        fact,
        values,
        f"{_subject(fact, values[0].elements)}: в документе «{fact.document}» указано несколько "
        f"значений ({', '.join(stated)}), в модели {_model_text(fact, values)}.",
        "Программа не знает, какое верное.",
    )


def _no_such_room(fact: TableFact, values: Sequence[_Value]) -> ValidationIssue:
    return _unclear(
        fact,
        values,
        f"{_subject(fact, values[0].elements)}: {_stated(fact)}, такой площади нет ни у одного "
        f"помещения с этим номером. В модели: {_model_text(fact, values)}.",
    )


def _maybe(fact: TableFact, values: Sequence[_Value]) -> ValidationIssue:
    elements = values[0].elements
    return _unclear(
        fact,
        values,
        f"{_subject(fact, elements)}: возможно, на листе другая толщина. Рядом с маркой стоит "
        f"число {_number(fact.value * 1000)}, в модели {_model_text(fact, values)}.",
        "Проверьте лист.",
    )


def _unclear(fact: TableFact, values: Sequence[_Value], first: str, *rest: str) -> ValidationIssue:
    message = _sentences(first, _place(fact), *rest)
    kind = ConflictKind.AMBIGUOUS_MAPPING
    return _issue(RULE_AMBIGUOUS, Severity.WARNING, message, fact, values, kind)


def _between_documents(facts: Sequence[TableFact], *, has_model: bool) -> list[ValidationIssue]:
    """Values the model cannot confirm: two documents may still contradict each other."""

    issues: list[ValidationIssue] = []
    for group in _grouped(facts, lambda fact: (fact.quantity, fact.key)).values():
        by_document = _grouped(group, lambda fact: fact.document)
        for left, right in combinations(by_document.values(), 2):
            if left[0].kinds and right[0].kinds and not left[0].kinds & right[0].kinds:
                continue
            odd = [fact for fact in left if not any(_agree(fact, other) for other in right)]
            if odd:
                issues.append(_documents_disagree(odd[0], right, has_model=has_model))
    return issues


def _agree(first: TableFact, second: TableFact) -> bool:
    allowed = max(tolerance_of(first), tolerance_of(second))
    return abs(first.value - second.value) <= allowed


def _documents_disagree(
    fact: TableFact, others: Sequence[TableFact], *, has_model: bool
) -> ValidationIssue:
    other = others[0]
    stated = ", ".join(dict.fromkeys(shown_value(item.quantity, item.value) for item in others))
    share = abs(fact.value - other.value) / max(fact.value, other.value, _EPSILON)
    small = fact.quantity is TableQuantity.AREA and share <= _SMALL_AREA_SHARE
    unsure = small or len(others) > 1 or fact.quantity is TableQuantity.COUNT
    message = _sentences(
        f"{_subject(fact, ())}: {_stated(fact)}, в документе «{other.document}» {stated}.",
        f"Места: {fact.place or 'таблица'}; {other.place or 'таблица'}.",
        "С моделью эти значения сверить не удалось." if has_model else "",
    )
    return ValidationIssue(
        rule_id=_RULES[fact.quantity],
        severity=Severity.WARNING if unsure else Severity.ERROR,
        message=message,
        category=FindingCategory.CROSS_DOCUMENT,
        target_ref=fact.mark,
        property_name=_NOUNS[fact.quantity],
        operator=ComparisonOperator.EQUALS,
        expected_value=shown_value(fact.quantity, fact.value),
        observed_value=stated,
        problem_zone=_zone(fact, other),
        conflict_kind=ConflictKind.HARD_CONFLICT,
        source_id=fact.document,
        evidence_modality="table+table",
        evidence_refs=(fact_reference(fact), fact_reference(other)),
        origin="deterministic",
        match_method="mark",
        answer_nature="deterministic",
        gate_class="quality",
    )


def _zone(*facts: TableFact) -> ProblemZone | None:
    return next((fact.zone for fact in facts if fact.zone is not None), None)


def _subject(fact: TableFact, elements: Sequence[ModelElement]) -> str:
    return subject_of_mark(fact.mark, {element.kind for element in elements} or fact.kinds)


def subject_of_mark(mark: str, kinds: Collection[ElementKind]) -> str:
    noun = _ONE[next(iter(kinds))] if len(kinds) == 1 else "Марка"
    return mark if mark.casefold().startswith(noun.casefold()) else f"{noun} {mark}"


def _stated(fact: TableFact) -> str:
    layered = " (сумма слоёв)" if fact.layered else ""
    value = shown_value(fact.quantity, fact.value)
    return f"в документе «{fact.document}» {_NOUNS[fact.quantity]} {value}{layered}"


def _place(fact: TableFact) -> str:
    return f"Место в документе: {fact.place}." if fact.place else ""


def _sentences(*parts: str) -> str:
    # «3 шт.» already ends with a full stop.
    return " ".join(part.replace("шт..", "шт.") for part in parts if part)


def _model_text(fact: TableFact, values: Sequence[_Value]) -> str:
    if len(values) == 1:
        return shown_value(fact.quantity, values[0].number)
    shown = [
        f"{shown_value(fact.quantity, value.number)} ({len(value.elements)} шт.)"
        for value in values[:_MAX_LISTED]
    ]
    return ", ".join(shown) + (" и другие" if len(values) > _MAX_LISTED else "")


def shown_value(quantity: TableQuantity, value: float) -> str:
    if quantity is TableQuantity.THICKNESS:
        return f"{_number(value * 1000)} мм"
    return f"{_number(value)} {'м²' if quantity is TableQuantity.AREA else 'шт.'}"


def _number(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def fact_reference(fact: TableFact) -> str:
    return f"document:{fact.document}#{fact.place or 'table'}"


def _issue(
    rule_id: str,
    severity: Severity,
    message: str,
    fact: TableFact,
    values: Sequence[_Value],
    kind: ConflictKind,
) -> ValidationIssue:
    elements = [element for value in values for element in value.elements]
    sources = list(dict.fromkeys(filter(None, (_source(fact, element) for element in elements))))
    property_set, _dot, property_name = (sources[0] if sources else "").rpartition(".")
    return ValidationIssue(
        rule_id=rule_id,
        severity=severity,
        message=message,
        ifc_entity=elements[0].ifc_entity,
        category=FindingCategory.CROSS_DOCUMENT,
        target_ref=fact.mark,
        property_set=property_set or None,
        property_name=property_name or _NOUNS[fact.quantity],
        operator=ComparisonOperator.EQUALS,
        expected_value=shown_value(fact.quantity, fact.value),
        observed_value=_model_text(fact, values),
        element_guid=elements[0].global_id,
        problem_zone=fact.zone,
        conflict_kind=kind,
        source_id=fact.document,
        evidence_modality="table+ifc",
        evidence_refs=(
            fact_reference(fact),
            *(f"ifc:source:{source}" for source in sources),
            *(f"ifc:guid:{element.global_id}" for element in elements[:_MAX_GUIDS]),
        ),
        origin="deterministic",
        match_method="mark",
        answer_nature="deterministic",
        gate_class="quality",
    )


def _source(fact: TableFact, element: ModelElement) -> str:
    if fact.quantity is TableQuantity.THICKNESS:
        return element.thickness_source
    return element.area_source if fact.quantity is TableQuantity.AREA else ""


def _listed(facts: Sequence[TableFact]) -> str:
    marks = list(dict.fromkeys(fact.mark for fact in facts))
    more = f" и ещё {len(marks) - _MAX_LISTED}" if len(marks) > _MAX_LISTED else ""
    return ", ".join(marks[:_MAX_LISTED]) + more


def _absent(document: str, facts: Sequence[TableFact], *, none_found: bool) -> ValidationIssue:
    rooms = all(fact.quantity is TableQuantity.AREA for fact in facts)
    subject = "номеров помещений" if rooms else "марок"
    advice = "Проверьте их вручную."
    if none_found:
        where = "в имени помещения или в свойстве «Номер»"
        if not rooms:
            where = "в имени, в типе или в свойстве «Марка»"
        advice = f"Программа ищет их {where}."
    return _note(
        document,
        f"В модели нет {subject} из документа «{document}»: {_listed(facts)}.",
        "Их значения не сверены.",
        advice,
        zone=facts[0].zone,
        property_name="missing_in_model",
    )


def _without_value(document: str, facts: Sequence[TableFact]) -> ValidationIssue:
    rooms = all(fact.quantity is TableQuantity.AREA for fact in facts)
    what = "площади у помещений" if rooms else "толщины у элементов с маркой"
    return _note(
        document,
        f"В модели нет {what} {_listed(facts)}.",
        f"Значения из документа «{document}» с ней не сверены.",
        zone=facts[0].zone,
        property_name="missing_value_in_model",
    )


def _checked(document: str, compared: int, conflicts: int) -> ValidationIssue:
    return _note(
        document,
        f"Документ «{document}» сверен с моделью: позиций {compared}, расходится {conflicts}.",
        rule_id=RULE_CHECKED,
        severity=Severity.INFO,
    )


def _note(
    document: str,
    *sentences: str,
    zone: ProblemZone | None = None,
    rule_id: str = RULE_NOT_CHECKED,
    severity: Severity = Severity.WARNING,
    property_name: str | None = None,
) -> ValidationIssue:
    return ValidationIssue(
        rule_id=rule_id,
        severity=severity,
        message=_sentences(*sentences),
        category=FindingCategory.CROSS_DOCUMENT,
        property_name=property_name,
        problem_zone=zone,
        source_id=document,
        evidence_refs=(f"document:{document}#tables",),
        origin="deterministic",
        match_method="mark",
        answer_nature="deterministic",
        gate_class="quality",
    )


def other_revision_issue(document: str, own: str, model: str) -> ValidationIssue:
    """Two revisions differ on purpose, so their values are not compared."""

    return _note(
        document,
        f"Документ «{document}» не сверен с моделью: у него ревизия {own}, у модели {model}.",
        "Загрузите документ и модель одной ревизии.",
    )


__all__ = [
    "MARK_RULE_PREFIX",
    "MarkComparison",
    "RULE_AMBIGUOUS",
    "RULE_AREA",
    "RULE_CHECKED",
    "RULE_COUNT",
    "RULE_NOT_CHECKED",
    "RULE_THICKNESS",
    "compare_marks",
    "fact_reference",
    "layer_sums",
    "needed_kinds",
    "other_revision_issue",
    "shown_value",
    "subject_of_mark",
    "tolerance_of",
]
