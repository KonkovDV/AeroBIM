"""Object-level ACL helpers for report artifacts and async jobs (RT-005 / Phase 8)."""

from __future__ import annotations

from dataclasses import dataclass, field

from aerobim.core.security.tenant_id import normalize_tenant_id, same_tenant
from aerobim.domain.auth_roles import (
    HITL_REVIEWER_ROLES,
    NORM_PACK_EDITOR_ROLES,
    PLATFORM_ADMIN_ROLES,
    principal_has_any_role,
)
from aerobim.domain.models import AnalyzeProjectPackageJob, ValidationReport

LAB_ANONYMOUS_TENANT_ID = "lab-anonymous"
LAB_ANONYMOUS_ACTOR = "lab:anonymous"
LAB_REVIEWER_SUBJECT = "lab-reviewer-dev"
LAB_REVIEWER_AUTH_SCHEME = "lab-reviewer"


@dataclass(frozen=True)
class AuthPrincipal:
    """Authenticated caller identity for object ACL checks."""

    tenant_id: str | None = None
    """Bound tenant; None means unrestricted (dev / ACL off)."""
    subject: str | None = None
    is_service_token: bool = False
    """True for static shared bearer — may be blocked from expert HITL writes."""
    roles: frozenset[str] = field(default_factory=frozenset)
    """Normalized role names from OIDC claims (casefold)."""
    auth_scheme: str = "anonymous"
    """How the principal was bound: ``anonymous`` | ``bearer`` | ``oidc``.

    Distinct from ``is_service_token``: static bearer is never an OIDC user,
    and OIDC is never the shared API token even when both are configured.
    """

    def __post_init__(self) -> None:
        # Every way into the API builds a principal, so the tenant is put in
        # its one spelling here, before any route, ACL check or store sees it
        # (RTA-10). A blank tenant is no tenant.
        object.__setattr__(self, "tenant_id", normalize_tenant_id(self.tenant_id))


# RTA-02: the gate is an allowlist. A shared service token (static bearer,
# automation) may only triage; every other event type is an expert act, and a
# type in neither list is refused for everyone until someone classifies it.
HITL_SERVICE_EVENT_TYPES = frozenset({"opened", "triaged", "escalated", "drawing_region_escalated"})
HITL_EXPERT_EVENT_TYPES = frozenset(
    {
        "accepted",
        "rejected",
        "edited",
        "edited_remark",
        "waived",
        # Superseding closes the finding for good and overrides an expert decision.
        "superseded",
        # Norm-pack events on the report journal skip the norm-pack route's RBAC.
        "norm_rule_proposed",
        "norm_rule_edited",
    }
)
# Leaving a state an expert set (for example reopening a rejected finding) is
# itself an expert act, whatever the event type is called.
HITL_EXPERT_DECIDED_STATES = frozenset({"accepted", "rejected", "edited", "waived", "superseded"})


def hitl_event_requires_expert(event_type: str, *, current_state: str | None = None) -> bool:
    """True when only an expert principal may append this event in this state."""

    if event_type in HITL_EXPERT_EVENT_TYPES:
        return True
    return (current_state or "").strip() in HITL_EXPERT_DECIDED_STATES


def principal_may_append_hitl_event(
    *,
    enforce_hitl_reviewer_auth: bool,
    require_hitl_reviewer_roles: bool,
    principal: AuthPrincipal,
    event_type: str,
    current_state: str | None = None,
) -> bool:
    """Gate HITL writes: the shared static bearer only triages, never decides.

    ``current_state`` is the server-side state of the finding before this event.
    Expert events, and any event that leaves an expert-decided state, require a
    non-service principal; under customer profiles also a reviewer/admin role.
    An event type outside both lists is refused.
    """

    if event_type not in HITL_SERVICE_EVENT_TYPES and event_type not in HITL_EXPERT_EVENT_TYPES:
        return False
    if not hitl_event_requires_expert(event_type, current_state=current_state):
        return True
    # Shared API bearer / anonymous-dev never sign an expert verdict.
    if principal.is_service_token:
        return False
    subject = (principal.subject or "").strip().casefold()
    if not subject or subject in {"anonymous-dev", LAB_ANONYMOUS_ACTOR.casefold()}:
        return False
    if not enforce_hitl_reviewer_auth:
        return True
    if require_hitl_reviewer_roles:
        return principal_has_any_role(
            principal_roles=principal.roles,
            required=HITL_REVIEWER_ROLES,
        )
    return True


