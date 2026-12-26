"""OASIS SARIF 2.1.0 exporter for deterministic AeroBIM validation reports.

Maps findings and triaged spatial clashes to SARIF 2.1.0 so BIM models can be
checked in CI/CD pipelines (GitHub Code Scanning, GitLab, VS Code SARIF Viewer)
with stable fingerprints and IFC logical locations.

Verdict ownership (ADR-001): advisory findings are always emitted with
``level="note"`` and ``kind="informational"`` regardless of declared severity.
Exporting SARIF never alters ``summary.passed`` or ``summary.outcome``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any, Final

from aerobim.domain.advisory_origin import is_advisory_issue, resolve_issue_origin
from aerobim.domain.clash_triage import ClashTriageBand, triage_clash_results
from aerobim.domain.models import (
    Severity,
    ValidationIssue,
    ValidationReport,
)
from aerobim.domain.review_projection import (
    effective_text_for_issue,
    issue_is_rejected,
)

SARIF_VERSION: Final = "2.1.0"
SARIF_SCHEMA_URI: Final = "https://json.schemastore.org/sarif-2.1.0.json"
SARIF_TOOL_NAME: Final = "AeroBIM"
SARIF_INFO_URI: Final = "https://github.com/KonkovDV/AeroBIM"
_CLAIM_BOUNDARY: Final = (
    "SARIF 2.1.0 export reflects deterministic findings and advisory notes separately "
    "(ADR-001); it never writes summary.passed and does not assert customer accuracy"
)


def _sanitized_artifact_uri(raw: str | None) -> str:
    """Return a host-independent URI segment without absolute paths or traversal."""

    if not raw:
        return "package"
    text = raw.strip()
    if not text:
        return "package"
    if "\\" in text or (len(text) >= 2 and text[1] == ":"):
        name = PureWindowsPath(text).name
    else:
        name = PurePosixPath(text).name
    cleaned = name.strip()
    if not cleaned or cleaned in {".", ".."}:
        return "package"
    return cleaned


def _stable_hash(*parts: str) -> str:
    payload = json.dumps(parts, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _severity_to_sarif_level(severity: Severity, *, advisory: bool) -> tuple[str, str]:
    """Return ``(level, kind)`` honoring ADR-001 advisory downgrade."""

    if advisory:
        return ("note", "informational")
    if severity == Severity.ERROR:
        return ("error", "fail")
    if severity == Severity.WARNING:
        return ("warning", "fail")
    return ("note", "informational")


def _issue_sort_key(issue: ValidationIssue) -> tuple[str, str, str, str, str]:
    return (
        issue.rule_id or "",
        issue.finding_id or "",
        issue.element_guid or "",
        issue.target_ref or "",
        issue.message or "",
    )


def _artifact_uri_for_issue(issue: ValidationIssue, report: ValidationReport) -> str:
    if issue.problem_zone is not None and issue.problem_zone.sheet_id:
        return _sanitized_artifact_uri(issue.problem_zone.sheet_id)
    if report.ifc_path is not None:
        return _sanitized_artifact_uri(str(report.ifc_path))
    if issue.source_id:
        return _sanitized_artifact_uri(issue.source_id)
    return "package"


def _logical_locations_for_issue(issue: ValidationIssue) -> list[dict[str, str]]:
    locations: list[dict[str, str]] = []
    if issue.element_guid:
        locations.append(
            {
                "name": issue.element_guid,
                "fullyQualifiedName": (
                    f"{issue.ifc_entity}:{issue.element_guid}"
                    if issue.ifc_entity
                    else issue.element_guid
                ),
                "kind": "ifcElement",
            }
        )
    if issue.ifc_entity:
        locations.append({"name": issue.ifc_entity, "kind": "ifcClass"})
    if issue.storey_name:
        locations.append({"name": issue.storey_name, "kind": "ifcBuildingStorey"})
    if issue.grid_axis:
        locations.append({"name": issue.grid_axis, "kind": "ifcGridAxis"})
    if issue.target_ref:
        locations.append({"name": issue.target_ref, "kind": "targetRef"})
    if not locations:
        locations.append({"name": issue.rule_id or "package", "kind": "package"})
    return locations


def _problem_zone_dict(issue: ValidationIssue) -> dict[str, object] | None:
    zone = issue.problem_zone
    if zone is None:
        return None
    return {
        "sheet_id": _sanitized_artifact_uri(zone.sheet_id) if zone.sheet_id else None,
        "page_number": zone.page_number,
        "x": zone.x,
        "y": zone.y,
        "width": zone.width,
        "height": zone.height,
        "element_guid": zone.element_guid,
    }


def _clash_level(band: ClashTriageBand) -> str:
    if band in {ClashTriageBand.CRITICAL, ClashTriageBand.MAJOR}:
        return "error"
    if band == ClashTriageBand.MINOR:
        return "warning"
    return "note"


def build_sarif_report(
    report: ValidationReport,
    *,
    review_events: Sequence[Any] | None = None,
    tool_version: str = "0.1.0",
    locale: str = "ru",
    include_advisory: bool = True,
    reproducibility_hash: str | None = None,
) -> dict[str, Any]:
    """Build a canonical OASIS SARIF 2.1.0 dictionary from a ``ValidationReport``."""

    rules_by_id: dict[str, dict[str, Any]] = {}
    results: list[dict[str, Any]] = []
    model_uri = _sanitized_artifact_uri(str(report.ifc_path)) if report.ifc_path else "package"

    for issue in sorted(report.issues, key=_issue_sort_key):
        origin = resolve_issue_origin(issue)
        advisory = is_advisory_issue(issue)
        if advisory and not include_advisory:
            continue

        rule_id = (issue.rule_id or "").strip() or "AEROBIM-UNSPECIFIED"
        level, kind = _severity_to_sarif_level(issue.severity, advisory=advisory)

        if rule_id not in rules_by_id:
            rules_by_id[rule_id] = {
                "id": rule_id,
                "shortDescription": {"text": (issue.message or rule_id)[:240]},
                "defaultConfiguration": {"level": level},
                "properties": {
                    "category": issue.category.value,
                    "norm_source": issue.norm_source,
                    "norm_edition": issue.norm_edition,
                    "norm_clause": issue.norm_clause,
                    "approval_status": issue.approval_status,
                },
            }

        text = effective_text_for_issue(issue, review_events)
        artifact_uri = _artifact_uri_for_issue(issue, report)
        primary_hash = _stable_hash(
            rule_id,
            origin,
            issue.category.value,
            issue.element_guid or "",
            issue.target_ref or "",
            issue.property_set or "",
            issue.property_name or "",
        )
        finding_fingerprint = issue.finding_id or primary_hash
        result_entry: dict[str, Any] = {
            "ruleId": rule_id,
            "kind": kind,
            "level": level,
            "message": {"text": text or rule_id},
            "partialFingerprints": {
                "aerobimFindingId/v1": finding_fingerprint,
                "primaryLocationLineHash": primary_hash,
            },
            "locations": [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": artifact_uri},
                    },
                    "logicalLocations": _logical_locations_for_issue(issue),
                }
            ],
            "properties": {
                "origin": origin,
                "category": issue.category.value,
                "finding_id": issue.finding_id,
                "evidence_refs": list(issue.evidence_refs),
                "expected_value": issue.expected_value,
                "observed_value": issue.observed_value,
                "unit": issue.unit,
                "property_set": issue.property_set,
                "property_name": issue.property_name,
                "norm_source": issue.norm_source,
                "norm_edition": issue.norm_edition,
                "norm_clause": issue.norm_clause,
                "problem_zone": _problem_zone_dict(issue),
                "writes_summary_passed": False,
            },
        }
        if issue_is_rejected(issue, review_events):
            result_entry["suppressions"] = [
                {
                    "kind": "inSource",
                    "status": "accepted",
                    "justification": "Rejected during expert HITL review",
                }
            ]
        results.append(result_entry)

    for item in triage_clash_results(report.clash_results).items:
        clash = item.clash
        rule_id = f"AEROBIM-CLASH-{clash.clash_type.strip().upper() or 'GENERIC'}"
        level = _clash_level(item.band)
        if rule_id not in rules_by_id:
            rules_by_id[rule_id] = {
                "id": rule_id,
                "shortDescription": {"text": f"Spatial clash ({clash.clash_type})"},
                "defaultConfiguration": {"level": level},
                "properties": {
                    "category": "spatial",
                    "norm_source": None,
                    "norm_edition": None,
                    "norm_clause": None,
                    "approval_status": None,
                },
            }
        pair_a, pair_b = item.pair_key
        clash_hash = _stable_hash("clash", pair_a, pair_b, clash.clash_type)
        results.append(
            {
                "ruleId": rule_id,
                "kind": "fail" if level != "note" else "informational",
                "level": level,
                "message": {
                    "text": (
                        f"{clash.description} (distance={clash.distance:.6f} m; "
                        f"band={item.band.value}; rank={item.rank})"
                    )
                },
                "partialFingerprints": {
                    "aerobimFindingId/v1": clash_hash,
                    "primaryLocationLineHash": clash_hash,
                },
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": model_uri},
                        },
                        "logicalLocations": [
                            {
                                "name": clash.element_a_guid,
                                "kind": "ifcElement",
                            }
                        ],
                    }
                ],
                "relatedLocations": [
                    {
                        "id": 1,
                        "message": {"text": f"Clashing element {clash.element_b_guid}"},
                        "physicalLocation": {
                            "artifactLocation": {"uri": model_uri},
                        },
                        "logicalLocations": [
                            {
                                "name": clash.element_b_guid,
                                "kind": "ifcElement",
                            }
                        ],
                    }
                ],
                "properties": {
                    "origin": "deterministic",
                    "category": "spatial",
                    "triage_band": item.band.value,
                    "triage_rank": item.rank,
                    "triage_rationale": item.rationale,
                    "duplicates_merged": item.duplicates_merged,
                    "distance_m": round(clash.distance, 6),
                    "writes_summary_passed": False,
                },
            }
        )

    outcome = report.summary.outcome
    run: dict[str, Any] = {
        "tool": {
            "driver": {
                "name": SARIF_TOOL_NAME,
                "version": tool_version,
                "informationUri": SARIF_INFO_URI,
                "rules": [rules_by_id[key] for key in sorted(rules_by_id)],
            }
        },
        "invocations": [
            {
                "executionSuccessful": True,
                "endTimeUtc": report.created_at,
                "properties": {
                    "report_id": report.report_id,
                    "revision": report.revision,
                    "summary_passed": bool(report.summary.passed),
                    "summary_outcome": outcome.value if outcome is not None else None,
                    "reproducibility_hash": reproducibility_hash,
                    "export_locale": locale,
                    "include_advisory": include_advisory,
                    "writes_summary_passed": False,
                    "claim_boundary": _CLAIM_BOUNDARY,
                },
            }
        ],
        "results": results,
    }
    return {
        "$schema": SARIF_SCHEMA_URI,
        "version": SARIF_VERSION,
        "runs": [run],
    }


def render_sarif_json(
    report: ValidationReport,
    *,
    review_events: Sequence[Any] | None = None,
    tool_version: str = "0.1.0",
    locale: str = "ru",
    include_advisory: bool = True,
    reproducibility_hash: str | None = None,
) -> str:
    """Serialize a SARIF 2.1.0 document as canonical UTF-8 JSON with trailing LF."""

    payload = build_sarif_report(
        report,
        review_events=review_events,
        tool_version=tool_version,
        locale=locale,
        include_advisory=include_advisory,
        reproducibility_hash=reproducibility_hash,
    )
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


__all__ = [
    "SARIF_INFO_URI",
    "SARIF_SCHEMA_URI",
    "SARIF_TOOL_NAME",
    "SARIF_VERSION",
    "build_sarif_report",
    "render_sarif_json",
]
