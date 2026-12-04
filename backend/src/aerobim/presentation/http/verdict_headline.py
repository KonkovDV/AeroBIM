"""Headline of an exported report: the package outcome, not only ``passed``.

``passed`` is false for REVIEW_REQUIRED, BLOCKED and FAILED alike, so a
headline built from it alone printed FAILED for a package that only needs a
person (audit 1.2). A report stored before the outcome existed keeps the
PASSED / FAILED headline.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from aerobim.domain.package_outcome import PackageOutcome

_HEADLINES: dict[PackageOutcome, tuple[str, str]] = {
    PackageOutcome.PASS: ("PASS", "pass"),
    PackageOutcome.PASS_WITH_WARNINGS: ("PASS_WITH_WARNINGS", "pass"),
    PackageOutcome.REVIEW_REQUIRED: ("REVIEW_REQUIRED", "review-required"),
    PackageOutcome.BLOCKED: ("BLOCKED", "fail"),
    PackageOutcome.FAILED: ("FAILED", "fail"),
}


def summary_headline(summary: Mapping[str, Any]) -> tuple[str, str]:
    """Return the headline label and its CSS class for a serialized summary."""

    raw = summary.get("outcome")
    # Case-blind: the evidence-bundle tool writes the outcome in upper case.
    try:
        outcome = PackageOutcome(str(getattr(raw, "value", raw)).strip().lower())
    except ValueError:
        return ("PASSED", "pass") if summary.get("passed") else ("FAILED", "fail")
    return _HEADLINES[outcome]


__all__ = ["summary_headline"]
