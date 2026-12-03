"""RTA-02: the shared bearer triages; only an expert decides or undoes a decision."""

from __future__ import annotations

import itertools
import tempfile
import typing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aerobim.core.config.settings import Settings
from aerobim.core.di.tokens import Tokens
from aerobim.domain.models import (
    FindingCategory,
    Severity,
    ValidationIssue,
    ValidationReport,
    ValidationSummary,
)
from aerobim.domain.object_acl import (
    HITL_EXPERT_EVENT_TYPES,
    HITL_SERVICE_EVENT_TYPES,
    AuthPrincipal,
    principal_may_append_hitl_event,
)
from aerobim.domain.review_event_append import ReviewEventAppendSpec
from aerobim.domain.review_state_machine import HITL_REVIEW_STATES
from aerobim.infrastructure.di.bootstrap import bootstrap_container
from aerobim.presentation.http.api import create_http_app
from aerobim.presentation.http.schemas import ReviewEventRequest

ROUTE_EVENT_TYPES = frozenset(
    typing.get_args(ReviewEventRequest.model_fields["event_type"].annotation)
)

# Independent statement of the rule, kept apart from object_acl.py.
SERVICE_MAY_WRITE = frozenset({"opened", "triaged", "escalated", "drawing_region_escalated"})
EXPERT_DECIDED = frozenset({"accepted", "rejected", "edited", "waived", "superseded"})
PRINCIPALS = {
    "service": AuthPrincipal(tenant_id="t", subject="api-bearer", is_service_token=True),
    "anonymous": AuthPrincipal(tenant_id="t", subject="anonymous-dev"),
    "blank": AuthPrincipal(tenant_id="t", subject=" "),
    "viewer": AuthPrincipal(tenant_id="t", subject="v@t", roles=frozenset({"viewer"})),
    "reviewer": AuthPrincipal(tenant_id="t", subject="r@t", roles=frozenset({"reviewer"})),
    "admin": AuthPrincipal(tenant_id="t", subject="a@t", roles=frozenset({"admin"})),
}


def _spec_allows(
    kind: str, event_type: str, state: str | None, *, enforce: bool, roles: bool
) -> bool:
    if event_type not in ROUTE_EVENT_TYPES:
        return False
    needs_expert = event_type not in SERVICE_MAY_WRITE or state in EXPERT_DECIDED
    if not needs_expert:
        return True
    if kind in {"service", "anonymous", "blank"}:
        return False
    if enforce and roles:
        return kind in {"reviewer", "admin"}
    return True


def test_every_route_event_type_is_classified_exactly_once() -> None:
    assert ROUTE_EVENT_TYPES == HITL_SERVICE_EVENT_TYPES | HITL_EXPERT_EVENT_TYPES
    assert not HITL_SERVICE_EVENT_TYPES & HITL_EXPERT_EVENT_TYPES


def test_gate_and_rule_agree_on_every_case() -> None:
    disagreements = []
    events = sorted(ROUTE_EVENT_TYPES | {"brand_new_2027", "accept", "close"})
    states: list[str | None] = [None, *sorted(HITL_REVIEW_STATES)]
    for kind, event_type, state, enforce, roles in itertools.product(
        PRINCIPALS, events, states, (False, True), (False, True)
    ):
        expected = _spec_allows(kind, event_type, state, enforce=enforce, roles=roles)
        actual = principal_may_append_hitl_event(
            enforce_hitl_reviewer_auth=enforce,
            require_hitl_reviewer_roles=roles,
            principal=PRINCIPALS[kind],
            event_type=event_type,
            current_state=state,
        )
        if actual is not expected:
            disagreements.append((kind, event_type, state, enforce, roles, expected))
    assert not disagreements, disagreements[:10]


@pytest.fixture
def bearer_client() -> typing.Iterator[tuple[TestClient, object, str]]:
    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(
            application_name="aerobim-rta02",
            environment="test",
            host="127.0.0.1",
            port=8080,
            storage_dir=Path(tmp),
            debug=True,
            api_bearer_token="rta02-shared-token",
        )
        container = bootstrap_container(settings)
        report_id = "d" * 32
        container.resolve(Tokens.AUDIT_REPORT_STORE).save(
            ValidationReport(
                report_id=report_id,
                request_id="req-rta02",
                ifc_path=Path("seed.ifc"),
                created_at=datetime.now(tz=UTC).isoformat(),
                requirements=(),
                issues=(
                    ValidationIssue(
                        rule_id="IDS-1",
                        severity=Severity.ERROR,
                        message="seed",
                        category=FindingCategory.IFC_VALIDATION,
                        finding_id="f-seed",
                        origin="deterministic",
                    ),
                ),
                summary=ValidationSummary(1, 1, 1, 0, False),
                tenant_id=settings.api_tenant_id,
            )
        )
        client = TestClient(
            create_http_app(container),
            headers={"Authorization": "Bearer rta02-shared-token"},
        )
        yield client, container.resolve(Tokens.REVIEW_EVENT_STORE), report_id


def _post(client: TestClient, report_id: str, event_type: str, **extra: object) -> int:
    body = {"event_type": event_type, "finding_id": "f-seed", **extra}
    return client.post(f"/v1/reports/{report_id}/review-events", json=body).status_code


def test_bearer_can_triage_but_not_undo_an_expert_decision(
    bearer_client: tuple[TestClient, typing.Any, str],
) -> None:
    client, review_store, report_id = bearer_client
    assert _post(client, report_id, "opened") == 200
    # An expert rejected the finding through their own session.
    review_store.append_api_event(
        ReviewEventAppendSpec(
            report_id=report_id,
            event_type="rejected",
            created_at=datetime.now(tz=UTC).isoformat(),
            actor="reviewer@tenant",
            note="dimension taken from the wrong sheet",
            finding_id="f-seed",
            previous_state="opened",
            idempotency_key="expert-reject-1",
        )
    )
    assert _post(client, report_id, "opened", previous_state="rejected") == 403
    assert _post(client, report_id, "superseded", previous_state="rejected") == 403
    assert _post(client, report_id, "norm_rule_proposed", note="relax REI") == 403
