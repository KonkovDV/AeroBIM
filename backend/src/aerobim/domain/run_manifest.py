"""Run manifest and reproducibility hash for package analyze (pilot DoD).

Claim boundary: fixture hashes prove deterministic Shared-gate stability, not
customer accuracy, SLA, or CDE import.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from aerobim.domain.advisory_origin import is_advisory_issue
from aerobim.domain.architecture import DEFAULT_PACKAGE_STAGE_BUDGET, Contour, StageBudget
from aerobim.domain.package_outcome import PackageOutcome


class _ReportLike(Protocol):
    @property
    def summary(self) -> Any: ...

    @property
    def issues(self) -> Sequence[Any]: ...

    @property
    def capabilities(self) -> Any | None: ...


# Mirror of application capability_policy._PASS_BLOCKING_FAILED_FIELDS: every
# pass-blocking capability must be part of the reproducibility binding. Kept as
# a literal because domain must not import application; the sync (and the
# existence of every name on ReportCapabilities) is enforced by
# tests/test_run_manifest_capability_digest.py. RT-EI-04 removed the phantom
# names quantity_consistency/load_evidence that getattr() silently dropped.
_CAPABILITY_FIELDS = (
    "clash",
    "ids",
    "ifc_validation",
    "unit_scale",
    "raster",
    "ifc_schema",
    "norm_rule_packs",
    "section_pairing",
    "calculation_match",
    "dwg_dxf",
    "mep_system_clash",
    "quantity",
    "extraction_integrity",
    "qualified_signature",
    "package_completeness",
    "office_ingest",
)


RUN_MANIFEST_SCHEMA_VERSION = "1.1.0"
# Marks a capability table, or one field of it, that the report does not have.
# A missing table and a table with every field missing used to digest the same.
CAPABILITY_ABSENT = "absent"
CAPABILITY_TABLE_KEY = "capabilities"


def _canonical_source_id(raw: object) -> str:
    """Return host-independent logical source id for cross-OS reproducibility."""

    text = str(raw or "").strip()
    if not text:
        return ""
    if "\\" in text or "/" in text:
        from pathlib import PurePosixPath, PureWindowsPath

        name = (
            PureWindowsPath(text).name
            if "\\" in text or (len(text) >= 2 and text[1] == ":")
            else PurePosixPath(text).name
        )
        return name.strip() or text
    return text


def engine_signature(report: _ReportLike) -> tuple[tuple[str, ...], ...]:
    """Deterministic findings only: what failed, where, and how it reads.

    The element GUID and the property address say which element failed. Without
    them, a finding that moved from one wall to another kept the hash (RTA-06).
    """

    rows: list[tuple[str, ...]] = []
    for issue in report.issues:
        if is_advisory_issue(issue):
            continue
        category = getattr(issue, "category", "")
        category_value = category.value if hasattr(category, "value") else str(category)
        severity = getattr(issue, "severity", "")
        severity_value = severity.value if hasattr(severity, "value") else str(severity)
        rows.append(
            (
                str(getattr(issue, "rule_id", "") or ""),
                severity_value,
                category_value,
                _canonical_source_id(getattr(issue, "source_id", "")),
                str(getattr(issue, "target_ref", "") or ""),
                str(getattr(issue, "element_guid", "") or ""),
                str(getattr(issue, "property_set", "") or ""),
                str(getattr(issue, "property_name", "") or ""),
                str(getattr(issue, "message", "") or ""),
            )
        )
    return tuple(sorted(rows))


def capability_digest(report: _ReportLike) -> dict[str, str]:
    """Status of every pass-blocking capability, with absence spelled out."""

    caps = report.capabilities
    if caps is None:
        return {CAPABILITY_TABLE_KEY: CAPABILITY_ABSENT}
    digest: dict[str, str] = {}
    for name in _CAPABILITY_FIELDS:
        field = getattr(caps, name, None)
        if field is None:
            digest[name] = CAPABILITY_ABSENT
            continue
        status = getattr(field, "status", field)
        digest[name] = status.value if hasattr(status, "value") else str(status)
    return digest


def _canonical_json(payload: Mapping[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )


def compute_reproducibility_hash(
    *,
    passed: bool,
    outcome: PackageOutcome | str | None,
    engine: Sequence[tuple[str, ...]],
    capabilities: Mapping[str, str],
    package_sha256: str | None = None,
    rules_sha256: str | None = None,
    config_sha256: str | None = None,
    code_version: str | None = None,
    sources_sha256: str | None = None,
) -> str:
    """Stable digest over deterministic report inputs (excludes report_id / timestamps)."""

    outcome_value = outcome.value if isinstance(outcome, PackageOutcome) else str(outcome or "")
    payload: dict[str, Any] = {
        "passed": bool(passed),
        "outcome": outcome_value,
        "engine": list(engine),
        "capabilities": dict(sorted(capabilities.items())),
    }
    inputs: dict[str, str] = {}
    if package_sha256:
        inputs["package_sha256"] = package_sha256
    if rules_sha256:
        inputs["rules_sha256"] = rules_sha256
    if config_sha256:
        inputs["config_sha256"] = config_sha256
    if code_version:
        inputs["code_version"] = code_version
    if sources_sha256:
        inputs["sources_sha256"] = sources_sha256
    if inputs:
        payload["inputs"] = inputs
    return hashlib.sha256(_canonical_json(payload)).hexdigest()


def compute_report_reproducibility_hash(
    report: _ReportLike,
    *,
    package_sha256: str | None = None,
    rules_sha256: str | None = None,
    config_sha256: str | None = None,
    code_version: str | None = None,
    sources_sha256: str | None = None,
) -> str:
    summary = report.summary
    outcome = getattr(summary, "outcome", None)
    return compute_reproducibility_hash(
        passed=bool(getattr(summary, "passed", False)),
        outcome=outcome,
        engine=engine_signature(report),
        capabilities=capability_digest(report),
        package_sha256=package_sha256,
        rules_sha256=rules_sha256,
        config_sha256=config_sha256,
        code_version=code_version,
        sources_sha256=sources_sha256,
    )


@dataclass(frozen=True)
class RunManifest:
    """Immutable analyze-run manifest for evidence bundles and pilot audit."""

    schema_version: str
    request_id: str
    pack_id: str | None
    reproducibility_hash: str
    passed: bool
    outcome: str
    engine_finding_count: int
    capability_digest: dict[str, str]
    stage_budget: dict[str, float]
    contours: tuple[str, ...]
    package_sha256: str | None = None
    rules_sha256: str | None = None
    config_sha256: str | None = None
    code_version: str | None = None
    claim_boundary: str = "fixture-only; not customer accuracy"
    sources_sha256: str | None = None
    """Digest of the whole source chain (IFC, IDS, drawings, specs), not one file."""

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "request_id": self.request_id,
            "pack_id": self.pack_id,
            "reproducibility_hash": self.reproducibility_hash,
            "passed": self.passed,
            "outcome": self.outcome,
            "engine_finding_count": self.engine_finding_count,
            "capability_digest": self.capability_digest,
            "stage_budget": self.stage_budget,
            "contours": list(self.contours),
            "package_sha256": self.package_sha256,
            "rules_sha256": self.rules_sha256,
            "config_sha256": self.config_sha256,
            "code_version": self.code_version,
            "sources_sha256": self.sources_sha256,
            "claim_boundary": self.claim_boundary,
        }


def build_run_manifest(
    report: _ReportLike,
    *,
    request_id: str,
    pack_id: str | None = None,
    package_sha256: str | None = None,
    rules_sha256: str | None = None,
    config_sha256: str | None = None,
    code_version: str | None = None,
    stage_budget: StageBudget | None = None,
    sources_sha256: str | None = None,
) -> RunManifest:
    budget = stage_budget or DEFAULT_PACKAGE_STAGE_BUDGET
    summary = report.summary
    outcome = getattr(summary, "outcome", None)
    if isinstance(outcome, PackageOutcome):
        outcome_value = outcome.value
    elif outcome is not None and hasattr(outcome, "value"):
        outcome_value = str(outcome.value)
    else:
        outcome_value = str(outcome or "")
    engine = engine_signature(report)
    caps = capability_digest(report)
    return RunManifest(
        schema_version=RUN_MANIFEST_SCHEMA_VERSION,
        request_id=request_id,
        pack_id=pack_id,
        reproducibility_hash=compute_report_reproducibility_hash(
            report,
            package_sha256=package_sha256,
            rules_sha256=rules_sha256,
            config_sha256=config_sha256,
            code_version=code_version,
            sources_sha256=sources_sha256,
        ),
        passed=bool(getattr(summary, "passed", False)),
        outcome=outcome_value,
        engine_finding_count=len(engine),
        capability_digest=caps,
        stage_budget=budget.as_dict(),
        contours=tuple(contour.value for contour in Contour),
        package_sha256=package_sha256,
        rules_sha256=rules_sha256,
        config_sha256=config_sha256,
        code_version=code_version,
        sources_sha256=sources_sha256,
    )


__all__ = [
    "CAPABILITY_ABSENT",
    "CAPABILITY_TABLE_KEY",
    "RUN_MANIFEST_SCHEMA_VERSION",
    "RunManifest",
    "build_run_manifest",
    "capability_digest",
    "compute_report_reproducibility_hash",
    "compute_reproducibility_hash",
    "engine_signature",
]
