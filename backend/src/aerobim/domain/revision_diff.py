"""Revision diff (P1): compare findings between two package report revisions.

Verdict-neutral observability (competitive P1 «revision control»): given two
``ValidationReport``s of the same package at different revisions, report which findings
are newly reported, no-longer reported, or still reported, plus the finding-referenced
IFC element-GUID delta (appeared / disappeared elements).

ЧЕСТНО (после урока карты покрытия): ``no_longer_reported`` означает «было в старой,
нет в новой» — это НЕ утверждение «исправлено» (проверка могла просто не выполниться;
сверяйте с картой покрытия). Сравниваются ТОЛЬКО находки + элементы, на которые они
ссылаются, а не полный инвентарь IFC. Не читает и не выставляет ``summary.passed`` (ADR-001).

Ограничение схемы ключа: если у одной и той же находки ``finding_id`` появляется между
ревизиями, она отобразится и как ``no_longer_reported``, и как ``newly_reported`` (churn).

Смена severity (RTA-15): находка с тем же ключом остаётся в ``still_reported``, но если её
severity между ревизиями изменилась, она дополнительно попадает в ``severity_changed`` со
старым и новым значением. Предупреждение, ставшее ошибкой, не прячется под «по-прежнему
есть». Если в отчёте несколько строк с одним ключом, сравнивается самая строгая из них.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from aerobim.domain.models import Severity, ValidationIssue, ValidationReport

# Strictest first; a key with several rows is read at its strictest severity.
_SEVERITY_RANK: dict[str, int] = {
    Severity.ERROR.value: 0,
    Severity.WARNING.value: 1,
    Severity.INFO.value: 2,
}


def _finding_key(issue: ValidationIssue) -> str:
    """Stable identity: prefer finding_id, else a deterministic composite."""
    if issue.finding_id:
        return f"fid:{issue.finding_id}"
    parts = (
        issue.rule_id or "",
        issue.category.value,
        issue.element_guid or "",
        issue.target_ref or "",
        issue.source_id or "",
    )
    # json.dumps is delimiter-proof: a '|' inside any field cannot shift key
    # boundaries and collapse two distinct findings into one (false still_reported).
    return "key:" + json.dumps(parts, ensure_ascii=True, separators=(",", ":"))


def _finding_keys(issues: Sequence[ValidationIssue]) -> set[str]:
    return {_finding_key(issue) for issue in issues}


def _element_guids(issues: Sequence[ValidationIssue]) -> set[str]:
    return {issue.element_guid for issue in issues if issue.element_guid}


def _severity_value(issue: ValidationIssue) -> str:
    return str(getattr(issue.severity, "value", issue.severity)).strip().lower()


def _strictest_severity_by_key(issues: Sequence[ValidationIssue]) -> dict[str, str]:
    strictest: dict[str, str] = {}
    for issue in issues:
        key = _finding_key(issue)
        severity = _severity_value(issue)
        held = strictest.get(key)
        if held is None or _SEVERITY_RANK.get(severity, len(_SEVERITY_RANK)) < _SEVERITY_RANK.get(
            held, len(_SEVERITY_RANK)
        ):
            strictest[key] = severity
    return strictest


@dataclass(frozen=True)
class SeverityChange:
    """A finding reported in both revisions whose strictest severity moved."""

    key: str
    old_severity: str
    new_severity: str

    def to_dict(self) -> dict[str, str]:
        return {
            "key": self.key,
            "old_severity": self.old_severity,
            "new_severity": self.new_severity,
        }


@dataclass(frozen=True)
class RevisionDiff:
    """Finding + finding-referenced element delta between two report revisions."""

    old_report_id: str
    new_report_id: str
    old_revision: str | None
    new_revision: str | None
    newly_reported: tuple[str, ...]
    no_longer_reported: tuple[str, ...]
    still_reported: tuple[str, ...]
    elements_only_in_old: tuple[str, ...]
    elements_only_in_new: tuple[str, ...]
    compare_kind: str = "unrelated_reports"
    severity_changed: tuple[SeverityChange, ...] = ()

    def summary(self) -> dict[str, int]:
        return {
            "newly_reported": len(self.newly_reported),
            "no_longer_reported": len(self.no_longer_reported),
            "still_reported": len(self.still_reported),
            "severity_changed": len(self.severity_changed),
            "elements_only_in_old": len(self.elements_only_in_old),
            "elements_only_in_new": len(self.elements_only_in_new),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "artifact": "revision-diff",
            "note": (
                "finding delta between two report revisions; 'no_longer_reported' means "
                "present-in-old/absent-in-new and does NOT claim 'resolved' (check may not "
                "have re-run); a finding in both revisions whose severity moved stays in "
                "'still_reported' and is also listed in 'severity_changed'; "
                "verdict-neutral — does NOT set summary.passed (ADR-001)"
            ),
            "old_report_id": self.old_report_id,
            "new_report_id": self.new_report_id,
            "old_revision": self.old_revision,
            "new_revision": self.new_revision,
            "newly_reported": list(self.newly_reported),
            "no_longer_reported": list(self.no_longer_reported),
            "still_reported": list(self.still_reported),
            "severity_changed": [change.to_dict() for change in self.severity_changed],
            "elements_only_in_old": list(self.elements_only_in_old),
            "elements_only_in_new": list(self.elements_only_in_new),
            "compare_kind": self.compare_kind,
            "summary": self.summary(),
        }


def _lineage_token(report: ValidationReport) -> str:
    container = (report.information_container_id or "").strip()
    if container:
        return f"container:{container.casefold()}"
    project = (report.project_name or "").strip()
    if project:
        return f"project:{project.casefold()}"
    return ""


def compare_report_revisions(old: ValidationReport, new: ValidationReport) -> RevisionDiff:
    """Deterministically diff findings + referenced elements across two revisions.

    Verdict-neutral: reads only issues + identity/revision metadata, never
    ``summary.passed``. Keys are sorted for reproducibility.
    Same-package lineage is recorded; this is still a finding delta, not geometry.
    """
    old_keys = _finding_keys(old.issues)
    new_keys = _finding_keys(new.issues)
    old_severity = _strictest_severity_by_key(old.issues)
    new_severity = _strictest_severity_by_key(new.issues)
    still = sorted(new_keys & old_keys)
    severity_changed = tuple(
        SeverityChange(key=key, old_severity=old_severity[key], new_severity=new_severity[key])
        for key in still
        if old_severity[key] != new_severity[key]
    )
    old_elements = _element_guids(old.issues)
    new_elements = _element_guids(new.issues)
    old_line = _lineage_token(old)
    new_line = _lineage_token(new)
    same_lineage = bool(old_line and new_line and old_line == new_line)
    return RevisionDiff(
        old_report_id=old.report_id,
        new_report_id=new.report_id,
        old_revision=old.revision,
        new_revision=new.revision,
        newly_reported=tuple(sorted(new_keys - old_keys)),
        no_longer_reported=tuple(sorted(old_keys - new_keys)),
        still_reported=tuple(still),
        elements_only_in_old=tuple(sorted(old_elements - new_elements)),
        elements_only_in_new=tuple(sorted(new_elements - old_elements)),
        compare_kind="same_package" if same_lineage else "unrelated_reports",
        severity_changed=severity_changed,
    )


__all__ = [
    "RevisionDiff",
    "SeverityChange",
    "compare_report_revisions",
]
