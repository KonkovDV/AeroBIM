"""Differential check of the sign-off policy on its whole input space.

The expected outcome comes from a closed formula written here, apart from the
implementation, in the words of the claim boundary. Both are run on every
profile x capability field x capability state; any disagreement names the
cell. The same idea checks the policy twice: once as code, once as a table a
reviewer can read (RTA-13, RTA-18, RTA-03).

Absence is never a pass: a missing capability table, an unread status, or IDS
that nobody evaluated must never come out as PASS on a customer contour.
"""

from __future__ import annotations

import ast
from dataclasses import fields, replace
from pathlib import Path

import pytest

from aerobim.application.services.capability_policy import build_signoff_policy
from aerobim.application.services.package_outcome import compute_package_outcome
from aerobim.domain.models import (
    IDS_NOT_REQUESTED_REASON,
    CapabilityState,
    CapabilityStatus,
    ReportCapabilities,
)
from aerobim.domain.package_outcome import (
    PackageOutcome,
    strictest_outcome,
    summary_passed_from_outcome,
)

PROFILES = (
    "development",
    "fixture",
    "customer_pilot",
    "production",
    "customer_pilot_demo",
    "moscow_agr_2026",
)
HARD = frozenset({"customer_pilot", "production"})
FACING = HARD | {"customer_pilot_demo", "moscow_agr_2026"}

# The claim boundary, spelled out independently of capability_policy.py.
FAILED_BLOCKS_EVERYWHERE = frozenset(
    {
        "clash",
        "ids",
        "ifc_validation",
        "unit_scale",
        "raster",
        "ifc_schema",
        "norm_rule_packs",
        "section_pairing",
        "calculation_match",
        "dwg_dxf",
        "mep_system_clash",
        "quantity",
        "extraction_integrity",
        "qualified_signature",
        "package_completeness",
        "office_ingest",
    }
)
NOT_VERIFIED_BLOCKS_EVERYWHERE = frozenset({"calculation_match", "quantity"})
OK_REQUIRED_ON_HARD = frozenset({"clash", "ifc_schema", "mep_system_clash"})
OK_REQUIRED_ON_FACING = frozenset({"unit_scale", "calculation_match", "quantity"})
FIELDS = tuple(f.name for f in fields(ReportCapabilities))
STATES = tuple(CapabilityState)
OK = CapabilityStatus(CapabilityState.OK)


def _spec_blocks(profile: str, field: str, status: CapabilityStatus) -> bool:
    state = status.status
    if state is CapabilityState.FAILED and field in FAILED_BLOCKS_EVERYWHERE:
        return True
    if state is CapabilityState.NOT_VERIFIED and field in NOT_VERIFIED_BLOCKS_EVERYWHERE:
        return True
    if state is CapabilityState.OK:
        return False
    if profile in HARD and field in OK_REQUIRED_ON_HARD:
        return True
    if profile in FACING and field in OK_REQUIRED_ON_FACING:
        return True
    if profile in FACING and field == "ids":
        opted_out = (
            state is CapabilityState.SKIPPED
            and (status.reason or "").strip() == IDS_NOT_REQUESTED_REASON
        )
        return not opted_out
    return False


def _all_ok() -> ReportCapabilities:
    return ReportCapabilities(**{name: OK for name in FIELDS})


def _outcome(
    profile: str, capabilities: ReportCapabilities | None, **facts: object
) -> PackageOutcome:
    base: dict[str, object] = {
        "error_count": 0,
        "warning_count": 0,
        "intake_blocked": False,
    }
    base.update(facts)
    return compute_package_outcome(
        capabilities=capabilities,
        policy=build_signoff_policy(profile=profile),
        **base,  # type: ignore[arg-type]
    )


@pytest.mark.parametrize("profile", PROFILES)
def test_engine_and_claim_boundary_agree_on_every_cell(profile: str) -> None:
    disagreements: list[tuple[str, str, str, str]] = []
    for field in FIELDS:
        for state in STATES:
            status = CapabilityStatus(state, "probe")
            caps = replace(_all_ok(), **{field: status})
            expected = (
                PackageOutcome.BLOCKED
                if _spec_blocks(profile, field, status)
                else PackageOutcome.PASS
            )
            actual = _outcome(profile, caps)
            if actual is not expected:
                disagreements.append((field, state.value, expected.value, actual.value))
    assert not disagreements, disagreements


