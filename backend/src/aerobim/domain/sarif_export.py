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
from collections.abc import Callable, Sequence
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any, Final
from urllib.parse import quote

from aerobim.domain.advisory_origin import is_advisory_issue, resolve_issue_origin
from aerobim.domain.clash_triage import ClashTriageBand, triage_clash_results
from aerobim.domain.ifc_globalid import is_valid_ifc_global_id
from aerobim.domain.models import (
    Severity,
    ValidationIssue,
    ValidationReport,
)
from aerobim.domain.package_outcome import PackageOutcome
from aerobim.domain.review_projection import (
    effective_text_for_issue,
    issue_is_rejected,
    project_issue_review,
)

SARIF_VERSION: Final = "2.1.0"
SARIF_SCHEMA_URI: Final = "https://json.schemastore.org/sarif-2.1.0.json"
SARIF_TOOL_NAME: Final = "AeroBIM"
SARIF_INFO_URI: Final = "https://github.com/KonkovDV/AeroBIM"
_DOCUMENT_SUFFIXES: Final = frozenset(
    {".docx", ".xlsx", ".xlsm", ".csv", ".txt", ".md", ".pdf", ".ids", ".pptx", ".odt", ".ods"}
)
_CLAIM_BOUNDARY: Final = (
    "SARIF 2.1.0 export reflects deterministic findings and advisory notes separately "
    "(ADR-001); it never writes summary.passed and does not assert customer accuracy"
)


def _sanitized_artifact_uri(raw: str | None) -> str:
    """Return a host-independent, unencoded filename segment without traversal."""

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


def _encode_artifact_uri(raw: str | None) -> str:
    """RFC 3986 percent-encoded host-independent artifact URI."""

    return quote(_sanitized_artifact_uri(raw), safe="-._~")


