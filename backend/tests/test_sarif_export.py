"""Tests for OASIS SARIF 2.1.0 export (domain, CLI, and HTTP route)."""

from __future__ import annotations

import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from aerobim.core.config.settings import Settings
from aerobim.core.di.tokens import Tokens
from aerobim.domain.finding_provenance import ensure_finding_provenance
from aerobim.domain.models import (
    ClashResult,
    FindingCategory,
    GeneratedRemark,
    ProblemZone,
    ReviewEvent,
    Severity,
    ValidationIssue,
    ValidationReport,
    ValidationSummary,
)
from aerobim.domain.package_outcome import PackageOutcome
from aerobim.domain.sarif_export import (
    SARIF_SCHEMA_URI,
    SARIF_VERSION,
    build_sarif_report,
)
from aerobim.infrastructure.di.bootstrap import bootstrap_container
from aerobim.presentation.http.api import create_http_app


def _sample_report() -> ValidationReport:
    det_issue = ensure_finding_provenance(
        ValidationIssue(
            rule_id="REQ-FIRE-001",
            severity=Severity.ERROR,
            message="Expected REI60, got REI30",
            ifc_entity="IfcWall",
            category=FindingCategory.IFC_VALIDATION,
            element_guid="1XYVUKGoDDbREfVxRKsHkl",
            property_set="Pset_WallCommon",
            property_name="FireRating",
            expected_value="REI60",
            observed_value="REI30",
            storey_name="Level 1",
            grid_axis="A",
            problem_zone=ProblemZone(sheet_id="C:/secret/host/AR-01.pdf", page_number=1),
            origin="deterministic",
            remark=GeneratedRemark(title="Fire rating", body="REI30 != REI60"),
        )
    )
    adv_issue = ensure_finding_provenance(
        ValidationIssue(
            rule_id="AGENT-NOTE-001",
            severity=Severity.ERROR,  # ADR-001: advisory must still downgrade to note/informational
            message="Model suggestion only",
            category=FindingCategory.CROSS_DOCUMENT,
            source_id="compliance-agent",
            origin="advisory",
        )
    )
    clash = ClashResult(
        element_a_guid="3ZAR7ASd14MuxcHc7_fqIb",
        element_b_guid="0aKrY0eXn00Qu9HBZ7Ao4t",
        clash_type="hard",
        distance=0.06,
        description="duct vs beam",
    )
    return ValidationReport(
        report_id="1" * 32,
        request_id="req-sarif",
        ifc_path=Path("/private/server/path/model.ifc"),
        created_at=datetime(2026, 12, 26, tzinfo=UTC).isoformat(),
        requirements=(),
        issues=(det_issue, adv_issue),
        summary=ValidationSummary(1, 2, 1, 0, False, outcome=PackageOutcome.FAILED),
        clash_results=(clash,),
        revision="P03",
    )


def test_sarif_structure_sanitizes_paths_and_isolates_advisory() -> None:
    report = _sample_report()
    sarif = build_sarif_report(report, reproducibility_hash="abc123")
    assert sarif["$schema"] == SARIF_SCHEMA_URI
    assert sarif["version"] == SARIF_VERSION
    run = sarif["runs"][0]
    inv = run["invocations"][0]
    assert inv["properties"]["writes_summary_passed"] is False
    assert inv["properties"]["reproducibility_hash"] == "abc123"
    assert inv["properties"]["summary_outcome"] == "failed"

    results = run["results"]
    by_rule = {item["ruleId"]: item for item in results}

    det = by_rule["REQ-FIRE-001"]
    assert det["level"] == "error"
    assert det["kind"] == "fail"
    assert det["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == "AR-01.pdf"
    logical_kinds = {loc["kind"] for loc in det["locations"][0]["logicalLocations"]}
    assert {"ifcElement", "ifcClass", "ifcBuildingStorey", "ifcGridAxis"}.issubset(logical_kinds)

    adv = by_rule["AGENT-NOTE-001"]
    assert adv["level"] == "none"
    assert adv["kind"] == "informational"
    assert adv["properties"]["origin"] == "advisory"

    clash = by_rule["AEROBIM-CLASH-HARD"]
    assert clash["level"] == "error"
    assert clash["relatedLocations"][0]["logicalLocations"][0]["name"] == "0aKrY0eXn00Qu9HBZ7Ao4t"
    assert clash["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == "model.ifc"

    serialized = json.dumps(sarif)
    assert "C:/secret/host" not in serialized
    assert "/private/server/path" not in serialized


def test_sarif_marks_rejected_findings_with_suppression_and_excludes_advisory() -> None:
    report = _sample_report()
    det = report.issues[0]
    events = (
        ReviewEvent(
            event_id="ev-1",
            report_id=report.report_id,
            event_type="rejected",
            created_at="2026-12-26T01:00:00+00:00",
            issue_rule_id=det.rule_id,
            finding_id=det.finding_id,
            resulting_state="rejected",
            actor="reviewer-1",
            note="Not applicable",
        ),
    )
    sarif = build_sarif_report(report, review_events=events, include_advisory=False)
    rule_ids = [item["ruleId"] for item in sarif["runs"][0]["results"]]
    assert "AGENT-NOTE-001" not in rule_ids
    det_res = next(item for item in sarif["runs"][0]["results"] if item["ruleId"] == "REQ-FIRE-001")
    assert det_res["suppressions"][0]["kind"] == "external"
    assert det_res["suppressions"][0]["status"] == "accepted"


def test_sarif_http_endpoint_requires_auth_and_returns_sarif_media_type() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(
            application_name="sarif-test",
            environment="test",
            host="127.0.0.1",
            port=8080,
            storage_dir=Path(tmp),
            debug=True,
            api_bearer_token="tok-123",
            allow_anonymous_dev=False,
        )
        container = bootstrap_container(settings)
        report = _sample_report()
        container.resolve(Tokens.AUDIT_REPORT_STORE).save(report)
        client = TestClient(create_http_app(container))

        assert client.get(f"/v1/reports/{report.report_id}/export/sarif").status_code == 401
        resp = client.get(
            f"/v1/reports/{report.report_id}/export/sarif",
            headers={"Authorization": "Bearer tok-123"},
        )
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("application/sarif+json")
        assert resp.json()["version"] == "2.1.0"
