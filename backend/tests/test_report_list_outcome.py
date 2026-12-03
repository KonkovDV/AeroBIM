"""Audit 1.2: the report list carries the package outcome, not only ``passed``.

``passed`` is false for REVIEW_REQUIRED, BLOCKED and FAILED alike. A reader of
the list that sees only ``passed`` cannot tell "needs a person" from "failed".
Every store puts the outcome in each list entry, the API returns it, and no
code in src builds a list entry without it.
"""

from __future__ import annotations

import ast
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aerobim.core.config.settings import Settings
from aerobim.core.di.tokens import Tokens
from aerobim.domain.models import ValidationReport, ValidationSummary
from aerobim.domain.package_outcome import PackageOutcome, summary_passed_from_outcome
from aerobim.infrastructure.adapters.filesystem_audit_store import FilesystemAuditStore
from aerobim.infrastructure.adapters.in_memory_audit_store import InMemoryAuditStore
from aerobim.infrastructure.di.bootstrap import bootstrap_container
from aerobim.presentation.http.api import create_http_app

_SRC = Path(__file__).resolve().parents[1] / "src" / "aerobim"
OUTCOMES: tuple[PackageOutcome | None, ...] = (None, *PackageOutcome)


def _report(index: int, outcome: PackageOutcome | None, tenant_id: str) -> ValidationReport:
    return ValidationReport(
        report_id=f"{index:032x}",
        request_id=f"req-{index}",
        ifc_path=None,
        created_at=datetime(2026, 12, 3, 0, index, tzinfo=UTC).isoformat(),
        requirements=(),
        issues=(),
        summary=ValidationSummary(
            requirement_count=0,
            issue_count=0,
            error_count=0,
            warning_count=0,
            passed=outcome is not None and summary_passed_from_outcome(outcome),
            outcome=outcome,
        ),
        tenant_id=tenant_id,
    )


def _expected() -> dict[str, PackageOutcome | None]:
    return {f"{index:032x}": outcome for index, outcome in enumerate(OUTCOMES, start=1)}


@pytest.mark.parametrize("kind", ["memory", "filesystem"])
def test_every_store_lists_the_outcome(kind: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = InMemoryAuditStore() if kind == "memory" else FilesystemAuditStore(Path(tmp))
        for index, outcome in enumerate(OUTCOMES, start=1):
            store.save(_report(index, outcome, "tenant-a"))
        listed = {entry.report_id: entry.outcome for entry in store.list_reports(None)}
    assert listed == _expected()


def test_passed_alone_cannot_tell_review_from_failure() -> None:
    not_passed = [outcome for outcome in PackageOutcome if not summary_passed_from_outcome(outcome)]
    assert set(not_passed) == {
        PackageOutcome.REVIEW_REQUIRED,
        PackageOutcome.BLOCKED,
        PackageOutcome.FAILED,
    }


def test_the_list_api_returns_the_outcome() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(
            application_name="aerobim-list-outcome",
            environment="test",
            host="127.0.0.1",
            port=8080,
            storage_dir=Path(tmp),
            debug=True,
            api_bearer_token="secret-token",
            api_tenant_id="tenant-a",
            enforce_object_acl=True,
            allow_anonymous_dev=False,
        )
        container = bootstrap_container(settings)
        store = container.resolve(Tokens.AUDIT_REPORT_STORE)
        for index, outcome in enumerate(OUTCOMES, start=1):
            store.save(_report(index, outcome, "tenant-a"))
        client = TestClient(create_http_app(container))
        response = client.get("/v1/reports", headers={"Authorization": "Bearer secret-token"})
    assert response.status_code == 200, response.text
    listed = {entry["report_id"]: entry["outcome"] for entry in response.json()["reports"]}
    assert listed == {
        report_id: (None if outcome is None else outcome.value)
        for report_id, outcome in _expected().items()
    }


def test_no_list_entry_in_src_is_built_without_the_outcome() -> None:
    missing = []
    for path in sorted(_SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "ReportSummaryEntry"
                and "outcome" not in {keyword.arg for keyword in node.keywords}
            ):
                missing.append(f"{path.relative_to(_SRC).as_posix()}:{node.lineno}")
    assert missing == []
