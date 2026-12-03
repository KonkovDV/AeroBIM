"""Package-level Shared-gate outcome (ADR-001 companion to ``summary.passed``)."""

from __future__ import annotations

from enum import StrEnum


class PackageOutcome(StrEnum):
    """Expert-facing package reading derived from deterministic Shared-gate inputs."""

    PASS = "pass"
    PASS_WITH_WARNINGS = "pass_with_warnings"
    REVIEW_REQUIRED = "review_required"
    BLOCKED = "blocked"
    FAILED = "failed"


def summary_passed_from_outcome(outcome: PackageOutcome) -> bool:
    """Derive Shared-gate ``passed`` solely from ``PackageOutcome``."""

    return outcome in {PackageOutcome.PASS, PackageOutcome.PASS_WITH_WARNINGS}


# Most severe first: a violation outranks missing data, missing data outranks
# doubt, doubt outranks a clean reading.
OUTCOME_PRECEDENCE: tuple[PackageOutcome, ...] = (
    PackageOutcome.FAILED,
    PackageOutcome.BLOCKED,
    PackageOutcome.REVIEW_REQUIRED,
    PackageOutcome.PASS_WITH_WARNINGS,
    PackageOutcome.PASS,
)


def strictest_outcome(*outcomes: PackageOutcome | str) -> PackageOutcome:
    """Return the most severe outcome; a re-evaluation can tighten, never relax."""

    if not outcomes:
        raise ValueError("strictest_outcome needs at least one outcome")
    ranked = [
        PackageOutcome(str(getattr(item, "value", item)).strip().lower()) for item in outcomes
    ]
    return min(ranked, key=OUTCOME_PRECEDENCE.index)
