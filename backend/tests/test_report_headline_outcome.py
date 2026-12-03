"""Audit 1.2: the HTML and PDF headline is the package outcome.

Built from ``passed`` alone, the headline said FAILED for a package that only
needs a person. The expected headline is written out here, apart from the code.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
from test_report_pdf_coverage import extract_pdf_text

from aerobim.domain.package_outcome import PackageOutcome, summary_passed_from_outcome
from aerobim.presentation.http.report_html import render_report_html
from aerobim.presentation.http.report_pdf import render_report_pdf_bytes

_HTTP = Path(__file__).resolve().parents[1] / "src" / "aerobim" / "presentation" / "http"

# (outcome, passed) -> (headline, HTML class). A report stored before the
# outcome existed keeps the PASSED / FAILED headline.
EXPECTED: dict[tuple[PackageOutcome | None, bool], tuple[str, str]] = {
    (PackageOutcome.PASS, True): ("PASS", "pass"),
    (PackageOutcome.PASS_WITH_WARNINGS, True): ("PASS_WITH_WARNINGS", "pass"),
    (PackageOutcome.REVIEW_REQUIRED, False): ("REVIEW_REQUIRED", "review-required"),
    (PackageOutcome.BLOCKED, False): ("BLOCKED", "fail"),
    (PackageOutcome.FAILED, False): ("FAILED", "fail"),
    (None, True): ("PASSED", "pass"),
    (None, False): ("FAILED", "fail"),
}
CASES = [(outcome, passed, *headline) for (outcome, passed), headline in EXPECTED.items()]


def _payload(outcome: PackageOutcome | None, passed: bool) -> dict[str, object]:
    summary: dict[str, object] = {
        "passed": passed,
        "requirement_count": 0,
        "issue_count": 0,
        "error_count": 0,
        "warning_count": 0,
    }
    if outcome is not None:
        summary["outcome"] = outcome.value
    return {"summary": summary, "issues": [], "coverage": {}}


def test_the_cases_cover_every_outcome_with_its_passed_value() -> None:
    stated = {outcome for outcome, _passed in EXPECTED if outcome is not None}
    assert stated == set(PackageOutcome)
    for outcome, passed in EXPECTED:
        if outcome is not None:
            assert summary_passed_from_outcome(outcome) is passed


@pytest.mark.parametrize(("outcome", "passed", "label", "css_class"), CASES)
def test_html_headline(
    outcome: PackageOutcome | None, passed: bool, label: str, css_class: str
) -> None:
    html = render_report_html("r" * 32, _payload(outcome, passed))
    match = re.search(r"<div class=\"summary ([\w-]+)\">\s*<strong>(\w+)</strong>", html)
    assert match is not None
    assert (match.group(2), match.group(1)) == (label, css_class)
    assert f".{css_class}{{" in html


@pytest.mark.parametrize(("outcome", "passed", "label", "css_class"), CASES)
def test_pdf_headline(
    outcome: PackageOutcome | None, passed: bool, label: str, css_class: str
) -> None:
    text = extract_pdf_text(render_report_pdf_bytes("r" * 32, _payload(outcome, passed)))
    assert re.findall(r"Outcome: (\w+)", text) == [label]


def test_no_headline_in_http_is_built_from_passed_alone() -> None:
    hits = []
    for path in sorted(_HTTP.rglob("*.py")):
        if path.name == "verdict_headline.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.IfExp):
                branches = {
                    branch.value
                    for branch in (node.body, node.orelse)
                    if isinstance(branch, ast.Constant)
                }
                if branches == {"PASSED", "FAILED"}:
                    hits.append(f"{path.relative_to(_HTTP).as_posix()}:{node.lineno}")
    assert hits == []
