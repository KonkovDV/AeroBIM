"""RTA-10: one tenant-id rule for the API, the object ACL and every store.

The rule: NFC, surrounding whitespace stripped, case kept, compatibility forms
kept. Every consumer is checked against a separate statement of it on a grid of
spellings, and the source is scanned for a second spelling.
"""

from __future__ import annotations

import ast
import itertools
import tempfile
from pathlib import Path

import pytest
from fastapi import HTTPException

from aerobim.application.services.report_list_filters import apply_report_list_filters
from aerobim.core.config.settings import Settings
from aerobim.core.di.container import Container
from aerobim.core.di.tokens import Tokens
from aerobim.core.security.path_jail import tenant_storage_prefix
from aerobim.core.security.tenant_id import (
    normalize_tenant_id,
    same_tenant,
    same_tenant_scope,
    tenant_key_segment,
)
from aerobim.domain.models import (
    AnalyzeProjectPackageJob,
    JobStatus,
    ReportListFilters,
    ReportSummaryEntry,
)
from aerobim.domain.object_acl import AuthPrincipal, principal_may_access_tenant_id
from aerobim.infrastructure.adapters.in_memory_analyze_project_package_job_store import (
    InMemoryAnalyzeProjectPackageJobStore,
)
from aerobim.presentation.http.context import ApiContext

_SRC = Path(__file__).resolve().parents[1] / "src" / "aerobim"

# Spellings: case, NFC vs NFD, surrounding whitespace, fullwidth (NFKC) and blanks.
SPELLINGS: tuple[str | None, ...] = (
    "acme",
    "Acme",
    "ACME",
    "  acme\t",
    "café",
    "café",
    " café ",
    "Ａcme",
    "urn:org:acme",
    "",
    "   ",
    None,
)


# Independent statement of the rule, kept apart from core/security/tenant_id.py:
# the classes of spellings that name one tenant.
_SAME_TENANT_CLASSES: tuple[frozenset[str], ...] = (
    frozenset({"acme", "  acme\t"}),
    frozenset({"Acme"}),
    frozenset({"ACME"}),
    frozenset({"café", "café", " café "}),
    frozenset({"Ａcme"}),
    frozenset({"urn:org:acme"}),
)
_UNBOUND: frozenset[str | None] = frozenset({"", "   ", None})


def _expected_same(left: str | None, right: str | None) -> bool:
    if left in _UNBOUND or right in _UNBOUND:
        return False
    return any(left in cls and right in cls for cls in _SAME_TENANT_CLASSES)


def _pairs() -> list[tuple[str | None, str | None]]:
    return list(itertools.product(SPELLINGS, SPELLINGS))


def test_the_classes_cover_every_bound_spelling() -> None:
    bound = {s for s in SPELLINGS if s not in _UNBOUND}
    assert bound == set().union(*_SAME_TENANT_CLASSES)


def test_normalize_keeps_case_and_compatibility_forms() -> None:
    assert normalize_tenant_id("  Acme \n") == "Acme"
    assert normalize_tenant_id("café") == "café"
    assert normalize_tenant_id("Ａcme") == "Ａcme"
    for blank in ("", "   ", None, 42, b"acme"):
        assert normalize_tenant_id(blank) is None


def test_same_tenant_agrees_with_the_rule_on_every_pair() -> None:
    disagreements = [
        (left, right)
        for left, right in _pairs()
        if same_tenant(left, right) is not _expected_same(left, right)
    ]
    assert disagreements == []


def test_object_acl_agrees_with_the_rule_on_every_pair() -> None:
    disagreements = []
    for principal_tenant, resource_tenant in _pairs():
        allowed = principal_may_access_tenant_id(
            enforce_object_acl=True,
            principal=AuthPrincipal(tenant_id=principal_tenant),
            tenant_id=resource_tenant,
        )
        if allowed is not _expected_same(principal_tenant, resource_tenant):
            disagreements.append((principal_tenant, resource_tenant))
    assert disagreements == []


def test_principal_holds_the_canonical_spelling() -> None:
    assert AuthPrincipal(tenant_id=" café ").tenant_id == "café"
    assert AuthPrincipal(tenant_id="ACME").tenant_id == "ACME"
    assert AuthPrincipal(tenant_id="   ").tenant_id is None


def test_report_list_filter_agrees_with_the_rule() -> None:
    entries = [
        ReportSummaryEntry(
            report_id=f"r{index}",
            request_id="req",
            created_at="2026-12-03T00:00:00Z",
            passed=True,
            issue_count=0,
            tenant_id=spelling,
        )
        for index, spelling in enumerate(SPELLINGS)
    ]
    for wanted in SPELLINGS:
        if wanted is None:
            continue
        kept = apply_report_list_filters(entries, ReportListFilters(tenant_id=wanted))
        kept_tenants = [entry.tenant_id for entry in kept]
        if wanted in _UNBOUND:
            expected = [s for s in SPELLINGS if s in _UNBOUND]
        else:
            expected = [s for s in SPELLINGS if _expected_same(wanted, s)]
        assert kept_tenants == expected, wanted