def principal_may_edit_norm_pack(
    *,
    enforce_rbac: bool,
    principal: AuthPrincipal,
) -> bool:
    """Gate norm-pack mutations on editor/reviewer/admin roles."""

    if not enforce_rbac:
        return True
    if principal.is_service_token:
        return False
    return principal_has_any_role(
        principal_roles=principal.roles,
        required=NORM_PACK_EDITOR_ROLES,
    )


def principal_may_access_tenant_id(
    *,
    enforce_object_acl: bool,
    principal: AuthPrincipal,
    tenant_id: str | None,
) -> bool:
    """ACL check against a tenant id without loading the report payload.

    Tenants match by the one rule in ``core.security.tenant_id``: NFC and trimmed,
    case kept. A case-folded match let ``Acme`` read the reports of ``acme``
    (RTA-10).
    """

    if not enforce_object_acl:
        return True
    return same_tenant(principal.tenant_id, tenant_id)


def principal_may_access_report(
    *,
    enforce_object_acl: bool,
    principal: AuthPrincipal,
    report: ValidationReport,
) -> bool:
    """Return False when enforced ACL denies cross-tenant artifact access."""

    return principal_may_access_tenant_id(
        enforce_object_acl=enforce_object_acl,
        principal=principal,
        tenant_id=getattr(report, "tenant_id", None),
    )


def principal_may_access_job(
    *,
    enforce_object_acl: bool,
    principal: AuthPrincipal,
    job: AnalyzeProjectPackageJob,
) -> bool:
    """Return False when enforced ACL denies cross-tenant job access/cancel."""

    if not enforce_object_acl:
        return True
    return same_tenant(principal.tenant_id, job.tenant_id)


def principal_may_access_norm_pack(
    *,
    enforce_object_acl: bool,
    principal: AuthPrincipal,
    tenant_id: str | None,
) -> bool:
    """Return False when enforced ACL denies cross-tenant norm-pack access."""

    if not enforce_object_acl:
        return True
    return same_tenant(principal.tenant_id, tenant_id)


def principal_may_list_unscoped_reports(principal: AuthPrincipal) -> bool:
    """True only for an explicit platform-admin role — never for empty tenant."""

    if principal.is_service_token:
        return False
    return principal_has_any_role(
        principal_roles=principal.roles,
        required=PLATFORM_ADMIN_ROLES,
    )


def review_actor_from_principal(principal: AuthPrincipal) -> str:
    """HITL journal actor: bound subject, never a client-supplied body field (F-04)."""

    subject = (principal.subject or "").strip()
    if subject:
        return subject
    return LAB_ANONYMOUS_ACTOR


__all__ = [
    "AuthPrincipal",
    "HITL_EXPERT_EVENT_TYPES",
    "LAB_ANONYMOUS_ACTOR",
    "LAB_ANONYMOUS_TENANT_ID",
    "LAB_REVIEWER_AUTH_SCHEME",
    "LAB_REVIEWER_SUBJECT",
    "principal_may_access_job",
    "principal_may_access_norm_pack",
    "principal_may_access_report",
    "principal_may_access_tenant_id",
    "principal_may_append_hitl_event",
    "principal_may_edit_norm_pack",
    "principal_may_list_unscoped_reports",
    "review_actor_from_principal",
]
