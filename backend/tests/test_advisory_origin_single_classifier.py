"""RTA-04 and S5: one answer to "is this finding advisory?", and the model cannot move the outcome.

The rule is written out again here, apart from advisory_origin.py, and every
consumer is checked against it on the full product of origins, source ids and
rule ids. A second spelling of the rule anywhere in ``src`` fails the scan at
the bottom.
"""

from __future__ import annotations

import ast
import itertools
from pathlib import Path
from types import SimpleNamespace

import pytest

from aerobim.application.services.capability_policy import build_signoff_policy
from aerobim.application.services.determinism_gate import DeterminismGate
from aerobim.application.services.evidence_provenance_enricher import _extraction_method
from aerobim.application.services.package_outcome import compute_package_outcome
from aerobim.domain.advisory_origin import (
    deterministic_severity_counts,
    is_advisory_issue,
    resolve_issue_origin,
)
from aerobim.domain.evidence_provenance import ExtractionMethod
from aerobim.domain.exchange_contract import finding_exchange
from aerobim.domain.finding_gate import classify_finding_gate
from aerobim.domain.finding_provenance import ensure_finding_provenance
from aerobim.domain.finding_volume import classify_volume_record
from aerobim.domain.models import (
    CapabilityState,
    CapabilityStatus,
    FindingCategory,
    ReportCapabilities,
    Severity,
    ValidationIssue,
)
from aerobim.domain.package_outcome import PackageOutcome
from aerobim.domain.run_manifest import engine_signature

ORIGINS = (None, "", "advisory", " Advisory ", "deterministic", "DETERMINISTIC", "llm", "engine-v2")
SOURCE_IDS = (None, "ifc-engine", "compliance-agent", " Compliance-Agent ", "ai-advisory")
RULE_IDS = ("IDS-WALL-001", "AGENT-7", "aerobim-agent-2", "AGENTLESS-1")


def _spec(origin: str | None, source_id: str | None, rule_id: str) -> str:
    declared = (origin or "").strip().lower()
    if declared in {"advisory", "deterministic"}:
        return declared
    if (source_id or "").strip().lower() in {"compliance-agent", "ai-advisory"}:
        return "advisory"
    if rule_id.upper().startswith(("AGENT-", "AEROBIM-AGENT-")):
        return "advisory"
    return "deterministic"


def _cases() -> list[tuple[str | None, str | None, str]]:
    return list(itertools.product(ORIGINS, SOURCE_IDS, RULE_IDS))


def _issue(origin: str | None, source_id: str | None, rule_id: str) -> ValidationIssue:
    # Unknown origins only arrive from stored JSON; the dataclass does not check them.
    return ValidationIssue(
        rule_id=rule_id,
        severity=Severity.ERROR,
        message="probe",
        category=FindingCategory.IFC_VALIDATION,
        source_id=source_id,
        finding_id=f"f-{rule_id}",
        evidence_refs=("probe#1",),
        origin=origin,  # type: ignore[arg-type]
    )


def test_classifier_matches_the_written_rule_on_every_case() -> None:
    wrong = [
        (case, _spec(*case))
        for case in _cases()
        if resolve_issue_origin(_issue(*case)) != _spec(*case)
        or resolve_issue_origin({"origin": case[0], "source_id": case[1], "rule_id": case[2]})
        != _spec(*case)
    ]
    assert not wrong, wrong[:10]


@pytest.mark.parametrize(("origin", "source_id", "rule_id"), _cases())
def test_every_consumer_gives_the_same_answer(
    origin: str | None, source_id: str | None, rule_id: str
) -> None:
    issue = _issue(origin, source_id, rule_id)
    advisory = _spec(origin, source_id, rule_id) == "advisory"

    _gate, nature = classify_finding_gate(issue)
    assert (nature == "probabilistic") is advisory
    assert (_extraction_method(issue) is ExtractionMethod.AI_ADVISORY) is advisory
    assert ensure_finding_provenance(issue).origin == _spec(origin, source_id, rule_id)
    record = {"rule_id": f"PROBE-{rule_id}", "origin": origin, "source_id": source_id}
    if rule_id.upper().startswith(("AGENT-", "AEROBIM-AGENT-")):
        record["rule_id"] = rule_id
    assert (classify_volume_record(record) == "advisory_unsigned") is advisory
    hashed = engine_signature(SimpleNamespace(issues=(issue,)))
    assert (hashed == ()) is advisory
    assert deterministic_severity_counts([issue])[Severity.ERROR] == (0 if advisory else 1)


@pytest.mark.parametrize(("origin", "source_id", "rule_id"), _cases())
def test_exchange_uses_the_rule_and_refuses_unknown_origins(
    origin: str | None, source_id: str | None, rule_id: str
) -> None:
    issue = _issue(origin, source_id, rule_id)
    if (origin or "").strip().lower() not in {"", "advisory", "deterministic"}:
        with pytest.raises(ValueError, match="exchange origin"):
            finding_exchange(issue)
        return
    assert finding_exchange(issue)["origin"] == _spec(origin, source_id, rule_id)


