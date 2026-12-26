"""Verdict-isolated, read-only Model Context Protocol (MCP) JSON-RPC 2.0 core.

Implements the MCP handshake (``initialize``, ``notifications/initialized``,
``ping``), read-only ``tools/list`` & ``tools/call``, and ``resources/list`` &
``resources/read`` with zero third-party dependencies.

Security and verdict invariants (ADR-001):
- Zero mutating tools: MCP clients can never write ``summary.passed``, append
  review decisions, or modify stored reports.
- Tenant isolation goes strictly through ``normalize_tenant_id`` and
  ``principal_may_access_tenant_id``.
- Advisory origin classification goes strictly through ``resolve_issue_origin``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any, BinaryIO, Final

from aerobim.core.security.tenant_id import normalize_tenant_id
from aerobim.domain.advisory_origin import resolve_issue_origin
from aerobim.domain.check_coverage import coverage_from_report, derive_report_scope
from aerobim.domain.information_takeoff import InformationTakeoffResult
from aerobim.domain.models import (
    ReportListFilters,
    ReportSummaryEntry,
    ReviewEvent,
    ValidationReport,
)
from aerobim.domain.object_acl import AuthPrincipal, principal_may_access_tenant_id
from aerobim.domain.revision_diff import compare_report_revisions
from aerobim.domain.run_manifest import build_run_manifest
from aerobim.domain.sarif_export import build_sarif_report

DEFAULT_MCP_PROTOCOL_VERSION: Final = "2025-11-25"
SUPPORTED_MCP_PROTOCOL_VERSIONS: Final[tuple[str, ...]] = (
    "2025-11-25",
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
)
SERVER_NAME: Final = "aerobim-readonly-mcp"
SERVER_VERSION: Final = "0.1.0"
_REPORT_ID_RE: Final = re.compile(r"^[0-9a-fA-F-]{8,64}$")
_MAX_MESSAGE_BYTES: Final = 16 * 1024 * 1024

_READ_ONLY_ANNOTATIONS: Final[dict[str, bool]] = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}

MCP_TOOL_DEFINITIONS: Final[tuple[dict[str, Any], ...]] = (
    {
        "name": "list_reports",
        "description": "List stored AeroBIM validation reports visible to the bound tenant.",
        "annotations": _READ_ONLY_ANNOTATIONS,
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "discipline": {"type": "string"},
                "passed": {"type": "boolean"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_report_summary",
        "description": "Return report summary, outcome, capabilities, and reproducibility hash.",
        "annotations": _READ_ONLY_ANNOTATIONS,
        "inputSchema": {
            "type": "object",
            "properties": {"report_id": {"type": "string"}},
            "required": ["report_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "query_findings",
        "description": "Filter findings in a report by severity, origin, rule_id, or category.",
        "annotations": _READ_ONLY_ANNOTATIONS,
        "inputSchema": {
            "type": "object",
            "properties": {
                "report_id": {"type": "string"},
                "severity": {"type": "string", "enum": ["error", "warning", "info"]},
                "origin": {"type": "string", "enum": ["deterministic", "advisory"]},
                "rule_id": {"type": "string"},
                "category": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500},
            },
            "required": ["report_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_coverage_map",
        "description": "Return per-source check coverage (silence never means pass).",
        "annotations": _READ_ONLY_ANNOTATIONS,
        "inputSchema": {
            "type": "object",
            "properties": {"report_id": {"type": "string"}},
            "required": ["report_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "explain_package_outcome",
        "description": "Explain summary.outcome, capability states, and reproducibility binding.",
        "annotations": _READ_ONLY_ANNOTATIONS,
        "inputSchema": {
            "type": "object",
            "properties": {"report_id": {"type": "string"}},
            "required": ["report_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "compare_revisions",
        "description": "Diff findings and severity changes between two reports.",
        "annotations": _READ_ONLY_ANNOTATIONS,
        "inputSchema": {
            "type": "object",
            "properties": {
                "baseline_report_id": {"type": "string"},
                "against_report_id": {"type": "string"},
            },
            "required": ["baseline_report_id", "against_report_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "export_sarif",
        "description": "Render a report as OASIS SARIF 2.1.0 JSON.",
        "annotations": _READ_ONLY_ANNOTATIONS,
        "inputSchema": {
            "type": "object",
            "properties": {
                "report_id": {"type": "string"},
                "locale": {"type": "string", "enum": ["ru", "en"]},
                "include_advisory": {"type": "boolean"},
            },
            "required": ["report_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "run_information_takeoff",
        "description": "Run deterministic Decimal IFC information takeoff for a report model.",
        "annotations": _READ_ONLY_ANNOTATIONS,
        "inputSchema": {
            "type": "object",
            "properties": {
                "report_id": {"type": "string"},
                "group_by": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "tracked_properties": {
                    "type": "array",
                    "items": {"type": "string"},
                },
            },
            "required": ["report_id"],
            "additionalProperties": False,
        },
    },
)

_TOOL_NAMES: Final[frozenset[str]] = frozenset(tool["name"] for tool in MCP_TOOL_DEFINITIONS)


def _validate_report_id(raw: object) -> str:
    if not isinstance(raw, str):
        raise ValueError("report_id must be a string")
    value = raw.strip()
    if not _REPORT_ID_RE.match(value):
        raise ValueError(f"invalid report_id: {raw!r}")
    return value


def _capability_snapshot(report: ValidationReport) -> dict[str, dict[str, str | None]]:
    caps = report.capabilities
    if caps is None:
        return {}
    result: dict[str, dict[str, str | None]] = {}
    for field_name in sorted(vars(caps).keys()):
        status_obj = getattr(caps, field_name, None)
        if status_obj is None:
            continue
        state = getattr(status_obj, "status", status_obj)
        reason = getattr(status_obj, "reason", None)
        result[field_name] = {
            "status": state.value if hasattr(state, "value") else str(state),
            "reason": None if reason is None else str(reason),
        }
    return result


def _jsonrpc_error(request_id: object, code: int, message: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


def _jsonrpc_result(request_id: object, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _tool_ok(payload: dict[str, Any]) -> dict[str, Any]:
    enriched = {
        **payload,
        "read_only": True,
        "writes_summary_passed": False,
    }
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(enriched, ensure_ascii=False, indent=2),
            }
        ],
        "structuredContent": enriched,
        "isError": False,
    }


def _tool_error(message: str) -> dict[str, Any]:
    payload = {
        "error": message,
        "read_only": True,
        "writes_summary_passed": False,
    }
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
        "isError": True,
    }


class ReadOnlyMcpDispatcher:
    """In-process dispatcher for AeroBIM's read-only MCP JSON-RPC 2.0 server."""

    def __init__(
        self,
        *,
        list_reports: Callable[[ReportListFilters], Sequence[ReportSummaryEntry]],
        load_report: Callable[[str], ValidationReport | None],
        load_review_events: Callable[[str], Sequence[ReviewEvent]] | None = None,
        run_takeoff: Callable[
            [ValidationReport, Sequence[str] | None, Sequence[str] | None],
            InformationTakeoffResult,
        ]
        | None = None,
        bound_tenant_id: str | None = None,
        enforce_object_acl: bool = False,
    ) -> None:
        self._list_reports = list_reports
        self._load_report = load_report
        self._load_review_events = load_review_events
        self._run_takeoff = run_takeoff
        self._bound_tenant_id = normalize_tenant_id(bound_tenant_id)
        self._enforce_object_acl = bool(enforce_object_acl or self._bound_tenant_id)
        self._principal = AuthPrincipal(
            tenant_id=self._bound_tenant_id,
            subject="mcp-readonly",
            is_service_token=True,
            auth_scheme="bearer" if self._bound_tenant_id else "anonymous",
        )

    def _authorized_report(self, report_id: str) -> ValidationReport:
        report = self._load_report(report_id)
        if report is None:
            raise LookupError("report not found")
        if self._enforce_object_acl and not self._bound_tenant_id:
            raise LookupError("report not found")
        allowed = principal_may_access_tenant_id(
            enforce_object_acl=self._enforce_object_acl,
            principal=self._principal,
            tenant_id=report.tenant_id,
        )
        if not allowed:
            raise LookupError("report not found")
        return report

    def _events(self, report_id: str) -> Sequence[ReviewEvent]:
        if self._load_review_events is None:
            return ()
        return self._load_review_events(report_id)

    def _visible_entries(self, filters: ReportListFilters) -> list[ReportSummaryEntry]:
        entries = list(self._list_reports(filters))
        if not self._bound_tenant_id:
            return entries
        visible: list[ReportSummaryEntry] = []
        for entry in entries:
            if principal_may_access_tenant_id(
                enforce_object_acl=True,
                principal=self._principal,
                tenant_id=entry.tenant_id,
            ):
                visible.append(entry)
        return visible

    def handle_message(self, message: Mapping[str, Any]) -> dict[str, Any] | None:
        """Dispatch one JSON-RPC 2.0 request or notification."""

        if message.get("jsonrpc") != "2.0":
            return _jsonrpc_error(message.get("id"), -32600, "invalid jsonrpc version")
        method = message.get("method")
        if not isinstance(method, str) or not method:
            return _jsonrpc_error(message.get("id"), -32600, "missing method")

        is_notification = "id" not in message
        request_id = message.get("id")
        raw_params = message.get("params")
        params: Mapping[str, Any] = raw_params if isinstance(raw_params, Mapping) else {}

        if method == "notifications/initialized":
            return None
        if method == "initialize":
            client_version = str(params.get("protocolVersion") or "").strip()
            chosen_version = (
                client_version
                if client_version in SUPPORTED_MCP_PROTOCOL_VERSIONS
                else DEFAULT_MCP_PROTOCOL_VERSION
            )
            return _jsonrpc_result(
                request_id,
                {
                    "protocolVersion": chosen_version,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                    },
                    "serverInfo": {
                        "name": SERVER_NAME,
                        "version": SERVER_VERSION,
                    },
                    "instructions": (
                        "Read-only AeroBIM validation server (ADR-001). "
                        "No tool can modify reports, decisions, or summary.passed."
                    ),
                },
            )
        if is_notification:
            return None
        if method == "ping":
            return _jsonrpc_result(request_id, {})
        if method == "tools/list":
            return _jsonrpc_result(request_id, {"tools": list(MCP_TOOL_DEFINITIONS)})
        if method == "resources/list":
            return self._handle_resources_list(request_id)
        if method == "resources/read":
            return self._handle_resources_read(request_id, params)
        if method == "tools/call":
            return self._handle_tools_call(request_id, params)
        return _jsonrpc_error(request_id, -32601, f"method not found: {method}")

    def _handle_resources_list(self, request_id: object) -> dict[str, Any]:
        entries = self._visible_entries(ReportListFilters())
        resources: list[dict[str, str]] = []
        for entry in entries:
            resources.append(
                {
                    "uri": f"aerobim://reports/{entry.report_id}",
                    "name": f"Report {entry.report_id}",
                    "mimeType": "application/json",
                }
            )
            resources.append(
                {
                    "uri": f"aerobim://reports/{entry.report_id}/sarif",
                    "name": f"Report {entry.report_id} SARIF 2.1.0",
                    "mimeType": "application/sarif+json",
                }
            )
        return _jsonrpc_result(request_id, {"resources": resources})

    def _handle_resources_read(
        self, request_id: object, params: Mapping[str, Any]
    ) -> dict[str, Any]:
        uri = str(params.get("uri") or "").strip()
        if not uri.startswith("aerobim://reports/"):
            return _jsonrpc_error(request_id, -32602, f"unsupported resource uri: {uri!r}")
        remainder = uri[len("aerobim://reports/") :]
        parts = remainder.split("/")
        if len(parts) not in {1, 2} or (len(parts) == 2 and parts[1] != "sarif"):
            return _jsonrpc_error(request_id, -32602, f"unsupported resource uri: {uri!r}")
        try:
            report_id = _validate_report_id(parts[0])
            report = self._authorized_report(report_id)
        except ValueError as exc:
            return _jsonrpc_error(request_id, -32602, str(exc))
        except (LookupError, PermissionError):
            return _jsonrpc_error(request_id, -32002, "resource not found")

        if len(parts) == 2 and parts[1] == "sarif":
            manifest = build_run_manifest(report, request_id=report.request_id)
            sarif = build_sarif_report(
                report,
                review_events=self._events(report_id),
                reproducibility_hash=manifest.reproducibility_hash,
            )
            return _jsonrpc_result(
                request_id,
                {
                    "contents": [
                        {
                            "uri": uri,
                            "mimeType": "application/sarif+json",
                            "text": json.dumps(sarif, ensure_ascii=False, indent=2),
                        }
                    ]
                },
            )
        summary = self._report_summary_payload(report)
        return _jsonrpc_result(
            request_id,
            {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": "application/json",
                        "text": json.dumps(summary, ensure_ascii=False, indent=2),
                    }
                ]
            },
        )

    def _report_summary_payload(self, report: ValidationReport) -> dict[str, Any]:
        manifest = build_run_manifest(report, request_id=report.request_id)
        outcome = report.summary.outcome
        return {
            "report_id": report.report_id,
            "request_id": report.request_id,
            "revision": report.revision,
            "created_at": report.created_at,
            "project_name": report.project_name,
            "discipline": report.discipline,
            "summary": {
                "requirement_count": report.summary.requirement_count,
                "issue_count": report.summary.issue_count,
                "error_count": report.summary.error_count,
                "warning_count": report.summary.warning_count,
                "passed": bool(report.summary.passed),
                "outcome": outcome.value if outcome is not None else None,
            },
            "reproducibility_hash": manifest.reproducibility_hash,
            "capabilities": _capability_snapshot(report),
            "run_passport": getattr(report, "run_passport", None),
        }

    def _handle_tools_call(self, request_id: object, params: Mapping[str, Any]) -> dict[str, Any]:
        name = str(params.get("name") or "").strip()
        if name not in _TOOL_NAMES:
            return _jsonrpc_error(request_id, -32602, f"unknown or disallowed tool: {name!r}")
        raw_args = params.get("arguments")
        args: Mapping[str, Any] = raw_args if isinstance(raw_args, Mapping) else {}
        try:
            payload = self._dispatch_tool(name, args)
        except (ValueError, LookupError, PermissionError, RuntimeError, FileNotFoundError) as exc:
            return _jsonrpc_result(request_id, _tool_error(str(exc)))
        return _jsonrpc_result(request_id, _tool_ok(payload))

    def _dispatch_tool(self, name: str, args: Mapping[str, Any]) -> dict[str, Any]:
        if name == "list_reports":
            project = str(args["project"]) if args.get("project") is not None else None
            discipline = str(args["discipline"]) if args.get("discipline") is not None else None
            raw_passed = args.get("passed")
            passed_filter = raw_passed if isinstance(raw_passed, bool) else None
            entries = self._visible_entries(
                ReportListFilters(
                    project=project,
                    discipline=discipline,
                    passed=passed_filter,
                    tenant_id=self._bound_tenant_id,
                )
            )
            return {
                "count": len(entries),
                "reports": [
                    {
                        "report_id": entry.report_id,
                        "request_id": entry.request_id,
                        "project_name": entry.project_name,
                        "discipline": entry.discipline,
                        "passed": bool(entry.passed),
                        "outcome": (
                            entry.outcome.value
                            if entry.outcome is not None and hasattr(entry.outcome, "value")
                            else entry.outcome
                        ),
                        "issue_count": entry.issue_count,
                        "created_at": entry.created_at,
                    }
                    for entry in entries
                ],
            }

        if name == "compare_revisions":
            baseline_id = _validate_report_id(args.get("baseline_report_id"))
            against_id = _validate_report_id(args.get("against_report_id"))
            baseline = self._authorized_report(baseline_id)
            against = self._authorized_report(against_id)
            return compare_report_revisions(baseline, against).to_dict()

        report_id = _validate_report_id(args.get("report_id"))
        report = self._authorized_report(report_id)

        if name == "get_report_summary":
            return self._report_summary_payload(report)

        if name == "query_findings":
            severity_filter = str(args.get("severity") or "").strip().lower()
            origin_filter = str(args.get("origin") or "").strip().lower()
            rule_filter = str(args.get("rule_id") or "").strip()
            category_filter = str(args.get("category") or "").strip().lower()
            raw_limit = args.get("limit", 100)
            if isinstance(raw_limit, bool) or not isinstance(raw_limit, int):
                raise ValueError("limit must be an integer")
            limit = max(1, min(raw_limit, 500))
            matched: list[dict[str, Any]] = []
            for issue in report.issues:
                origin = resolve_issue_origin(issue)
                if severity_filter and issue.severity.value != severity_filter:
                    continue
                if origin_filter and origin != origin_filter:
                    continue
                if rule_filter and issue.rule_id != rule_filter:
                    continue
                if category_filter and issue.category.value != category_filter:
                    continue
                matched.append(
                    {
                        "finding_id": issue.finding_id,
                        "rule_id": issue.rule_id,
                        "severity": issue.severity.value,
                        "origin": origin,
                        "category": issue.category.value,
                        "message": issue.message,
                        "source_id": issue.source_id,
                        "target_ref": issue.target_ref,
                        "element_guid": issue.element_guid,
                        "element_name": getattr(issue, "element_name", None),
                        "ifc_entity": issue.ifc_entity,
                        "storey_name": issue.storey_name,
                        "property_set": issue.property_set,
                        "property_name": issue.property_name,
                        "expected_value": issue.expected_value,
                        "observed_value": issue.observed_value,
                        "unit": issue.unit,
                        "evidence_refs": list(issue.evidence_refs),
                    }
                )
            return {
                "report_id": report_id,
                "total_matched": len(matched),
                "findings": matched[:limit],
            }

        if name == "get_coverage_map":
            scope = derive_report_scope(report)
            return coverage_from_report(report, scope=scope).to_dict(report=report)

        if name == "explain_package_outcome":
            summary = self._report_summary_payload(report)
            caps = summary["capabilities"]
            non_ok = {k: v for k, v in caps.items() if v.get("status") != "ok"}
            return {
                **summary,
                "non_ok_capabilities": non_ok,
                "explanation": (
                    "summary.passed and summary.outcome are computed solely by the deterministic "
                    "core (ADR-001). Missing or non-OK required capabilities fail closed."
                ),
            }

        if name == "export_sarif":
            locale = str(args.get("locale") or "ru").strip().lower()
            if locale not in {"ru", "en"}:
                raise ValueError("locale must be ru or en")
            include_advisory = args.get("include_advisory", True)
            if not isinstance(include_advisory, bool):
                raise ValueError("include_advisory must be a boolean")
            manifest = build_run_manifest(report, request_id=report.request_id)
            return build_sarif_report(
                report,
                review_events=self._events(report_id),
                locale=locale,
                include_advisory=include_advisory,
                reproducibility_hash=manifest.reproducibility_hash,
            )

        if name == "run_information_takeoff":
            if self._run_takeoff is None:
                raise RuntimeError("information takeoff handler is not configured")
            raw_group_by = args.get("group_by")
            group_by = (
                [str(item) for item in raw_group_by] if isinstance(raw_group_by, list) else None
            )
            raw_props = args.get("tracked_properties")
            tracked = [str(item) for item in raw_props] if isinstance(raw_props, list) else None
            return self._run_takeoff(report, group_by, tracked).to_dict()

        raise ValueError(f"unsupported tool: {name!r}")


