"""Sign-off helpers kept for older call sites and unit tests.

The policy object lives in ``capability_policy.SignOffCapabilityPolicy`` and the
verdict in ``package_outcome.compute_package_outcome``. These helpers only
forward to them, so there is one list of capability fields and one way to turn
facts into ``passed`` (RTA-08, RTA-14).
"""

from __future__ import annotations

from aerobim.application.services.capability_policy import (
    PASS_BLOCKING_FAILED_FIELDS,
    SignOffCapabilityPolicy,
    build_signoff_policy,
)
from aerobim.application.services.package_outcome import compute_package_outcome
from aerobim.domain.models import ReportCapabilities
from aerobim.domain.package_outcome import summary_passed_from_outcome

# Same tuple object as the policy's list; kept for mutation and honesty tests.
_PASS_BLOCKING_CAPABILITY_FIELDS: tuple[str, ...] = PASS_BLOCKING_FAILED_FIELDS


def failed_capabilities_blocking_pass(capabilities: ReportCapabilities) -> tuple[str, ...]:
    """Return capability names in FAILED state that must force ``summary.passed=false``.

    FAILED blocks on every profile, so the profile chosen here does not matter.
    """

    return build_signoff_policy(profile="development").failed_capabilities_blocking_pass(
        capabilities
    )


def summary_passed_after_capabilities(
    *,
    error_count: int,
    capabilities: ReportCapabilities | None,
    policy: SignOffCapabilityPolicy | None = None,
    require_mep_system_clash: bool = False,
) -> bool:
    """``passed`` for a package with no HITL, intake or clash facts.

    Without a policy this reads the development profile, which is only right in
    unit tests. Every production writer passes its own policy and the full facts
    to ``compute_package_outcome``.
    """

    active = policy or build_signoff_policy(
        profile="development",
        require_mep_system_clash=require_mep_system_clash,
    )
    outcome = compute_package_outcome(
        error_count=error_count,
        warning_count=0,
        capabilities=capabilities,
        intake_blocked=False,
        policy=active,
    )
    return summary_passed_from_outcome(outcome)
