"""Sign-off profile vocabulary, families and the single resolver (SSOT).

The module lives in ``core`` so that ``Settings`` (core), the capability policy
(application) and the CLI tools read one vocabulary. Before this module the
same alias map existed in four places, and each degraded an unknown spelling to
the soft ``development`` profile: ``customer-pilot`` silently switched off the
ACL, the required capabilities and the closed egress (RTA-01). An unknown
spelling now raises; a typo stops the process instead of opening the contour.
"""

from __future__ import annotations

from typing import Final, Literal, get_args

SignOffProfileName = Literal[
    "development",
    "fixture",
    "customer_pilot",
    "customer_pilot_demo",
    "moscow_agr_2026",
    "production",
]

SIGNOFF_PROFILE_NAMES: Final[tuple[SignOffProfileName, ...]] = get_args(SignOffProfileName)

# Soft profiles accept explicit overrides and never face a customer.
SOFT_PROFILES: Final[frozenset[str]] = frozenset({"development", "fixture"})
# Full customer contour: every gate on, overrides ignored.
CUSTOMER_HARD_PROFILES: Final[frozenset[str]] = frozenset({"customer_pilot", "production"})
# Customer-facing contours with a declared scope cut (clash / MEP / bSI submit).
# Everything outside the declared cut keeps the customer-hard obligation.
HONEST_SCOPE_PROFILES: Final[frozenset[str]] = frozenset({"customer_pilot_demo", "moscow_agr_2026"})
CUSTOMER_FACING_PROFILES: Final[frozenset[str]] = CUSTOMER_HARD_PROFILES | HONEST_SCOPE_PROFILES
# Customer documents never leave the contour on these profiles.
CLOSED_EGRESS_PROFILES: Final[frozenset[str]] = CUSTOMER_FACING_PROFILES

_ALIASES: Final[dict[str, SignOffProfileName]] = {
    "dev": "development",
    "test": "development",
    "fixtures": "fixture",
    "pilot": "customer_pilot",
    "pilot_demo": "customer_pilot_demo",
    "moscow_agr": "moscow_agr_2026",
    "agr_2026": "moscow_agr_2026",
    "prod": "production",
}


class UnknownSignOffProfileError(ValueError):
    """A profile spelling outside the vocabulary; never mapped to a default."""


def resolve_signoff_profile(
    raw: str | None,
    *,
    default: SignOffProfileName = "development",
) -> SignOffProfileName:
    """Return the canonical profile name or raise for an unknown spelling.

    ``None`` and a blank string mean "not set" and return ``default``. Case,
    surrounding whitespace and ``-`` / space versus ``_`` are not significant.
    Every other spelling must be a profile name or a listed alias.
    """

    if raw is None:
        return default
    key = raw.strip().lower().replace("-", "_").replace(" ", "_")
    if not key:
        return default
    if key in SIGNOFF_PROFILE_NAMES:
        return key
    alias = _ALIASES.get(key)
    if alias is not None:
        return alias
    raise UnknownSignOffProfileError(
        f"unknown sign-off profile {raw!r}; expected one of: {', '.join(SIGNOFF_PROFILE_NAMES)}"
    )


def is_customer_hard_profile(name: str) -> bool:
    return name in CUSTOMER_HARD_PROFILES


def is_customer_facing_profile(name: str) -> bool:
    return name in CUSTOMER_FACING_PROFILES


def is_closed_egress_profile(name: str) -> bool:
    return name in CLOSED_EGRESS_PROFILES


__all__ = [
    "CLOSED_EGRESS_PROFILES",
    "CUSTOMER_FACING_PROFILES",
    "CUSTOMER_HARD_PROFILES",
    "HONEST_SCOPE_PROFILES",
    "SIGNOFF_PROFILE_NAMES",
    "SOFT_PROFILES",
    "SignOffProfileName",
    "UnknownSignOffProfileError",
    "is_closed_egress_profile",
    "is_customer_facing_profile",
    "is_customer_hard_profile",
    "resolve_signoff_profile",
]