def test_agent_finding_without_origin_is_not_stamped_as_engine() -> None:
    agent = _issue(None, "compliance-agent", "HINT-1")
    stamped = ensure_finding_provenance(agent)
    assert stamped.origin == "advisory"
    assert is_advisory_issue(stamped)


def _outcome(issues: tuple[ValidationIssue, ...]) -> PackageOutcome:
    counts = deterministic_severity_counts(issues)
    ok = CapabilityStatus(CapabilityState.OK)
    return compute_package_outcome(
        error_count=counts[Severity.ERROR],
        warning_count=counts[Severity.WARNING],
        capabilities=ReportCapabilities(
            **{name: ok for name in ReportCapabilities.__dataclass_fields__}
        ),
        intake_blocked=False,
        policy=build_signoff_policy(profile="production"),
    )


def test_a_model_that_disagrees_cannot_move_the_outcome_or_the_engine_hash() -> None:
    engine = (
        ValidationIssue(
            rule_id="ENG-INFO",
            severity=Severity.INFO,
            message="wall fire rating present",
            finding_id="same",
            source_id="ifc-engine",
            evidence_refs=("ifc#1",),
            origin="deterministic",
        ),
    )
    disagreeing = (
        ValidationIssue(
            rule_id="ENG-INFO",
            severity=Severity.ERROR,
            message="wall fire rating missing",
            finding_id="same",
            source_id="ai-advisory",
        ),
    )
    gate = DeterminismGate()
    off, _ = gate.reconcile(engine_issues=engine, advisory_issues=())
    on, divergences = gate.reconcile(engine_issues=engine, advisory_issues=disagreeing)

    assert divergences
    markers = [i for i in on if i.rule_id == "AEROBIM-DETERMINISM-DIVERGENCE"]
    assert len(markers) == 1
    assert markers[0].origin == "advisory"
    assert markers[0].severity is Severity.INFO
    assert _outcome(off) is _outcome(on) is PackageOutcome.PASS
    assert engine_signature(SimpleNamespace(issues=off)) == engine_signature(
        SimpleNamespace(issues=on)
    )


def test_an_advisory_error_that_skipped_the_gate_still_does_not_count() -> None:
    leaked = _issue(None, "compliance-agent", "HINT-2")
    unknown = _issue("engine-v2", "ifc-engine", "IDS-1")
    counts = deterministic_severity_counts([leaked, unknown])
    assert counts[Severity.ERROR] == 1


_SRC = Path(__file__).resolve().parents[1] / "src" / "aerobim"
_HOME = _SRC / "domain" / "advisory_origin.py"
_VOCAB = {"advisory", "deterministic"}
_MARKERS = {"compliance-agent", "ai-advisory"}


def _names(node: ast.AST, field: str) -> bool:
    if isinstance(node, ast.Attribute):
        return node.attr == field or (
            node.attr in {"strip", "lower", "casefold"} and _names(node.value, field)
        )
    if isinstance(node, ast.Name):
        return node.id == field
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == "get" and node.args:
            first = node.args[0]
            return isinstance(first, ast.Constant) and first.value == field
        if isinstance(func, ast.Attribute):
            return _names(func, field)
        if isinstance(func, ast.Name) and func.id in {"str", "getattr"}:
            return any(_names(arg, field) for arg in node.args) or any(
                isinstance(arg, ast.Constant) and arg.value == field for arg in node.args
            )
    if isinstance(node, ast.BoolOp):
        return any(_names(value, field) for value in node.values)
    return False


def _strings(node: ast.AST) -> set[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, ast.Set | ast.Tuple | ast.List):
        return {
            e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)
        }
    return set()


def test_the_rule_is_spelled_once() -> None:
    offenders: list[str] = []
    for path in sorted(_SRC.rglob("*.py")):
        if path == _HOME:
            continue
        rel = path.relative_to(_SRC).as_posix()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Compare):
                operands = [node.left, *node.comparators]
                for field, vocab in (("origin", _VOCAB), ("source_id", _MARKERS)):
                    if any(_names(o, field) for o in operands) and any(
                        _strings(o) & vocab for o in operands
                    ):
                        offenders.append(f"{rel}:{node.lineno} compares {field}")
            if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
                if any(_names(v, "origin") for v in node.values) and any(
                    _strings(v) & _VOCAB for v in node.values
                ):
                    offenders.append(f"{rel}:{node.lineno} defaults origin")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr == "startswith" and any(
                    any(s.upper().startswith(("AGENT-", "AEROBIM-AGENT-")) for s in _strings(a))
                    for a in node.args
                ):
                    offenders.append(f"{rel}:{node.lineno} matches agent prefixes")
    assert not offenders, offenders
