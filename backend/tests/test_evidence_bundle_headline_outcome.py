"""The evidence-bundle HTML colours its status line by the package outcome.

The line used to take its colour from ``summary.passed`` alone, so a package
that only waits for an expert (REVIEW_REQUIRED) was painted as a failure,
while the report headline painted it as review. The expected classes are
written out here, apart from the code.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from aerobim.domain.package_outcome import PackageOutcome, summary_passed_from_outcome
from aerobim.tools.export_evidence_bundle import _derived_outcome, _render_bundle_html

_TOOL = (
    Path(__file__).resolve().parents[1] / "src" / "aerobim" / "tools" / "export_evidence_bundle.py"
)

# derived outcome -> (summary.passed, HTML class of the status line)
EXPECTED: dict[str, tuple[bool, str]] = {
    "PASS": (True, "pass"),
    "PASS_WITH_WARNINGS": (True, "pass"),
    "REVIEW_REQUIRED": (False, "review-required"),
    "BLOCKED": (False, "fail"),
    "FAILED": (False, "fail"),
}


def _report(outcome: PackageOutcome | None = None) -> SimpleNamespace:
    summary = SimpleNamespace(
        passed=outcome is not None and summary_passed_from_outcome(outcome),
        outcome=outcome,
        error_count=0,
        warning_count=0,
        issue_count=0,
    )
    return SimpleNamespace(report_id="r" * 32, issues=[], summary=summary)


def _status_line(html_text: str) -> tuple[str, str]:
    match = re.search(r'<p class="([\w-]+)">\s*summary\.passed=(\w+)', html_text)
    assert match is not None
    return match.group(1), match.group(2)


def test_the_cases_cover_every_outcome() -> None:
    assert set(EXPECTED) == {outcome.name for outcome in PackageOutcome}
    for outcome in PackageOutcome:
        assert EXPECTED[outcome.name][0] is summary_passed_from_outcome(outcome)


@pytest.mark.parametrize("derived", sorted(EXPECTED))
def test_status_line_class_follows_the_outcome(derived: str) -> None:
    passed, css_class = EXPECTED[derived]
    html_text = _render_bundle_html(
        report=_report(),
        pack_id="pack",
        derived=derived,
        coverage={},
        code_version="test",
        enforced_passed=passed,
    )
    # The verifier reads the PASSED / FAILED text; only the colour changes.
    assert _status_line(html_text) == (css_class, "PASSED" if passed else "FAILED")
    assert f"derived_outcome={derived}" in html_text
    assert re.search(rf"\.{re.escape(css_class)} \{{ color: #[0-9a-f]{{6}}; \}}", html_text)


@pytest.mark.parametrize("outcome", list(PackageOutcome))
def test_derived_outcome_names_the_stored_outcome(outcome: PackageOutcome) -> None:
    assert _derived_outcome(_report(outcome), {}) == outcome.name


def test_status_class_is_not_built_from_passed_alone() -> None:
    hits = []
    tree = ast.parse(_TOOL.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.IfExp):
            branches = {
                branch.value
                for branch in (node.body, node.orelse)
                if isinstance(branch, ast.Constant)
            }
            if branches == {"pass", "fail"}:
                hits.append(node.lineno)
    assert hits == []