def test_job_store_counts_and_idempotency_agree_with_the_rule() -> None:
    for stored in SPELLINGS:
        store = InMemoryAnalyzeProjectPackageJobStore()
        store.create(
            AnalyzeProjectPackageJob(
                job_id="job-1",
                request_id="req",
                status=JobStatus.QUEUED,
                created_at="2026-12-03T00:00:00Z",
                idempotency_key="idem-1",
                tenant_id=stored,
            )
        )
        for asked in SPELLINGS:
            expected_count = 1 if _expected_same(stored, asked) else 0
            assert store.count_active_for_tenant(asked or "") == expected_count, (stored, asked)
            found = store.get_by_idempotency_key("idem-1", tenant_id=asked)
            same_scope = _expected_same(stored, asked) or (stored in _UNBOUND and asked in _UNBOUND)
            assert (found is not None) is same_scope, (stored, asked)


def test_same_tenant_scope_lets_two_unbound_ids_share_one_scope() -> None:
    assert same_tenant_scope(None, "  ")
    assert not same_tenant_scope("acme", None)
    assert not same_tenant_scope("acme", "ACME")


def test_store_key_segment_is_injective_and_keeps_case() -> None:
    segments = {}
    for spelling in SPELLINGS:
        canonical = normalize_tenant_id(spelling)
        segments.setdefault(tenant_key_segment(spelling), set()).add(canonical)
    assert all(len(canonicals) == 1 for canonicals in segments.values())
    assert tenant_key_segment(None) == "_"
    assert tenant_key_segment("_") != tenant_key_segment(None)
    # A ":" inside the tenant cannot move the idempotency key boundary.
    left = f"idem:{tenant_key_segment('urn:a')}:b"
    right = f"idem:{tenant_key_segment('urn')}:a:b"
    assert left != right


def test_storage_prefix_uses_the_same_spelling() -> None:
    assert tenant_storage_prefix(" café ") == tenant_storage_prefix("café")
    assert tenant_storage_prefix("Acme") != tenant_storage_prefix("acme")


class _Unused:
    """Stands in for the logger, use cases and audit store this check never calls."""

    def __getattr__(self, name: str) -> object:
        return lambda *args, **kwargs: None


def _ctx(storage: Path, *, enforce_object_acl: bool) -> ApiContext:
    settings = Settings(
        application_name="aerobim-tenant-test",
        environment="test",
        host="127.0.0.1",
        port=8080,
        storage_dir=storage,
        debug=True,
        enforce_object_acl=enforce_object_acl,
    )
    container = Container()
    container.register(Tokens.SETTINGS, lambda _: settings)
    for token in (
        Tokens.LOGGER,
        Tokens.VALIDATE_IFC_AGAINST_IDS_USE_CASE,
        Tokens.ANALYZE_PROJECT_PACKAGE_USE_CASE,
        Tokens.AUDIT_REPORT_STORE,
    ):
        container.register(token, lambda _: _Unused())
    return ApiContext(container)


@pytest.mark.parametrize("enforce", [True, False])
def test_body_tenant_must_spell_the_bound_tenant(enforce: bool) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ctx = _ctx(Path(tmp), enforce_object_acl=enforce)
        principal = AuthPrincipal(tenant_id="acme")
        assert ctx.resolve_bound_tenant(principal, payload_tenant_id=" acme ") == "acme"
        with pytest.raises(HTTPException) as caught:
            ctx.resolve_bound_tenant(principal, payload_tenant_id="ACME")
        assert caught.value.status_code == 400
        nfd = AuthPrincipal(tenant_id="café")
        assert ctx.resolve_bound_tenant(nfd, payload_tenant_id="café") == "café"


# Names that hold something other than a tenant id: an OIDC claim name, a salt,
# a storage prefix.
_NOT_A_TENANT_ID = frozenset(
    {"oidc_tenant_claim", "tenant_claim", "tenant_salt", "tenant_prefix", "tenant_seg"}
)
_CASE_CALLS = frozenset({"casefold", "lower", "upper", "swapcase", "title", "capitalize"})
_TRIM_CALLS = frozenset({"strip", "lstrip", "rstrip"})


def _tenant_names(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for sub in ast.walk(node):
        name = sub.id if isinstance(sub, ast.Name) else getattr(sub, "attr", None)
        if isinstance(name, str) and "tenant" in name.lower() and name not in _NOT_A_TENANT_ID:
            names.add(name)
        if (
            isinstance(sub, ast.Call)
            and isinstance(sub.func, ast.Attribute)
            and sub.func.attr == "get"
            and sub.args
            and isinstance(sub.args[0], ast.Constant)
            and sub.args[0].value == "tenant_id"
        ):
            names.add("get('tenant_id')")
    return names


def test_no_second_spelling_of_the_rule_in_src() -> None:
    hits = []
    for path in sorted(_SRC.rglob("*.py")):
        rel = path.relative_to(_SRC).as_posix()
        if rel == "core/security/tenant_id.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                attr = node.func.attr
                if attr in _CASE_CALLS | _TRIM_CALLS and _tenant_names(node.func.value):
                    hits.append(f"{rel}:{node.lineno}: {attr} on a tenant id")
                if attr == "normalize" and any(_tenant_names(arg) for arg in node.args):
                    hits.append(f"{rel}:{node.lineno}: normalize on a tenant id")
            if (
                isinstance(node, ast.Compare)
                and len(node.ops) == 1
                and isinstance(node.ops[0], ast.Eq | ast.NotEq)
                and _tenant_names(node.left)
                and _tenant_names(node.comparators[0])
            ):
                hits.append(f"{rel}:{node.lineno}: tenant ids compared with == or !=")
    assert hits == []
