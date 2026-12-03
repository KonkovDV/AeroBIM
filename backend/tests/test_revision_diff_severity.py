"""RTA-15: a finding whose severity moved between revisions is not hidden under still_reported."""

from __future__ import annotations

import itertools
import json
from pathlib import Path

from aerobim.domain.models import (
    FindingCategory,
    Severity,
    ValidationIssue,
    ValidationReport,
    ValidationSummary,
)
from aerobim.domain.revision_diff import compare_report_revisions
from aerobim.presentation.http.report_html import render_report_html

# Independent statement of the rule, kept apart from revision_diff.py.
STRICTNESS = {Severity.ERROR: 0, Severity.WARNING: 1, Severity.INFO: 2}


def _strictest(severities: tuple[Severity, ...]) -> Severity:
    return min(severities, key=STRICTNESS.__getitem__)


def _issue(
    severity: Severity, *, finding_id: str | None = "f1", target: str = "W-1"
) -> ValidationIssue:
    return ValidationIssue(
        rule_id="R1",
        severity=severity,
        message="m",
        category=FindingCategory.IFC_VALIDATION,
        finding_id=finding_id,
        target_ref=target,
    )


def _report(report_id: str, issues: list[ValidationIssue]) -> ValidationReport:
    return ValidationReport(
        report_id=report_id,
        request_id="req",
        ifc_path=Path("m.ifc"),
        created_at="2026-12-03T00:00:00Z",
        requirements=(),
        issues=tuple(issues),
        summary=ValidationSummary(0, len(issues), 0, 0, True),
    )


def test_escalation_from_warning_to_error_is_listed() -> None:
    diff = compare_report_revisions(
        _report("old", [_issue(Severity.WARNING)]),
        _report("new", [_issue(Severity.ERROR)]),
    )
    record = diff.to_dict()
    assert record["still_reported"] == ["fid:f1"]
    assert record["severity_changed"] == [
        {"key": "fid:f1", "old_severity": "warning", "new_severity": "error"}
    ]
    assert record["summary"]["severity_changed"] == 1
    assert "severity_changed" in record["note"]
    assert "passed" not in json.dumps(record).replace("summary.passed", "")


def test_unchanged_severity_lists_nothing() -> None:
    diff = compare_report_revisions(
        _report("old", [_issue(Severity.ERROR)]),
        _report("new", [_issue(Severity.ERROR)]),
    )
    assert diff.to_dict()["severity_changed"] == []
    assert diff.summary()["severity_changed"] == 0


def test_diff_and_rule_agree_on_every_severity_pair_and_duplicate() -> None:
    severities = tuple(Severity)
    shapes = [
        combo
        for size in (1, 2)
        for combo in itertools.combinations_with_replacement(severities, size)
    ]
    disagreements = []
    for old_rows, new_rows in itertools.product(shapes, shapes):
        diff = compare_report_revisions(
            _report("old", [_issue(severity) for severity in old_rows]),
            _report("new", [_issue(severity) for severity in new_rows]),
        )
        old_strict, new_strict = _strictest(old_rows), _strictest(new_rows)
        expected = (
            []
            if old_strict is new_strict
            else [
                {
                    "key": "fid:f1",
                    "old_severity": old_strict.value,
                    "new_severity": new_strict.value,
                }
            ]
        )
        actual = diff.to_dict()["severity_changed"]
        if actual != expected or diff.still_reported != ("fid:f1",):
            disagreements.append((old_rows, new_rows, actual, expected))
    assert disagreements == []


def test_composite_keys_carry_their_own_severity() -> None:
    diff = compare_report_revisions(
        _report(
            "old",
            [
                _issue(Severity.INFO, finding_id=None, target="A"),
                _issue(Severity.ERROR, finding_id=None, target="B"),
            ],
        ),
        _report(
            "new",
            [
                _issue(Severity.ERROR, finding_id=None, target="A"),
                _issue(Severity.ERROR, finding_id=None, target="B"),
            ],
        ),
    )
    changes = diff.to_dict()["severity_changed"]
    assert len(changes) == 1
    assert '"A"' in changes[0]["key"]
    assert (changes[0]["old_severity"], changes[0]["new_severity"]) == ("info", "error")


def test_new_and_gone_findings_are_not_severity_changes() -> None:
    diff = compare_report_revisions(
        _report("old", [_issue(Severity.WARNING, finding_id="gone")]),
        _report("new", [_issue(Severity.ERROR, finding_id="new")]),
    )
    assert diff.to_dict()["severity_changed"] == []
    assert diff.newly_reported == ("fid:new",)
    assert diff.no_longer_reported == ("fid:gone",)


def test_html_export_shows_the_severity_change() -> None:
    diff = compare_report_revisions(
        _report("old", [_issue(Severity.WARNING)]),
        _report("new", [_issue(Severity.ERROR)]),
    )
    html = render_report_html(
        "r" * 32,
        {
            "summary": {
                "passed": False,
                "issue_count": 1,
                "error_count": 1,
                "warning_count": 0,
                "requirement_count": 0,
            },
            "issues": [],
            "revision_diff": diff.to_dict(),
        },
    )
    assert "сменилась строгость" in html
    assert "fid:f1: warning → error" in html