@pytest.mark.parametrize("profile", PROFILES)
def test_absent_capability_table_blocks_every_profile(profile: str) -> None:
    outcome = _outcome(profile, None)
    assert outcome is PackageOutcome.BLOCKED
    assert summary_passed_from_outcome(outcome) is False


@pytest.mark.parametrize("profile", sorted(FACING))
def test_nothing_evaluated_never_passes_a_customer_contour(profile: str) -> None:
    assert _outcome(profile, ReportCapabilities()) is PackageOutcome.BLOCKED


@pytest.mark.parametrize("profile", sorted(FACING))
@pytest.mark.parametrize(
    "reason",
    [
        IDS_NOT_REQUESTED_REASON.upper(),
        "schema fetch failed; engine not requested",
        "проверка не запрашивалась: not requested",
        "IDS validation not evaluated",
        None,
    ],
)
def test_ids_opt_out_is_one_exact_reason(profile: str, reason: str | None) -> None:
    caps = replace(_all_ok(), ids=CapabilityStatus(CapabilityState.SKIPPED, reason))
    assert _outcome(profile, caps) is PackageOutcome.BLOCKED


@pytest.mark.parametrize("profile", PROFILES)
def test_declared_ids_opt_out_still_passes(profile: str) -> None:
    caps = replace(
        _all_ok(), ids=CapabilityStatus(CapabilityState.SKIPPED, IDS_NOT_REQUESTED_REASON)
    )
    assert _outcome(profile, caps) is PackageOutcome.PASS


def test_default_ids_capability_is_not_the_opt_out() -> None:
    assert ReportCapabilities().ids.reason != IDS_NOT_REQUESTED_REASON


@pytest.mark.parametrize("profile", PROFILES)
def test_hard_clash_fails_only_where_the_policy_counts_clashes(profile: str) -> None:
    outcome = _outcome(profile, _all_ok(), hard_clash_count=2)
    expected = PackageOutcome.FAILED if profile in HARD else PackageOutcome.PASS
    assert outcome is expected


@pytest.mark.parametrize("profile", PROFILES)
def test_precedence_violation_then_missing_then_doubt(profile: str) -> None:
    assert _outcome(profile, None, error_count=1) is PackageOutcome.FAILED
    assert _outcome(profile, None, hitl_requires_review=True) is PackageOutcome.BLOCKED
    assert (
        _outcome(profile, _all_ok(), hitl_requires_review=True, warning_count=3)
        is PackageOutcome.REVIEW_REQUIRED
    )
    assert _outcome(profile, _all_ok(), warning_count=1) is PackageOutcome.PASS_WITH_WARNINGS


def test_capability_predicate_cannot_pass_a_package_under_review() -> None:
    policy = build_signoff_policy(profile="production")
    outcome = compute_package_outcome(
        error_count=0,
        warning_count=0,
        capabilities=_all_ok(),
        intake_blocked=False,
        hitl_requires_review=True,
        policy=policy,
    )
    assert summary_passed_from_outcome(outcome) is False
    assert policy.summary_passed(error_count=0, capabilities=None) is False


def test_strictest_outcome_only_tightens() -> None:
    order = list(PackageOutcome)
    for left in order:
        for right in order:
            merged = strictest_outcome(left, right)
            assert merged in {left, right}
            assert strictest_outcome(merged, left) is merged
    assert (
        strictest_outcome("pass", PackageOutcome.REVIEW_REQUIRED) is PackageOutcome.REVIEW_REQUIRED
    )


_SRC = Path(__file__).resolve().parents[1] / "src" / "aerobim"


def test_no_writer_turns_the_capability_predicate_into_a_verdict() -> None:
    """``summary.passed`` has one source: ``summary_passed_from_outcome`` (RTA-14)."""

    offenders: list[str] = []
    for path in sorted(_SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        rel = path.relative_to(_SRC).as_posix()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr == "summary_passed":
                offenders.append(f"{rel}:{node.lineno} calls .summary_passed()")
            if isinstance(func, ast.Name) and func.id == "ValidationSummary":
                for keyword in node.keywords:
                    value = keyword.value
                    if (
                        keyword.arg == "passed"
                        and isinstance(value, ast.Constant)
                        and value.value is True
                    ):
                        offenders.append(f"{rel}:{node.lineno} writes passed=True")
    assert not offenders, offenders
