"""One spelling of a tenant id for the API, the object ACL and every store (RTA-10).

The rule: Unicode NFC, then surrounding whitespace is stripped. Case is kept,
so ``Acme`` and ``acme`` are two tenants, as they already are two directories
under ``tenants/`` (``safe_storage_token``). Compatibility forms are not folded
either: NFKC would put fullwidth ``Ａcme`` in the ``Acme`` tenant (RT02).

Before this module the HTTP layer, the ACL, the report filters and the job
stores compared tenants with ``casefold`` while the report stores and the
storage prefix compared them exactly. Two tenants that differ only in case
then shared reports through the ACL and lost them in the stores. Every
comparison and every stored tenant goes through the functions below; a test
scans the source for a second spelling.
"""

from __future__ import annotations

import unicodedata
from urllib.parse import quote


def normalize_tenant_id(raw: object) -> str | None:
    """Return the canonical tenant id, or ``None`` for a missing or blank one."""

    if not isinstance(raw, str):
        return None
    text = unicodedata.normalize("NFC", raw).strip()
    return text or None


def tenant_id_or_empty(raw: object) -> str:
    """Canonical tenant id, or ``""`` where a store keeps "no tenant" as empty."""

    return normalize_tenant_id(raw) or ""


def same_tenant(left: object, right: object) -> bool:
    """True when both ids are bound and spell the same tenant. Unbound never matches."""

    canonical = normalize_tenant_id(left)
    return canonical is not None and canonical == normalize_tenant_id(right)


def same_tenant_scope(left: object, right: object) -> bool:
    """Like ``same_tenant``, but two unbound ids share the one unbound scope.

    For indexes where a job without a tenant is a scope of its own, such as
    idempotency keys in a lab without ACL.
    """

    return normalize_tenant_id(left) == normalize_tenant_id(right)


def tenant_key_segment(raw: object) -> str:
    """Encode a tenant for one segment of a delimited store key.

    ``_`` stands for no tenant. A bound tenant is ``t=`` plus its percent-encoded
    canonical id, so a ``:`` inside the id cannot move the next field: tenant
    ``urn:a`` with key ``b`` and tenant ``urn`` with key ``a:b`` stay apart.
    """

    canonical = normalize_tenant_id(raw)
    if canonical is None:
        return "_"
    return "t=" + quote(canonical, safe="")


__all__ = [
    "normalize_tenant_id",
    "same_tenant",
    "same_tenant_scope",
    "tenant_id_or_empty",
    "tenant_key_segment",
]
