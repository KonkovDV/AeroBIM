"""What a package is made of, and what that leaves unchecked.

A comparison needs two sides. A model alone, documents without a model and a
model file that did not open are named in the report and hold the outcome back:
half of a building, or nothing at all, must not read as a finished check.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from aerobim.domain.models import FindingCategory, Severity, ValidationIssue

RULE_MODEL_UNREAD = "AEROBIM-MODEL-UNREAD"
RULE_ONLY_MODEL = "AEROBIM-PACKAGE-ONLY-MODEL"
RULE_NO_MODEL = "AEROBIM-PACKAGE-NO-MODEL"


class ModelProblem(StrEnum):
    TRUNCATED = "truncated"
    UNKNOWN_SCHEMA = "unknown-schema"
    DAMAGED = "damaged"
    EMPTY = "empty"


_REASONS: dict[ModelProblem, tuple[str, str]] = {
    ModelProblem.TRUNCATED: (
        "файл обрывается, конца в нём нет",
        "Так бывает после прерванной выгрузки или копирования. Выгрузите модель заново.",
    ),
    ModelProblem.UNKNOWN_SCHEMA: (
        "программа не знает версию формата {detail}",
        "Выгрузите модель в IFC 2x3, IFC4 или IFC4x3.",
    ),
    ModelProblem.DAMAGED: (
        "файл повреждён или это не IFC",
        "Откройте его в своей программе и выгрузите в IFC заново.",
    ),
    ModelProblem.EMPTY: (
        "в файле нет ни одного элемента здания",
        "Проверьте настройки выгрузки: в файл должны попасть стены, помещения и другие элементы.",
    ),
}


@dataclass(frozen=True)
class ModelReading:
    """Whether a model file opens as a whole building model."""

    problem: ModelProblem | None = None
    detail: str = ""

    @property
    def reason(self) -> str:
        """Why the file was refused, for people. Empty for a readable model."""

        if self.problem is None:
            return ""
        return _REASONS[self.problem][0].format(detail=self.detail or "файла")

    @property
    def advice(self) -> str:
        return "" if self.problem is None else _REASONS[self.problem][1]


@dataclass(frozen=True)
class PackageComposition:
    has_model: bool
    has_sheets: bool = False
    has_ids: bool = False
    has_unclear_documents: bool = False
    """Documents that gave findings of their own: unread, not understood, read in part."""
    requirements: int = 0
    table_rows: int = 0
    model_unread: ModelReading | None = None
    model_name: str = ""

    @property
    def empty(self) -> bool:
        return not (
            self.has_model
            or self.model_unread
            or self.has_sheets
            or self.has_ids
            or self.has_unclear_documents
            or self.requirements
            or self.table_rows
        )


def composition_issues(package: PackageComposition) -> tuple[ValidationIssue, ...]:
    """Why this package cannot be checked in full. Any finding here blocks the outcome."""

    if package.model_unread is not None:
        return (
            _finding(
                RULE_MODEL_UNREAD,
                f"Модель «{package.model_name}» не проверена: {package.model_unread.reason}. "
                f"{package.model_unread.advice}",
                "cannot_verify:model_unread",
            ),
        )
    if not package.has_model:
        return (_finding(RULE_NO_MODEL, _no_model_text(package), "cannot_verify:no_model"),)
    if not (
        package.has_sheets
        or package.has_ids
        or package.has_unclear_documents
        or package.requirements
        or package.table_rows
    ):
        return (
            _finding(
                RULE_ONLY_MODEL,
                "В комплекте только модель, сверить её не с чем. "
                "Добавьте лист PDF, ведомость Excel или Word, техническое задание.",
                "cannot_verify:only_model",
            ),
        )
    return ()


def _no_model_text(package: PackageComposition) -> str:
    waiting = [
        f"{noun}: {count}"
        for noun, count in (
            ("требований", package.requirements),
            ("строк таблиц", package.table_rows),
        )
        if count
    ]
    if waiting:
        unchecked = f"С моделью не сверено – {', '.join(waiting)}."
    else:
        unchecked = "Документы сверены только между собой."
    return (
        f"В комплекте нет модели IFC. {unchecked} Добавьте файл IFC и запустите проверку ещё раз."
    )


def _finding(rule_id: str, message: str, evidence: str) -> ValidationIssue:
    return ValidationIssue(
        rule_id=rule_id,
        severity=Severity.WARNING,
        message=message,
        category=FindingCategory.CROSS_DOCUMENT,
        origin="deterministic",
        evidence_refs=(evidence,),
        answer_nature="deterministic",
        gate_class="quality",
    )


__all__ = [
    "ModelProblem",
    "ModelReading",
    "PackageComposition",
    "RULE_MODEL_UNREAD",
    "RULE_NO_MODEL",
    "RULE_ONLY_MODEL",
    "composition_issues",
]