_MAX_HEADER_LINES = 32


def read_jsonrpc_message(stream: BinaryIO) -> tuple[dict[str, Any], bool] | None:
    """Read one JSON-RPC message supporting both Content-Length and NDJSON framing.

    Returns ``(message, framed)`` or ``None`` on clean EOF.
    """

    while True:
        line = stream.readline(_MAX_MESSAGE_BYTES + 1)
        if not line:
            return None
        if len(line) > _MAX_MESSAGE_BYTES:
            raise ValueError("JSON-RPC header/line exceeds size limit")
        stripped = line.strip()
        if not stripped:
            continue
        low = stripped.lower()
        if low.startswith((b"content-length:", b"content-type:")):
            headers: dict[bytes, bytes] = {}
            header_line: bytes = stripped
            for _ in range(_MAX_HEADER_LINES):
                if b":" in header_line:
                    key, val = header_line.split(b":", 1)
                    headers[key.strip().lower()] = val.strip()
                nxt = stream.readline(4096)
                if not nxt:
                    break
                if len(nxt) >= 4096 and not nxt.endswith(b"\n"):
                    raise ValueError("header line exceeds limit")
                if nxt in {b"\r\n", b"\n"}:
                    break
                header_line = nxt.strip()
            else:
                raise ValueError("too many JSON-RPC framing headers")
            if b"content-length" not in headers:
                raise ValueError("missing Content-Length header")
            content_length = int(headers[b"content-length"])
            if content_length < 0 or content_length > _MAX_MESSAGE_BYTES:
                raise ValueError(f"invalid Content-Length: {content_length}")
            body = stream.read(content_length)
            if len(body) != content_length:
                raise ValueError("truncated Content-Length JSON-RPC message")
            parsed = json.loads(body.decode("utf-8"))
            if not isinstance(parsed, dict):
                raise ValueError("JSON-RPC message must be an object")
            return (parsed, True)
        parsed = json.loads(stripped.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise ValueError("JSON-RPC message must be an object")
        return (parsed, False)


def write_jsonrpc_message(
    stream: BinaryIO,
    payload: Mapping[str, Any],
    *,
    framed: bool,
) -> None:
    """Write one JSON-RPC response using matching stdio framing."""

    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if framed:
        header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
        stream.write(header)
        stream.write(encoded)
    else:
        stream.write(encoded + b"\n")
    stream.flush()


__all__ = [
    "DEFAULT_MCP_PROTOCOL_VERSION",
    "MCP_TOOL_DEFINITIONS",
    "SERVER_NAME",
    "SERVER_VERSION",
    "SUPPORTED_MCP_PROTOCOL_VERSIONS",
    "ReadOnlyMcpDispatcher",
    "read_jsonrpc_message",
    "write_jsonrpc_message",
]
