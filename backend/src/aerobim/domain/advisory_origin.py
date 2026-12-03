"""One answer to "is this finding advisory?" for every consumer.

The verdict counts, the reproducibility hash, the IFC acceptance gate, the
finding gate, check coverage, volume classes, the exchange record and the
provenance stamp all ask the same question. They used to answer it four ways:
``origin == "advisory"``, ``origin or "deterministic"``, a substring match, and
markers (``compliance-agent``, ``AGENT-``) that only the hash knew about. A
model finding stored without ``origin`` then counted toward the verdict in one
place and was dropped from the hash in another (RTA-04).

The rule:

1. An explicit origin, ``advisory`` or ``deterministic`` in any case or
   padding, decides.
2. Without one, the legacy markers decide: an advisory source id or an agent
   rule prefix means advisory.
3. Anything else is deterministic. A finding nobody can place is counted in
   the verdict, never dropped from it.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any, Final, Literal

IssueOrigin = Literal["deterministic", "advisory"]

ADVISORY_ORIGIN: Final = "advisory"
DETERMINISTIC_ORIGIN: Final = "deterministic"
COMPLIANCE_AGENT_SOURCE_ID: Final = "compliance-agent"
AI_ADVISORY_SOURCE_ID: Final = "ai-advisory"
ADVISORY_SOURCE_IDS: Final = frozenset({COMPLIANCE_AGENT_SOURCE_ID, AI_ADVISORY_SOURCE_ID})
AGENT_RULE_PREFIXES: Final = ("AGENT-", "AEROBIM-AGENT-")


def _raw(issue: Any, name: str) -> Any:
    if isinstance(issue, Mapping):
        return issue.get(name)
    return getattr(issue, name, None)


def _as_text(raw: Any) -> str:
    if raw is None:
        return ""
    if hasattr(raw, "value"):
        return str(raw.value)
    return str(raw)


def resolve_issue_origin(issue: Any) -> IssueOrigin:
    """Contour of a finding (object or stored mapping) under the rule above."""

    origin = _as_text(_raw(issue, "origin")).strip().lower()
    if origin == ADVISORY_ORIGIN:
        return "advisory"
    if origin == DETERMINISTIC_ORIGIN:
        return "deterministic"
    source_id = _as_text(_raw(issue, "source_id")).strip().lower()
    if source_id in ADVISORY_SOURCE_IDS:
        return "advisory"
    rule_id = _as_text(_raw(issue, "rule_id")).strip().upper()
    if rule_id.startswith(AGENT_RULE_PREFIXES):
        return "advisory"
    return "deterministic"


def is_advisory_issue(issue: Any) -> bool:
    """True when the finding must not reach the verdict counts or the engine hash."""

    return resolve_issue_origin(issue) == "advisory"


def deterministic_severity_counts(issues: Iterable[Any]) -> Counter[Any]:
    """Severity histogram of the deterministic findings only (ADR-001: OFF == ON)."""

    return Counter(_raw(issue, "severity") for issue in issues if not is_advisory_issue(issue))


__all__ = [
    "ADVISORY_ORIGIN",
    "ADVISORY_SOURCE_IDS",
    "AGENT_RULE_PREFIXES",
    "AI_ADVISORY_SOURCE_ID",
    "COMPLIANCE_AGENT_SOURCE_ID",
    "DETERMINISTIC_ORIGIN",
    "IssueOrigin",
    "deterministic_severity_counts",
    "is_advisory_issue",
    "resolve_issue_origin",
]
