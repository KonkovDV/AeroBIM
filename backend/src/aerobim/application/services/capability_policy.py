"""Canonical sign-off / capability policy (SSOT).

Duplicated require_* flags across Settings, DI, and sign-off helpers historically
allowed profile drift (e.g. MEP NOT_VERIFIED green-pass under pilot wording).
All profile-aware blocking decisions must flow through ``SignOffCapabilityPolicy``.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from aerobim.domain.models import (
    IDS_NOT_REQUESTED_REASON,
    CapabilityState,
    CapabilityStatus,
    ReportCapabilities,
)

SignOffProfileName = Literal[
    "development",
    "fixture",
    "customer_pilot",
    "customer_pilot_demo",
    "moscow_agr_2026",
    "production",
]

CUSTOMER_HARD_PROFILES: frozenset[str] = frozenset({"customer_pilot", "production"})
HONEST_SCOPE_PROFILES: frozenset[str] = frozenset({"customer_pilot_demo", "moscow_agr_2026"})
CLOSED_EGRESS_PROFILES: frozenset[str] = frozenset(
    {"customer_pilot", "customer_pilot_demo", "moscow_agr_2026", "production"}
)
_DEMO_REWRITE_STATES = frozenset(
    {
        CapabilityState.SKIPPED,
        CapabilityState.NOT_VERIFIED,
        CapabilityState.MISSING,
    }
)
_DEMO_CLASH_REASON = (
    "geometric clash is outside the demo-pilot boundary (RT-003 OPEN); not required and not faked"
)
_DEMO_MEP_REASON = (
    "MEP system clash is outside the demo-pilot boundary (RT-003 OPEN); not required and not faked"
)
_AGR_CLASH_REASON = (
    "geometric clash is outside Moscow AGR CIM scope (DGP-R-1/26); "
    "not required and not faked. RT-003 remains OPEN"
)
_AGR_MEP_REASON = (
    "federated MEP system clash is outside Moscow AGR CIM scope "
    "(федеративная проверка инженерных систем вне границы профиля АГР — "
    "не требуется и не подделывается); not required and not faked. "
    "RT-003 remains OPEN"
)

PASS_BLOCKING_FAILED_FIELDS: tuple[str, ...] = (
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
    # LB/P-003: a FAILED extraction-integrity gate (render vs extract mismatch)
    # must never read as a clean pass; default NOT_VERIFIED stays non-blocking.
    "extraction_integrity",
    # WP-03: FAILED qualified_signature (missing required envelope / integrity)
    # blocks pass; default MISSING / NOT_VERIFIED stay non-blocking.
    "qualified_signature",
    # WP-05: FAILED package_completeness (missing mandatory section / pairing)
    # blocks pass; default SKIPPED stays non-blocking (soft opt-in).
    "package_completeness",
)

# Older imports use the private name.
_PASS_BLOCKING_FAILED_FIELDS = PASS_BLOCKING_FAILED_FIELDS

# Required capabilities: only OK is acceptable (Master Prompt §6).
_REQUIRED_NON_OK = frozenset(
    {
        CapabilityState.FAILED,
        CapabilityState.SKIPPED,
        CapabilityState.MISSING,
        CapabilityState.NOT_VERIFIED,
        CapabilityState.NOT_IMPLEMENTED,
    }
)


def _ids_explicitly_satisfied_or_opted_out(ids: CapabilityStatus | None) -> bool:
    if ids is None:
        return False
    if ids.status is CapabilityState.OK:
        return True
    return (
        ids.status is CapabilityState.SKIPPED
        and (ids.reason or "").strip() == IDS_NOT_REQUESTED_REASON
    )


@dataclass(frozen=True)
class SignOffCapabilityPolicy:
    """Immutable policy object for deterministic sign-off gating."""

    profile: SignOffProfileName
    require_clash: bool = False
    clash_affects_pass: bool = False
    require_bsi_schema: bool = False
    require_mep_system_clash: bool = False
    enforce_object_acl: bool = False
    audit_fail_closed: bool = False

    def failed_capabilities_blocking_pass(
        self, capabilities: ReportCapabilities
    ) -> tuple[str, ...]:
        blocked: list[str] = []
        for name in PASS_BLOCKING_FAILED_FIELDS:
            status = getattr(capabilities, name, None)
            if status is not None and status.status is CapabilityState.FAILED:
                blocked.append(name)
        return tuple(blocked)

    def required_capability_blocks_pass(self, capabilities: ReportCapabilities) -> tuple[str, ...]:
        """Profile-required capabilities that are not OK (SKIPPED/NOT_VERIFIED/…)."""

        blocked: list[str] = []
        if self.require_clash:
            clash = capabilities.clash
            if clash is None or clash.status in _REQUIRED_NON_OK:
                blocked.append("clash")
        if self.require_bsi_schema:
            schema = capabilities.ifc_schema
            if schema is None or schema.status in _REQUIRED_NON_OK:
                blocked.append("ifc_schema")
        if self.require_mep_system_clash:
            mep = capabilities.mep_system_clash
            if mep is None or mep.status in _REQUIRED_NON_OK:
                blocked.append("mep_system_clash")
        # RT-POST-06/07: customer contours require a verified unit_scale and do not
        # treat SKIPPED calculation/quantity as an implicit pass. RTA-13: the
        # honest-scope contours (demo, AGR) cut clash/MEP/bSI out of scope, and only
        # those; every other obligation stays the customer-hard one.
        if self.profile in CUSTOMER_HARD_PROFILES or self.profile in HONEST_SCOPE_PROFILES:
            for name in ("unit_scale", "calculation_match", "quantity"):
                status = getattr(capabilities, name, None)
                if status is None or status.status in _REQUIRED_NON_OK:
                    blocked.append(name)
            # RT-C3PO-001: None / NOT_VERIFIED / MISSING is silence, not a pass.
            # RTA-03: only SKIPPED with exactly IDS_NOT_REQUESTED_REASON opts out.
            if not _ids_explicitly_satisfied_or_opted_out(getattr(capabilities, "ids", None)):
                blocked.append("ids")
        return tuple(blocked)

    def capability_blocks(self, capabilities: ReportCapabilities | None) -> tuple[str, ...]:
        """Every capability-side reason that keeps a package from passing.

        ``None`` means the capability table itself is absent. That is missing
        evidence, so it blocks on every profile (RTA-18).
        """

        if capabilities is None:
            return ("capabilities",)
        reasons = [
            *self.failed_capabilities_blocking_pass(capabilities),
            *self.required_capability_blocks_pass(capabilities),
        ]
        for name in ("calculation_match", "quantity"):
            status = getattr(capabilities, name, None)
            if status is not None and status.status is CapabilityState.NOT_VERIFIED:
                reasons.append(name)
        return tuple(dict.fromkeys(reasons))

    def mep_blocks_pass(self, capabilities: ReportCapabilities) -> bool:
        return "mep_system_clash" in self.required_capability_blocks_pass(capabilities)

    def summary_passed(
        self,
        *,
        error_count: int,
        capabilities: ReportCapabilities | None,
    ) -> bool:
        """Capability-side predicate only: no HITL, intake or clash facts.

        It is an input to ``compute_package_outcome``, not a verdict. Writing its
        result as ``summary.passed`` turns REVIEW_REQUIRED into a pass (RTA-14);
        a test keeps it out of every writer.
        """

        return error_count == 0 and not self.capability_blocks(capabilities)


_PROFILE_DEFAULTS: dict[SignOffProfileName, dict[str, bool]] = {
    "development": {
        "require_clash": False,
        "clash_affects_pass": False,
        "require_bsi_schema": False,
        "require_mep_system_clash": False,
        "enforce_object_acl": False,
        "audit_fail_closed": False,
    },
    "fixture": {
        "require_clash": False,
        "clash_affects_pass": False,
        "require_bsi_schema": False,
        "require_mep_system_clash": False,
        "enforce_object_acl": False,
        "audit_fail_closed": False,
    },
    "customer_pilot": {
        "require_clash": True,
        "clash_affects_pass": True,
        "require_bsi_schema": True,
        "require_mep_system_clash": True,
        "enforce_object_acl": True,
        "audit_fail_closed": True,
    },
    "customer_pilot_demo": {
        "require_clash": False,
        "clash_affects_pass": False,
        "require_bsi_schema": False,
        "require_mep_system_clash": False,
        "enforce_object_acl": True,
        "audit_fail_closed": True,
    },
    "moscow_agr_2026": {
        "require_clash": False,
        "clash_affects_pass": False,
        "require_bsi_schema": False,
        "require_mep_system_clash": False,
        "enforce_object_acl": True,
        "audit_fail_closed": True,
    },
    "production": {
        "require_clash": True,
        "clash_affects_pass": True,
        "require_bsi_schema": True,
        "require_mep_system_clash": True,
        "enforce_object_acl": True,
        "audit_fail_closed": True,
    },
}


def normalize_signoff_profile(raw: str | None) -> SignOffProfileName:
    value = (raw or "development").strip().lower()
    if value in {"dev", "development", "test"}:
        return "development"
    if value in {"fixture", "fixtures"}:
        return "fixture"
    if value in {"customer_pilot", "pilot"}:
        return "customer_pilot"
    if value in {"customer_pilot_demo", "pilot_demo"}:
        return "customer_pilot_demo"
    if value in {"moscow_agr_2026", "moscow_agr", "agr_2026"}:
        return "moscow_agr_2026"
    if value in {"production", "prod"}:
        return "production"
    return "development"


def is_customer_hard_profile(name: str) -> bool:
    return name in CUSTOMER_HARD_PROFILES


def is_closed_egress_profile(name: str) -> bool:
    return name in CLOSED_EGRESS_PROFILES


def apply_demo_scope_honesty(
    capabilities: ReportCapabilities,
    *,
    profile: str | None = None,
) -> ReportCapabilities:
    """Stamp clash/MEP as SKIPPED out-of-scope on honest-scope contours.

    Does not rewrite OK/FAILED (a real engine result stays). Does not close RT-003.
    ``moscow_agr_2026`` cites AGR CIM scope, not demo convenience.
    """

    name = normalize_signoff_profile(profile) if profile else "customer_pilot_demo"
    clash_reason = _AGR_CLASH_REASON if name == "moscow_agr_2026" else _DEMO_CLASH_REASON
    mep_reason = _AGR_MEP_REASON if name == "moscow_agr_2026" else _DEMO_MEP_REASON
    clash = capabilities.clash
    mep = capabilities.mep_system_clash
    if clash.status in _DEMO_REWRITE_STATES:
        clash = CapabilityStatus(CapabilityState.SKIPPED, clash_reason)
    if mep.status in _DEMO_REWRITE_STATES:
        mep = CapabilityStatus(CapabilityState.SKIPPED, mep_reason)
    return replace(capabilities, clash=clash, mep_system_clash=mep)


def build_signoff_policy(
    *,
    profile: str | None = None,
    require_clash: bool | None = None,
    clash_affects_pass: bool | None = None,
    require_bsi_schema: bool | None = None,
    require_mep_system_clash: bool | None = None,
    enforce_object_acl: bool | None = None,
    audit_fail_closed: bool | None = None,
) -> SignOffCapabilityPolicy:
    """Merge explicit overrides onto profile defaults.

    Soft profiles (``development`` / ``fixture``) allow explicit overrides.
    Hard customer profiles (``customer_pilot`` / ``production``) always use
    profile defaults — weakening overrides are ignored (RT D03).
    ``customer_pilot_demo`` / ``moscow_agr_2026`` are locked honest-scope
    contours: clash/MEP stay out of scope (not faked); ACL/audit stay on.
    Neither closes RT-003. ``moscow_agr_2026`` is not a customer-hard profile.
    """

    name = normalize_signoff_profile(profile)
    defaults = _PROFILE_DEFAULTS[name]
    hard = name in CUSTOMER_HARD_PROFILES or name in HONEST_SCOPE_PROFILES

    def _pick(key: str, override: bool | None) -> bool:
        if hard or override is None:
            return defaults[key]
        return override

    return SignOffCapabilityPolicy(
        profile=name,
        require_clash=_pick("require_clash", require_clash),
        clash_affects_pass=_pick("clash_affects_pass", clash_affects_pass),
        require_bsi_schema=_pick("require_bsi_schema", require_bsi_schema),
        require_mep_system_clash=_pick("require_mep_system_clash", require_mep_system_clash),
        enforce_object_acl=_pick("enforce_object_acl", enforce_object_acl),
        audit_fail_closed=_pick("audit_fail_closed", audit_fail_closed),
    )
