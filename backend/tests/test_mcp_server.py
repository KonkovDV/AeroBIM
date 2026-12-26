"""Tests for AeroBIM's verdict-isolated, read-only MCP JSON-RPC 2.0 server."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime

from aerobim.domain.finding_provenance import ensure_finding_provenance
from aerobim.domain.information_takeoff import TakeoffElementRecord, build_information_takeoff
from aerobim.domain.mcp_protocol import (
    DEFAULT_MCP_PROTOCOL_VERSION,
    ReadOnlyMcpDispatcher,
    read_jsonrpc_message,
    write_jsonrpc_message,
)
from aerobim.domain.models import (
    FindingCategory,
    ReportListFilters,
    ReportSummaryEntry,
    Severity,
    ValidationIssue,
    ValidationReport,
    ValidationSummary,
)
from aerobim.domain.package_outcome import PackageOutcome


def _make_report(report_id: str, tenant_id: str, *, revision: str = "P01") -> ValidationReport:
    det = ensure_finding_provenance(
        ValidationIssue(
            rule_id="REQ-FIRE-001",
            severity=Severity.ERROR,
            message="REI30 != REI60",
            category=FindingCategory.IFC_VALIDATION,
            element_guid="1XYVUKGoDDbREfVxRKsHkl",
            origin="deterministic",
        )
    )
    adv = ensure_finding_provenance(
        ValidationIssue(
            rule_id="AGENT-001",
            severity=Severity.WARNING,
            message="Advisory note",
            category=FindingCategory.CROSS_DOCUMENT,
            source_id="compliance-agent",
            origin="advisory",
        )
    )
    return ValidationReport(
        report_id=report_id,
        request_id="req-mcp",
        ifc_path=None,
        created_at=datetime(2026, 12, 26, tzinfo=UTC).isoformat(),
        requirements=(),
        issues=(det, adv),
        summary=ValidationSummary(1, 2, 1, 0, False, outcome=PackageOutcome.FAILED),
        tenant_id=tenant_id,
        revision=revision,
    )


def _dispatcher(*, tenant_id: str | None = None) -> ReadOnlyMcpDispatcher:
    r1 = _make_report("a" * 32, "Acme", revision="P01")
    r2 = _make_report("b" * 32, "acme", revision="P02")
    reports = {r1.report_id: r1, r2.report_id: r2}

    def _list(filters: ReportListFilters) -> list[ReportSummaryEntry]:
        return [
            ReportSummaryEntry(
                report_id=r.report_id,
                request_id=r.request_id,
                created_at=r.created_at,
                passed=r.summary.passed,
                issue_count=r.summary.issue_count,
                tenant_id=r.tenant_id,
                outcome=r.summary.outcome,
            )
            for r in reports.values()
        ]

    def _takeoff(report: ValidationReport, group_by: object, props: object):
        return build_information_takeoff(
            (
                TakeoffElementRecord(
                    element_guid="g-1",
                    ifc_class="IfcWall",
                    storey_name="L1",
                    net_area_m2="10.5",
                ),
            ),
            model_name="sample.ifc",
        )

    return ReadOnlyMcpDispatcher(
        list_reports=_list,
        load_report=reports.get,
        run_takeoff=_takeoff,
        bound_tenant_id=tenant_id,
    )


def test_mcp_handshake_and_read_only_tool_catalog() -> None:
    disp = _dispatcher()
    init = disp.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": DEFAULT_MCP_PROTOCOL_VERSION},
        }
    )
    assert init is not None
    assert init["result"]["protocolVersion"] == DEFAULT_MCP_PROTOCOL_VERSION
    assert disp.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

    listed = disp.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert listed is not None
    tools = listed["result"]["tools"]
    assert len(tools) == 8
    assert all(tool["annotations"]["readOnlyHint"] is True for tool in tools)
    assert all(tool["annotations"]["destructiveHint"] is False for tool in tools)


def test_mcp_enforces_case_sensitive_tenant_isolation_and_blocks_unknown_tools() -> None:
    disp = _dispatcher(tenant_id="Acme")
    listed = disp.handle_message(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_reports"}}
    )
    assert listed is not None
    payload = listed["result"]["structuredContent"]
    assert payload["count"] == 1
    assert payload["reports"][0]["report_id"] == "a" * 32
    assert payload["writes_summary_passed"] is False

    # Case-distinct tenant "acme" must NOT be visible to "Acme" (RTA-10).
    denied = disp.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "get_report_summary", "arguments": {"report_id": "b" * 32}},
        }
    )
    assert denied is not None
    assert denied["result"]["isError"] is True
    assert "not found" in denied["result"]["content"][0]["text"]

    # Mutating / unknown tool must be refused with JSON-RPC -32602.
    mut = disp.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "set_summary_passed", "arguments": {"passed": True}},
        }
    )
    assert mut is not None
    assert mut["error"]["code"] == -32602

    # Path-traversal report_id must be rejected.
    bad_id = disp.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "get_report_summary", "arguments": {"report_id": "../secret"}},
        }
    )
    assert bad_id is not None
    assert bad_id["result"]["isError"] is True


def test_mcp_queries_sarif_takeoff_and_stdio_framing() -> None:
    disp = _dispatcher()
    findings = disp.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {
                "name": "query_findings",
                "arguments": {"report_id": "a" * 32, "origin": "advisory"},
            },
        }
    )
    assert findings is not None
    assert findings["result"]["structuredContent"]["total_matched"] == 1
    assert findings["result"]["structuredContent"]["findings"][0]["origin"] == "advisory"

    sarif = disp.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {"name": "export_sarif", "arguments": {"report_id": "a" * 32}},
        }
    )
    assert sarif is not None
    assert sarif["result"]["structuredContent"]["version"] == "2.1.0"

    ito = disp.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {"name": "run_information_takeoff", "arguments": {"report_id": "a" * 32}},
        }
    )
    assert ito is not None
    assert ito["result"]["structuredContent"]["artifact_type"] == "information_takeoff"

    buf = io.BytesIO()
    write_jsonrpc_message(buf, {"jsonrpc": "2.0", "id": 1, "method": "ping"}, framed=True)
    buf.seek(0)
    msg, framed = read_jsonrpc_message(buf) or ({}, False)
    assert framed is True
    assert msg["method"] == "ping"

    ndjson_buf = io.BytesIO(
        (json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"}) + "\n").encode("utf-8")
    )
    msg2, framed2 = read_jsonrpc_message(ndjson_buf) or ({}, True)
    assert framed2 is False
    assert msg2["id"] == 2
