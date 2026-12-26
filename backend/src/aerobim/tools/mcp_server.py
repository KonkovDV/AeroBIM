"""Stdio entrypoint for AeroBIM's verdict-isolated, read-only MCP server."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from aerobim.core.config.settings import Settings
from aerobim.core.di.tokens import Tokens
from aerobim.domain.information_takeoff import InformationTakeoffResult
from aerobim.domain.mcp_protocol import (
    ReadOnlyMcpDispatcher,
    read_jsonrpc_message,
    write_jsonrpc_message,
)
from aerobim.domain.models import ValidationReport
from aerobim.infrastructure.di.bootstrap import bootstrap_container
from aerobim.tools.export_information_takeoff import run_ifc_information_takeoff


def _build_dispatcher(
    *,
    storage_dir: Path | None = None,
    tenant_id: str | None = None,
    allow_ifc_dir: Path | None = None,
) -> ReadOnlyMcpDispatcher:
    settings = Settings.from_env()
    if storage_dir is not None:
        settings = replace(settings, storage_dir=storage_dir.resolve())
    container = bootstrap_container(settings)
    report_store = container.resolve(Tokens.AUDIT_REPORT_STORE)
    review_store = (
        container.resolve(Tokens.REVIEW_EVENT_STORE)
        if container.is_registered(Tokens.REVIEW_EVENT_STORE)
        else None
    )
    allowed_roots = [settings.storage_dir.resolve()]
    if allow_ifc_dir is not None:
        allowed_roots.append(allow_ifc_dir.resolve())

    def _run_takeoff(
        report: ValidationReport,
        group_by: Sequence[str] | None,
        tracked_properties: Sequence[str] | None,
    ) -> InformationTakeoffResult:
        from aerobim.core.security.path_jail import (
            assert_path_under_tenant_prefix,
            reject_symlinks,
        )

        if report.ifc_path is None:
            raise FileNotFoundError("report has no associated IFC model path")
        resolved = report.ifc_path.resolve()
        matched_root = next((root for root in allowed_roots if _is_within(resolved, root)), None)
        if matched_root is None:
            raise PermissionError("report IFC path is outside allowed MCP directories")
        reject_symlinks(report.ifc_path, base=matched_root)
        if tenant_id and _is_within(resolved, settings.storage_dir.resolve()):
            assert_path_under_tenant_prefix(
                resolved,
                base=settings.storage_dir.resolve(),
                tenant_id=tenant_id,
            )
        if resolved.stat().st_size > settings.max_ifc_bytes:
            raise ValueError(f"IFC exceeds configured limit ({settings.max_ifc_bytes} bytes)")
        return run_ifc_information_takeoff(
            resolved,
            group_by=group_by,
            tracked_properties=tracked_properties,
        )

    return ReadOnlyMcpDispatcher(
        list_reports=report_store.list_reports,
        load_report=report_store.get,
        load_review_events=(review_store.list_for_report if review_store is not None else None),
        run_takeoff=_run_takeoff,
        bound_tenant_id=tenant_id,
        enforce_object_acl=settings.enforce_object_acl,
    )


def _is_within(candidate: Path, root: Path) -> bool:
    try:
        candidate.relative_to(root)
        return True
    except ValueError:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage-dir", type=Path, default=None, help="Storage directory override")
    parser.add_argument("--tenant-id", default=None, help="Bind MCP session to a single tenant")
    parser.add_argument(
        "--allow-ifc-dir",
        type=Path,
        default=None,
        help="Additional directory allowed for read-only IFC takeoff",
    )
    args = parser.parse_args(argv)
    dispatcher = _build_dispatcher(
        storage_dir=args.storage_dir,
        tenant_id=args.tenant_id,
        allow_ifc_dir=args.allow_ifc_dir,
    )
    in_stream = sys.stdin.buffer
    out_stream = sys.stdout.buffer
    while True:
        try:
            incoming = read_jsonrpc_message(in_stream)
        except Exception as exc:
            write_jsonrpc_message(
                out_stream,
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"parse error: {exc}"},
                },
                framed=False,
            )
            continue
        if incoming is None:
            return 0
        message, framed = incoming
        response = dispatcher.handle_message(message)
        if response is not None:
            write_jsonrpc_message(out_stream, response, framed=framed)


if __name__ == "__main__":
    raise SystemExit(main())