def _stable_hash(*parts: str) -> str:
    payload = json.dumps(parts, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _severity_to_sarif_level(severity: Severity, *, advisory: bool) -> tuple[str, str]:
    """Return ``(level, kind)`` honoring ADR-001 advisory downgrade and SARIF §3.27.10."""

    if advisory:
        return ("none", "informational")
    if severity == Severity.ERROR:
        return ("error", "fail")
    if severity == Severity.WARNING:
        return ("warning", "fail")
    return ("none", "informational")


def _issue_sort_key(issue: ValidationIssue) -> tuple[str, str, str, str, str, str]:
    return (
        issue.rule_id or "",
        issue.source_id or "",
        issue.finding_id or "",
        issue.element_guid or "",
        issue.target_ref or "",
        issue.message or "",
    )


def _is_document_source(source_id: str | None) -> bool:
    if not source_id:
        return False
    name = _sanitized_artifact_uri(source_id).lower()
    return PurePosixPath(name).suffix in _DOCUMENT_SUFFIXES


def _artifact_uri_for_issue(issue: ValidationIssue, report: ValidationReport) -> str:
    if issue.problem_zone is not None and issue.problem_zone.sheet_id:
        sheet = issue.problem_zone.sheet_id.strip()
        return _encode_artifact_uri(sheet)
    if _is_document_source(issue.source_id):
        return _encode_artifact_uri(issue.source_id)
    if report.ifc_path is not None:
        return _encode_artifact_uri(str(report.ifc_path))
    if issue.source_id:
        return _encode_artifact_uri(issue.source_id)
    return "package"


def _related_locations_for_issue(
    issue: ValidationIssue,
    *,
    primary_uri: str,
    model_uri: str,
) -> list[dict[str, Any]]:
    related: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    next_id = 1
    if issue.element_guid and primary_uri != model_uri and model_uri != "package":
        related.append(
            {
                "id": next_id,
                "message": {"text": f"IFC element {issue.element_guid}"},
                "physicalLocation": {"artifactLocation": {"uri": model_uri}},
                "logicalLocations": [{"name": issue.element_guid, "kind": "ifcElement"}],
            }
        )
        seen_pairs.add((model_uri, issue.element_guid))
        next_id += 1
    for ref in issue.evidence_refs or ():
        if not isinstance(ref, str):
            continue
        if ref.startswith("ifc:guid:"):
            guid = ref.removeprefix("ifc:guid:").strip()
            if (
                guid
                and is_valid_ifc_global_id(guid)
                and guid != issue.element_guid
                and (model_uri, guid) not in seen_pairs
            ):
                related.append(
                    {
                        "id": next_id,
                        "message": {"text": f"Related IFC element {guid}"},
                        "physicalLocation": {"artifactLocation": {"uri": model_uri}},
                        "logicalLocations": [{"name": guid, "kind": "ifcElement"}],
                    }
                )
                seen_pairs.add((model_uri, guid))
                next_id += 1
        elif ref.startswith("document:"):
            doc_part, _hash, anchor = ref.removeprefix("document:").partition("#")
            doc_uri = _encode_artifact_uri(doc_part)
            if doc_uri != primary_uri and (doc_uri, anchor) not in seen_pairs:
                doc_msg = f"Document reference {doc_part}" + (f" ({anchor})" if anchor else "")
                related.append(
                    {
                        "id": next_id,
                        "message": {"text": doc_msg},
                        "physicalLocation": {"artifactLocation": {"uri": doc_uri}},
                    }
                )
                seen_pairs.add((doc_uri, anchor))
                next_id += 1
    return related


def _short_rule_description(rule_id: str, issue: ValidationIssue) -> str:
    if issue.category.value:
        return f"{rule_id} ({issue.category.value})"
    return rule_id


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
    text_translator: Callable[[ValidationIssue], str | None] | None = None,
) -> dict[str, Any]:
    """Build a canonical OASIS SARIF 2.1.0 dictionary from a ``ValidationReport``."""

    rules_by_id: dict[str, dict[str, Any]] = {}
    rule_indices: dict[str, int] = {}
    artifact_uris: list[str] = []
    seen_artifacts: set[str] = set()
    results: list[dict[str, Any]] = []
    model_uri = _encode_artifact_uri(str(report.ifc_path)) if report.ifc_path else "package"
    if model_uri != "package":
        artifact_uris.append(model_uri)
        seen_artifacts.add(model_uri)

    def _register_artifact(uri: str) -> None:
        if uri and uri not in seen_artifacts:
            seen_artifacts.add(uri)
            artifact_uris.append(uri)

    def _register_rule(rule_id: str, entry: dict[str, Any]) -> int:
        if rule_id not in rules_by_id:
            rule_indices[rule_id] = len(rules_by_id)
            rules_by_id[rule_id] = entry
        return rule_indices[rule_id]

    for issue in sorted(report.issues, key=_issue_sort_key):
        origin = resolve_issue_origin(issue)
        advisory = is_advisory_issue(issue)
        if advisory and not include_advisory:
            continue

        rule_id = (issue.rule_id or "").strip() or "AEROBIM-UNSPECIFIED"
        level, kind = _severity_to_sarif_level(issue.severity, advisory=advisory)
        default_level = "note" if level == "none" else level

        rule_index = _register_rule(
            rule_id,
            {
                "id": rule_id,
                "shortDescription": {"text": _short_rule_description(rule_id, issue)},
                "defaultConfiguration": {"level": default_level},
                "properties": {
                    "category": issue.category.value,
                    "norm_source": issue.norm_source,
                    "norm_edition": issue.norm_edition,
                    "norm_clause": issue.norm_clause,
                    "approval_status": issue.approval_status,
                },
            },
        )

        text = effective_text_for_issue(issue, review_events)
        review_overlay = (
            project_issue_review(
                finding_id=issue.finding_id,
                rule_id=issue.rule_id,
                machine_text=issue.remark.body if issue.remark is not None else issue.message,
                events=review_events,
            )
            if review_events
            else {}
        )
        review_state = str(review_overlay.get("state") or "").strip().lower()
        if text_translator is not None and review_state not in {
            "accepted",
            "rejected",
            "edited",
            "waived",
        }:
            translated = text_translator(issue)
            if translated:
                text = translated
        artifact_uri = _artifact_uri_for_issue(issue, report)
        _register_artifact(artifact_uri)
        related_locations = _related_locations_for_issue(
            issue,
            primary_uri=artifact_uri,
            model_uri=model_uri,
        )
        for rel in related_locations:
            rel_uri = rel["physicalLocation"]["artifactLocation"]["uri"]
            _register_artifact(str(rel_uri))
        zone_dict = _problem_zone_dict(issue)
        zone_sig = json.dumps(zone_dict, sort_keys=True, ensure_ascii=False) if zone_dict else ""
        first_ref = str(issue.evidence_refs[0]) if issue.evidence_refs else ""
        primary_hash = _stable_hash(
            rule_id,
            origin,
            issue.category.value,
            issue.source_id or "",
            artifact_uri,
            issue.element_guid or "",
            issue.target_ref or "",
            issue.property_set or "",
            issue.property_name or "",
            issue.expected_value or "",
            issue.observed_value or "",
            zone_sig,
            first_ref,
        )
        finding_fingerprint = issue.finding_id or primary_hash
        result_entry: dict[str, Any] = {
            "ruleId": rule_id,
            "ruleIndex": rule_index,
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
                "source_id": _sanitized_artifact_uri(issue.source_id) if issue.source_id else None,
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
                "problem_zone": zone_dict,
                "writes_summary_passed": False,
            },
        }
        if related_locations:
            result_entry["relatedLocations"] = related_locations
        if issue_is_rejected(issue, review_events):
            result_entry["suppressions"] = [
                {
                    "kind": "external",
                    "status": "accepted",
                    "justification": "Rejected during expert HITL review",
                }
            ]
        elif review_state == "waived":
            result_entry["suppressions"] = [
                {
                    "kind": "external",
                    "status": "accepted",
                    "justification": "Waived during expert HITL review",
                }
            ]
        results.append(result_entry)

    for item in triage_clash_results(report.clash_results).items:
        clash = item.clash
        rule_id = f"AEROBIM-CLASH-{clash.clash_type.strip().upper() or 'GENERIC'}"
        raw_level = _clash_level(item.band)
        kind = "fail" if raw_level != "note" else "informational"
        level = "none" if kind != "fail" else raw_level
        rule_index = _register_rule(
            rule_id,
            {
                "id": rule_id,
                "shortDescription": {"text": f"Spatial clash ({clash.clash_type})"},
                "defaultConfiguration": {"level": raw_level},
                "properties": {
                    "category": "spatial",
                    "norm_source": None,
                    "norm_edition": None,
                    "norm_clause": None,
                    "approval_status": None,
                },
            },
        )
        pair_a, pair_b = item.pair_key
        clash_hash = _stable_hash("clash", pair_a, pair_b, clash.clash_type)
        results.append(
            {
                "ruleId": rule_id,
                "ruleIndex": rule_index,
                "kind": kind,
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
    execution_successful = outcome is not PackageOutcome.BLOCKED
    notifications: list[dict[str, Any]] = []
    caps = getattr(report, "capabilities", None)
    if caps is not None:
        for field_name, cap in vars(caps).items():
            cap_status = getattr(getattr(cap, "status", None), "value", None)
            if cap_status in {"failed", "missing"}:
                notifications.append(
                    {
                        "level": "error" if cap_status == "failed" else "warning",
                        "message": {
                            "text": (
                                f"Capability '{field_name}' is {cap_status}: "
                                f"{getattr(cap, 'reason', None) or 'no reason recorded'}"
                            )
                        },
                    }
                )
    ordered_rules = [
        rule for _idx, rule in sorted(((idx, rules_by_id[k]) for k, idx in rule_indices.items()))
    ]
    invocation: dict[str, Any] = {
        "executionSuccessful": execution_successful,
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
    if notifications:
        invocation["toolExecutionNotifications"] = notifications
    run: dict[str, Any] = {
        "tool": {
            "driver": {
                "name": SARIF_TOOL_NAME,
                "version": tool_version,
                "informationUri": SARIF_INFO_URI,
                "rules": ordered_rules,
            }
        },
        "artifacts": [{"location": {"uri": uri}} for uri in artifact_uris],
        "invocations": [invocation],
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
    text_translator: Callable[[ValidationIssue], str | None] | None = None,
) -> str:
    """Serialize a SARIF 2.1.0 document as canonical UTF-8 JSON with trailing LF."""

    payload = build_sarif_report(
        report,
        review_events=review_events,
        tool_version=tool_version,
        locale=locale,
        include_advisory=include_advisory,
        reproducibility_hash=reproducibility_hash,
        text_translator=text_translator,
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
