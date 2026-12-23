"""Wall width of the model vs the thickness written on a sheet (source contradiction).

This is not a regulatory (SP) finding and not a project-TZ violation by itself.
It compares two pack sources of the same claimed revision. Missing values are
never coerced to zero. A mark usually names several walls: when only a part of
them has the width of the sheet, the result is ambiguous, not a hard conflict.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from aerobim.domain.mark_consistency import layer_sums
from aerobim.domain.mark_tables import mark_key
from aerobim.domain.models import (
    CapabilityState,
    CapabilityStatus,
    ComparisonOperator,
    ConflictKind,
    DrawingAnnotation,
    DrawingSource,
    FindingCategory,
    ProblemZone,
    Severity,
    ValidationIssue,
)
from aerobim.domain.quantity import (
    QuantityValue,
    parse_localized_number,
    parse_quantity,
    si_compare,
)
from aerobim.domain.target_ref import is_unrestricted_target_ref

RULE_ID = "AEROBIM-PD-RD-WALL-WIDTH"
RULE_VERSION = "1.0.0"
RULE_INCOMPLETE = "AEROBIM-PD-RD-INCOMPLETE"
RULE_AMBIGUOUS = "AEROBIM-PD-RD-AMBIGUOUS"
RULE_REVISION_MIXED = "AEROBIM-PD-RD-REVISION-MIXED"
RULE_PARSER = "AEROBIM-PD-RD-PARSER-ERROR"
RULE_UNSUPPORTED = "AEROBIM-PD-RD-UNSUPPORTED-INPUT"

LENGTH_MEASURES = frozenset({"thickness", "width", "толщина", "ширина"})
QTO_WIDTH = "Width"
IFC_ENTITY = "IFCWALL"
# 0.1 mm in metres — drawing millimetre integers vs IFC millimetre QTO.
COMPARE_EPSILON_M = 1e-4
CLAIM_BOUNDARY = (
    "synthetic source-contradiction (IFC Qto Width vs drawing text-layer); "
    "not a SP/regulatory finding; not product accuracy; not PD/RD completeness"
)

_RASTER_SUFFIXES = frozenset({".pdf", ".png", ".jpg", ".jpeg", ".webp"})
_CAD_SUFFIXES = frozenset({".dxf", ".dwg", ".rvt", ".nwd", ".nwc", ".rte", ".rfa"})
_TEXT_SUFFIXES = frozenset({".txt", ".json", ".md"})
_OFFICE_SUFFIXES = frozenset(
    {".docx", ".xlsx", ".xlsm", ".pptx", ".doc", ".xls", ".odt", ".ods"},
)
_SUPPORTED_DRAWING_SUFFIXES = _RASTER_SUFFIXES | _CAD_SUFFIXES | _TEXT_SUFFIXES | _OFFICE_SUFFIXES


@dataclass(frozen=True)
class IfcQuantityObservation:
    global_id: str
    name: str
    quantity_name: str
    value: QuantityValue
    ifc_entity: str = IFC_ENTITY
    ifc_path: Path | None = None
    ifc_sha256: str | None = None
    ifc_revision: str | None = None
    marks: frozenset[str] = frozenset()
    """Keys of the marks of the wall: from its name, its type and its properties."""
    layers_m: tuple[float, ...] = ()
    width_source: str = "Qto_WallBaseQuantities.Width"


@dataclass(frozen=True)
class DrawingIfcConsistencyResult:
    issues: tuple[ValidationIssue, ...]
    capability: CapabilityStatus | None
    ran: bool


def length_measure_annotations(
    annotations: Sequence[DrawingAnnotation],
) -> tuple[DrawingAnnotation, ...]:
    return tuple(
        annotation
        for annotation in annotations
        if (annotation.measure_name or "").strip().casefold() in LENGTH_MEASURES
    )


def parse_annotation_length(annotation: DrawingAnnotation) -> QuantityValue | None:
    """Return SI length or None. Empty / unparsed is None — never 0.0."""

    raw = (annotation.observed_value or "").strip()
    if not raw:
        return None
    number = parse_localized_number(raw)
    if number is None:
        return None
    unit = (annotation.unit or "").strip()
    if not unit:
        return None
    quantity = parse_quantity(number, unit)
    if quantity.si_value is None or quantity.dimension != "length":
        return None
    return quantity


def _revision_pair(
    ifc_revision: str | None, drawing_revision: str | None
) -> tuple[str | None, str | None]:
    left = (ifc_revision or "").strip() or None
    right = (drawing_revision or "").strip() or None
    return left, right


def mixed_revision_kind(
    ifc_revision: str | None, drawing_revision: str | None
) -> ConflictKind | None:
    left, right = _revision_pair(ifc_revision, drawing_revision)
    if left and right and left.casefold() != right.casefold():
        return ConflictKind.VERSION_MISMATCH
    if bool(left) != bool(right):
        return ConflictKind.AMBIGUOUS_MAPPING
    return None


def drawing_file_unsupported(source: DrawingSource) -> bool:
    if source.path is None:
        return False
    suffix = source.path.suffix.lower()
    if not suffix:
        return True
    return suffix not in _SUPPORTED_DRAWING_SUFFIXES


def _rule_ref() -> str:
    return f"rule:{RULE_ID}@{RULE_VERSION}"


def _issue(
    *,
    rule_id: str,
    severity: Severity,
    message: str,
    conflict_kind: ConflictKind | None,
    annotation: DrawingAnnotation | None = None,
    observation: IfcQuantityObservation | None = None,
    expected_value: str | None = None,
    observed_value: str | None = None,
    unit: str | None = None,
    evidence_refs: tuple[str, ...] = (),
    drawing_source: DrawingSource | None = None,
    ifc_revision: str | None = None,
    extra_evidence: tuple[str, ...] = (),
) -> ValidationIssue:
    zone = annotation.problem_zone if annotation is not None else None
    drawing_path = drawing_source.path if drawing_source is not None else None
    drawing_rev = drawing_source.revision if drawing_source is not None else None
    drawing_sha = drawing_source.sha256 if drawing_source is not None else None
    refs = [_rule_ref(), f"claim_boundary:{CLAIM_BOUNDARY}", *extra_evidence, *evidence_refs]
    if observation is not None and observation.ifc_sha256:
        rev = observation.ifc_revision or ifc_revision or "unspecified"
        refs.append(f"ifc:{observation.ifc_sha256}@{rev}#guid:{observation.global_id}")
    elif observation is not None:
        refs.append(f"ifc:guid:{observation.global_id}")
    if drawing_path is not None:
        rev = drawing_rev or "unspecified"
        digest = drawing_sha or drawing_path.name
        page = zone.page_number if zone is not None else None
        locator = f"page:{page}" if page is not None else "page:unknown"
        refs.append(f"drawing:{digest}@{rev}#{locator}")
    if annotation is not None:
        refs.append(f"sheet:{annotation.sheet_id}#{annotation.target_ref}")
    return ValidationIssue(
        rule_id=rule_id,
        severity=severity,
        message=message,
        ifc_entity=IFC_ENTITY,
        category=FindingCategory.CROSS_DOCUMENT,
        target_ref=annotation.target_ref if annotation is not None else None,
        property_set="Qto_WallBaseQuantities",
        property_name=QTO_WIDTH,
        operator=ComparisonOperator.EQUALS,
        expected_value=expected_value,
        observed_value=observed_value,
        unit=unit,
        element_guid=observation.global_id if observation is not None else None,
        problem_zone=zone,
        conflict_kind=conflict_kind,
        source_id="pd-rd-wall-width",
        evidence_modality="drawing+ifc",
        origin="deterministic",
        match_method="target_ref+qto_width",
        evidence_refs=tuple(dict.fromkeys(refs)),
        answer_nature="deterministic",
        gate_class="quality",
    )


def _sheet_name(source: DrawingSource) -> str:
    return source.sheet_id or (source.path.name if source.path is not None else "без имени")


def _wall_name(mark: str) -> str:
    return mark if mark.casefold().startswith("стена") else f"Стена {mark}"


def _millimetres(metres: float | None) -> str:
    return f"{round((metres or 0.0) * 1000, 1):g} мм".replace(".", ",")


def _widths(items: Sequence[IfcQuantityObservation]) -> str:
    return ", ".join(dict.fromkeys(_millimetres(item.value.si_value) for item in items))


def _matching(
    annotation: DrawingAnnotation, observations: Sequence[IfcQuantityObservation]
) -> list[IfcQuantityObservation]:
    """Walls the mark on the sheet names: by the name itself or by one of the marks."""

    name = annotation.target_ref.strip().casefold()
    key = mark_key(annotation.target_ref)
    return [
        item
        for item in observations
        if item.quantity_name.casefold() == QTO_WIDTH.casefold()
        and (item.name.strip().casefold() == name or key in item.marks)
    ]


def _same_width(value: QuantityValue, observation: IfcQuantityObservation) -> bool:
    """A sheet may state the masonry alone, while the wall of the model has plaster on it."""

    if si_compare(value, observation.value, epsilon=COMPARE_EPSILON_M):
        return True
    return value.si_value is not None and any(
        abs(value.si_value - part) <= COMPARE_EPSILON_M for part in layer_sums(observation.layers_m)
    )


def compare_drawing_length_to_ifc(
    *,
    annotations: Sequence[DrawingAnnotation],
    observations: Sequence[IfcQuantityObservation],
    drawing_sources: Sequence[DrawingSource] = (),
    ifc_revision: str | None = None,
    ifc_path: Path | None = None,
    ifc_sha256: str | None = None,
) -> DrawingIfcConsistencyResult:
    """Compare drawing thickness/width annotations to unique IFC wall Width QTO."""

    issues: list[ValidationIssue] = []
    length_anns = length_measure_annotations(annotations)
    sources_by_sheet = {
        (source.sheet_id or (source.path.stem.upper() if source.path is not None else "")): source
        for source in drawing_sources
    }

    for source in drawing_sources:
        if drawing_file_unsupported(source):
            suffix = source.path.suffix if source.path is not None else ""
            issues.append(
                _issue(
                    rule_id=RULE_UNSUPPORTED,
                    severity=Severity.WARNING,
                    message=(
                        f"Лист {_sheet_name(source)} не сверен с моделью: формат "
                        f"{suffix or 'без расширения'} программа не читает."
                    ),
                    conflict_kind=None,
                    drawing_source=source,
                    extra_evidence=("cannot_verify:unsupported_input",),
                )
            )

    if not length_anns and not issues:
        return DrawingIfcConsistencyResult(issues=(), capability=None, ran=False)

    mixed_kinds: list[ConflictKind] = []
    for source in drawing_sources:
        kind = mixed_revision_kind(ifc_revision, source.revision)
        if kind is not None:
            mixed_kinds.append(kind)

    if ConflictKind.VERSION_MISMATCH in mixed_kinds:
        issues.append(
            _issue(
                rule_id=RULE_REVISION_MIXED,
                severity=Severity.ERROR,
                message=(
                    "Модель и листы разных ревизий, поэтому толщины не сверены. "
                    "Загрузите комплект одной ревизии."
                ),
                conflict_kind=ConflictKind.VERSION_MISMATCH,
                drawing_source=drawing_sources[0] if drawing_sources else None,
                ifc_revision=ifc_revision,
                extra_evidence=(
                    f"ifc_revision:{ifc_revision or 'unspecified'}",
                    "drawing_revision:"
                    + (
                        drawing_sources[0].revision
                        if drawing_sources and drawing_sources[0].revision
                        else "unspecified"
                    ),
                ),
            )
        )
        return DrawingIfcConsistencyResult(
            issues=tuple(issues),
            capability=CapabilityStatus(
                CapabilityState.NOT_VERIFIED,
                "IFC and drawing revisions differ; wall-width compare skipped",
            ),
            ran=True,
        )

    if ConflictKind.AMBIGUOUS_MAPPING in mixed_kinds:
        issues.append(
            _issue(
                rule_id=RULE_INCOMPLETE,
                severity=Severity.WARNING,
                message=(
                    "Ревизия указана только у модели или только у листа, поэтому толщины "
                    "не сверены. Укажите ревизию у обоих файлов."
                ),
                conflict_kind=ConflictKind.AMBIGUOUS_MAPPING,
                drawing_source=drawing_sources[0] if drawing_sources else None,
                ifc_revision=ifc_revision,
                extra_evidence=("cannot_verify:one_sided_revision",),
            )
        )
        return DrawingIfcConsistencyResult(
            issues=tuple(issues),
            capability=CapabilityStatus(
                CapabilityState.NOT_VERIFIED,
                "one-sided revision markers; wall-width compare skipped",
            ),
            ran=True,
        )

    if not length_anns:
        return DrawingIfcConsistencyResult(
            issues=tuple(issues),
            capability=CapabilityStatus(
                CapabilityState.NOT_VERIFIED,
                "drawing input present but no comparable length annotation",
            )
            if issues
            else None,
            ran=bool(issues),
        )

    ran = True
    comparable = 0
    for annotation in length_anns:
        drawing_source = sources_by_sheet.get(annotation.sheet_id)
        if drawing_source is None and drawing_sources:
            drawing_source = drawing_sources[0]
        parsed = parse_annotation_length(annotation)
        if parsed is None:
            issues.append(
                _issue(
                    rule_id=RULE_INCOMPLETE,
                    severity=Severity.WARNING,
                    message=(
                        f"На листе {annotation.sheet_id} не прочитана толщина у марки "
                        f"{annotation.target_ref}. Она не сверена с моделью."
                    ),
                    conflict_kind=ConflictKind.UNPARSED_NUMERIC,
                    annotation=annotation,
                    drawing_source=drawing_source,
                    observed_value=annotation.observed_value,
                    unit=annotation.unit,
                    extra_evidence=("cannot_verify:missing_or_unparsed_drawing_value",),
                )
            )
            continue
        if is_unrestricted_target_ref(annotation.target_ref):
            issues.append(
                _issue(
                    rule_id=RULE_AMBIGUOUS,
                    severity=Severity.WARNING,
                    message=(
                        f"На листе {annotation.sheet_id} указана толщина "
                        f"{_millimetres(parsed.si_value)}, но не сказано, к какой стене она "
                        "относится. Она не сверена с моделью."
                    ),
                    conflict_kind=ConflictKind.AMBIGUOUS_MAPPING,
                    annotation=annotation,
                    drawing_source=drawing_source,
                    extra_evidence=("cannot_verify:unrestricted_target_ref",),
                )
            )
            continue
        subject = _wall_name(annotation.target_ref)
        matches = _matching(annotation, observations)
        measured = [item for item in matches if item.value.si_value is not None]
        if not measured:
            missing = "нет толщины" if matches else "нет стены с такой маркой"
            issues.append(
                _issue(
                    rule_id=RULE_INCOMPLETE,
                    severity=Severity.WARNING,
                    message=(
                        f"{subject}: на листе {annotation.sheet_id} толщина "
                        f"{_millimetres(parsed.si_value)}, в модели {missing}. "
                        "Толщина не сверена."
                    ),
                    conflict_kind=ConflictKind.AMBIGUOUS_MAPPING,
                    annotation=annotation,
                    observation=matches[0] if matches else None,
                    drawing_source=drawing_source,
                    extra_evidence=(
                        "cannot_verify:ifc_width_missing"
                        if matches
                        else "cannot_verify:no_ifc_match",
                    ),
                )
            )
            continue
        odd = [item for item in measured if not _same_width(parsed, item)]
        if odd and len(odd) < len(measured):
            guids = ",".join(item.global_id for item in measured)
            issues.append(
                _issue(
                    rule_id=RULE_AMBIGUOUS,
                    severity=Severity.WARNING,
                    message=(
                        f"{subject}: на листе {annotation.sheet_id} толщина "
                        f"{_millimetres(parsed.si_value)}, а в модели у стен с этой маркой "
                        f"она разная: {_widths(measured)}. Проверьте марку и размер."
                    ),
                    conflict_kind=ConflictKind.AMBIGUOUS_MAPPING,
                    annotation=annotation,
                    drawing_source=drawing_source,
                    extra_evidence=(f"cannot_verify:ambiguous_ifc_match:{guids}",),
                )
            )
            continue
        comparable += 1
        if not odd:
            continue
        observation = odd[0]
        more = f" Стен с этой маркой: {len(odd)}." if len(odd) > 1 else ""
        issues.append(
            _issue(
                rule_id=RULE_ID,
                severity=Severity.ERROR,
                message=(
                    f"{subject}: на листе {annotation.sheet_id} толщина "
                    f"{_millimetres(parsed.si_value)}, в модели {_widths(odd)}.{more}"
                ),
                conflict_kind=ConflictKind.HARD_CONFLICT,
                annotation=annotation,
                observation=observation,
                expected_value=_widths(odd),
                observed_value=_millimetres(parsed.si_value),
                drawing_source=drawing_source,
                ifc_revision=ifc_revision,
                extra_evidence=(
                    f"ifc_path:{ifc_path}" if ifc_path is not None else "ifc_path:unknown",
                    f"ifc_sha256:{ifc_sha256 or 'unknown'}",
                    f"drawing_value_si_m:{parsed.si_value}",
                    f"ifc_value_si_m:{observation.value.si_value}",
                    f"ifc_width_source:{observation.width_source}",
                    *(f"ifc:guid:{item.global_id}" for item in odd[1:]),
                    "finding_class:source_contradiction",
                ),
            )
        )

    if issues and comparable == 0:
        capability = CapabilityStatus(
            CapabilityState.NOT_VERIFIED,
            "wall-width compare did not complete a unique SI match",
        )
    else:
        capability = CapabilityStatus(
            CapabilityState.OK,
            "wall-width drawing↔IFC compare evaluated",
        )
    return DrawingIfcConsistencyResult(issues=tuple(issues), capability=capability, ran=ran)


def parser_failure_issue(source: DrawingSource, exc: BaseException) -> ValidationIssue:
    return ValidationIssue(
        rule_id=RULE_PARSER,
        severity=Severity.WARNING,
        message=(
            f"Лист {_sheet_name(source)} не прочитан: файл повреждён или это не PDF и не "
            "картинка. Всё, что на нём есть, осталось непроверенным."
        ),
        category=FindingCategory.DRAWING_VALIDATION,
        source_id="pd-rd-wall-width",
        origin="deterministic",
        evidence_refs=(
            _rule_ref(),
            "cannot_verify:parser_error",
            f"error:{type(exc).__name__}: {exc}",
            f"claim_boundary:{CLAIM_BOUNDARY}",
        ),
        problem_zone=ProblemZone(
            sheet_id=source.sheet_id,
            page_number=1,
        ),
        answer_nature="deterministic",
        gate_class="quality",
    )


__all__ = [
    "CLAIM_BOUNDARY",
    "COMPARE_EPSILON_M",
    "DrawingIfcConsistencyResult",
    "IFC_ENTITY",
    "IfcQuantityObservation",
    "LENGTH_MEASURES",
    "QTO_WIDTH",
    "RULE_AMBIGUOUS",
    "RULE_ID",
    "RULE_INCOMPLETE",
    "RULE_PARSER",
    "RULE_REVISION_MIXED",
    "RULE_UNSUPPORTED",
    "RULE_VERSION",
    "compare_drawing_length_to_ifc",
    "drawing_file_unsupported",
    "length_measure_annotations",
    "mixed_revision_kind",
    "parse_annotation_length",
    "parser_failure_issue",
]
