"""Single owner for package-level Shared-gate outcome (ADR-001)."""

from __future__ import annotations

from aerobim.application.services.capability_policy import SignOffCapabilityPolicy
from aerobim.domain.models import ReportCapabilities
from aerobim.domain.package_outcome import PackageOutcome


def compute_package_outcome(
    *,
    error_count: int,
    warning_count: int,
    capabilities: ReportCapabilities | None,
    intake_blocked: bool,
    policy: SignOffCapabilityPolicy,
    hitl_requires_review: bool = False,
    hard_clash_count: int = 0,
) -> PackageOutcome:
    """Compute package outcome from deterministic inputs + sign-off policy.

    Precedence (violation > missing data > uncertainty > compliance), matching
    the four-state contract in Mushkani et al., arXiv:2607.29058:

    1. confirmed finding failures / hard clashes the policy counts → FAILED
    2. intake blocked, capability table absent, or a capability not OK → BLOCKED
    3. HITL / missing source / low confidence → REVIEW_REQUIRED
    4. warnings only → PASS_WITH_WARNINGS
    5. else PASS

    REVIEW_REQUIRED never rewrites a violation into a pass. Incomplete evidence
    never becomes PASS. The policy is required: a default profile here was how a
    caller could forget the customer obligations (RTA-08). Whether a hard clash
    fails the package is the policy's ``clash_affects_pass``; the caller only
    reports how many there are.
    """

    capability_blocked = bool(policy.capability_blocks(capabilities))
    clash_fails = policy.clash_affects_pass and hard_clash_count > 0

    if error_count > 0 or clash_fails:
        return PackageOutcome.FAILED
    if intake_blocked or capability_blocked:
        return PackageOutcome.BLOCKED
    if hitl_requires_review:
        return PackageOutcome.REVIEW_REQUIRED
    if warning_count > 0:
        return PackageOutcome.PASS_WITH_WARNINGS
    return PackageOutcome.PASS
