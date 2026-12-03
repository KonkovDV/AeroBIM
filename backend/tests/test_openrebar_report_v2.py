"""X-01: OpenRebar report v2 is accepted and its review flags reach the outcome.

The rule, stated here apart from the verifier and the policy:

- contracts v1 and v2 are accepted; anything else is OPENREBAR-CONTRACT;
- a v2 report always asks for the responsible engineer, because the v2 contract
  fixes ``requiresEngineerReview`` at true; any report that says true asks too;
- a v2 report is partial unless ``partialResult`` is literally false; a report
  of another contract is partial only when the field is literally true;
- either finding makes the package REVIEW_REQUIRED at best; under enforced
  provenance a partial result is an error, a review request never is.
"""

from __future__ import annotations

import itertools
import json
import tempfile
from pathlib import Path

import pytest

from aerobim.application.services.ids_compliance_runner import (
    IdsComplianceRunner,
    openrebar_requires_review,
)
from aerobim.application.use_cases.analyze_project_package import AnalyzeProjectPackageUseCase
from aerobim.domain.models import (
    ParsedRequirement,
    RequirementSource,
    Severity,
    ValidationIssue,
    ValidationReport,
    ValidationRequest,
)
from aerobim.domain.package_outcome import PackageOutcome
from aerobim.infrastructure.adapters.openrebar_evidence_verifier import (
    OpenRebarEvidenceVerifier,
    build_openrebar_provenance_digest,
)
from aerobim.infrastructure.adapters.template_remark_generator import TemplateRemarkGenerator

_SRC = Path(__file__).resolve().parents[1] / "src" / "aerobim"

V1 = "OpenRebar.reinforcement.report.v1"
V2 = "OpenRebar.reinforcement.report.v2"
_ABSENT = object()

CONTRACTS: tuple[object, ...] = (V1, V2, "OpenRebar.reinforcement.report.v3", "", _ABSENT)
FLAG_VALUES: tuple[object, ...] = (_ABSENT, True, False, "true", "false", None, 1)

_PROJECT = "Residential Tower Alpha"


def _payload(contract: object, review: object, partial: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "schemaVersion": "2.1.0",
        "generatedAtUtc": "2026-12-03T00:00:00Z",
        "metadata": {"projectCode": _PROJECT, "slabId": "SLAB-03"},
        "normativeProfile": {"profileId": "ru.sp63.2018"},
        "analysisProvenance": {
            "optimization": {
                "masterProblemStrategy": "restricted-master-lp-highs",
                "anyFallbackMasterSolverUsed": False,
            }
        },
        "isolineFileName": "floor-03.dxf",
        "isolineFileFormat": "dxf",
        "summary": {"totalWastePercent": 1.5},
    }
    for key, value in (
        ("contractId", contract),
        ("requiresEngineerReview", review),
        ("partialResult", partial),
    ):
        if value is not _ABSENT:
            payload[key] = value
    return payload


def _expected_rules(contract: object, review: object, partial: object) -> set[str]:
    expected: set[str] = set()
    if contract not in (V1, V2):
        expected.add("OPENREBAR-CONTRACT")
    if contract == V2 or review is True:
        expected.add("OPENREBAR-ENGINEER-REVIEW")
    if (contract == V2 and partial is not False) or (contract != V2 and partial is True):
        expected.add("OPENREBAR-PARTIAL-RESULT")
    return expected


def _verify(payload: dict[str, object]) -> list[ValidationIssue]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "openrebar.result.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return OpenRebarEvidenceVerifier().verify(
            ValidationRequest(
                request_id="x01",
                ifc_path=None,
                requirement_source=RequirementSource(text=""),
                project_name=_PROJECT,
                reinforcement_report_path=path,
                reinforcement_source_digest=build_openrebar_provenance_digest(payload),
            )
        )


_GRID = list(itertools.product(CONTRACTS, FLAG_VALUES, FLAG_VALUES))
_RULES_UNDER_TEST = {"OPENREBAR-CONTRACT", "OPENREBAR-ENGINEER-REVIEW", "OPENREBAR-PARTIAL-RESULT"}


def test_verifier_agrees_with_the_rule_on_the_whole_grid() -> None:
    disagreements = []
    for contract, review, partial in _GRID:
        issues = _verify(_payload(contract, review, partial))
        got = {issue.rule_id for issue in issues} & _RULES_UNDER_TEST
        if got != _expected_rules(contract, review, partial):
            disagreements.append((contract, review, partial, sorted(got)))
    assert disagreements == []


def test_review_is_required_exactly_when_a_flag_finding_is_present() -> None:
    for contract, review, partial in _GRID:
        expected = bool(
            _expected_rules(contract, review, partial)
            & {"OPENREBAR-ENGINEER-REVIEW", "OPENREBAR-PARTIAL-RESULT"}
        )
        issues = _verify(_payload(contract, review, partial))
        assert openrebar_requires_review(issues) is expected, (contract, review, partial)


def test_observed_value_keeps_the_json_spelling() -> None:
    issues = {issue.rule_id: issue for issue in _verify(_payload(V2, "true", _ABSENT))}
    assert issues["OPENREBAR-ENGINEER-REVIEW"].observed_value == '"true"'
    assert issues["OPENREBAR-PARTIAL-RESULT"].observed_value == "<missing>"
    issues = {issue.rule_id: issue for issue in _verify(_payload(V2, True, True))}
    assert issues["OPENREBAR-ENGINEER-REVIEW"].observed_value == "true"
    assert issues["OPENREBAR-PARTIAL-RESULT"].observed_value == "true"


def test_a_clean_v1_report_gains_no_finding() -> None:
    assert _verify(_payload(V1, _ABSENT, _ABSENT)) == []


@pytest.mark.parametrize("mode", ["advisory", "enforced"])
def test_enforced_mode_escalates_a_partial_result_never_a_review_request(mode: str) -> None:
    issues = _verify(_payload(V2, True, True))
    runner = IdsComplianceRunner(
        ids_validator=None,
        ids_document_auditor=None,
        ifc_schema_validator=None,
        bsi_validation_service=None,
        section_diff_analyzer=None,
        require_bsi_schema=False,
    )
    severities = {
        issue.rule_id: issue.severity
        for issue in runner.apply_openrebar_provenance_policy(issues, mode)
    }
    assert severities["OPENREBAR-ENGINEER-REVIEW"] is Severity.WARNING
    partial = Severity.ERROR if mode == "enforced" else Severity.WARNING
    assert severities["OPENREBAR-PARTIAL-RESULT"] is partial


class _OneRequirement:
    def extract(self, _source: RequirementSource) -> list[ParsedRequirement]:
        return [
            ParsedRequirement(
                rule_id="REQ-001",
                ifc_entity="IFCWALL",
                property_set="Pset_WallCommon",
                property_name="FireRating",
                expected_value="REI60",
            )
        ]


class _Nothing:
    def synthesize(self, _source: object) -> list[ParsedRequirement]:
        return []

    def analyze(self, _source: object) -> list[object]:
        return []

    def validate(self, _ifc_path: Path, _requirements: object) -> list[ValidationIssue]:
        return []

    def audit(self, _ids_path: Path) -> list[ValidationIssue]:
        return []


class _Store:
    def save(self, report: ValidationReport) -> str:
        return report.report_id

    def get(self, _report_id: str) -> None:
        return None


def _outcome(payload: dict[str, object], mode: str) -> tuple[PackageOutcome | None, bool]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "openrebar.result.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        use_case = AnalyzeProjectPackageUseCase(
            requirement_extractor=_OneRequirement(),
            narrative_rule_synthesizer=_Nothing(),
            drawing_analyzer=_Nothing(),
            ifc_validator=_Nothing(),
            remark_generator=TemplateRemarkGenerator(),
            audit_report_store=_Store(),
            external_evidence_verifier=OpenRebarEvidenceVerifier(),
            ids_document_auditor=_Nothing(),
        )
        report = use_case.execute(
            ValidationRequest(
                request_id="x01-outcome",
                ifc_path=Path("sample.ifc"),
                requirement_source=RequirementSource(
                    text="REQ-001|IFCWALL|Pset_WallCommon|FireRating|REI60"
                ),
                project_name=_PROJECT,
                reinforcement_report_path=path,
                reinforcement_source_digest=build_openrebar_provenance_digest(payload),
                reinforcement_provenance_mode=mode,
            )
        )
        return report.summary.outcome, report.summary.passed


@pytest.mark.parametrize(
    ("contract", "partial", "mode", "expected"),
    [
        (V1, _ABSENT, "advisory", PackageOutcome.PASS),
        (V1, _ABSENT, "enforced", PackageOutcome.PASS),
        (V2, False, "advisory", PackageOutcome.REVIEW_REQUIRED),
        (V2, False, "enforced", PackageOutcome.REVIEW_REQUIRED),
        (V2, True, "advisory", PackageOutcome.REVIEW_REQUIRED),
        (V2, True, "enforced", PackageOutcome.FAILED),
        (V2, _ABSENT, "advisory", PackageOutcome.REVIEW_REQUIRED),
        (V2, _ABSENT, "enforced", PackageOutcome.FAILED),
    ],
    ids=[
        "v1-advisory",
        "v1-enforced",
        "v2-complete-advisory",
        "v2-complete-enforced",
        "v2-partial-advisory",
        "v2-partial-enforced",
        "v2-partial-missing-advisory",
        "v2-partial-missing-enforced",
    ],
)
def test_the_package_outcome_carries_the_flags(
    contract: str, partial: object, mode: str, expected: PackageOutcome
) -> None:
    review = True if contract == V2 else _ABSENT
    outcome, passed = _outcome(_payload(contract, review, partial), mode)
    assert outcome is expected
    assert passed is (expected is PackageOutcome.PASS)


def _files_mentioning(needle: str) -> set[str]:
    return {
        path.relative_to(_SRC).as_posix()
        for path in _SRC.rglob("*.py")
        if needle in path.read_text(encoding="utf-8")
    }


def test_the_contract_and_the_flags_are_read_in_one_place() -> None:
    verifier = "infrastructure/adapters/openrebar_evidence_verifier.py"
    assert _files_mentioning("OpenRebar.reinforcement.report.v") == {verifier}
    assert _files_mentioning("requiresEngineerReview") == {verifier}
    assert _files_mentioning('"partialResult"') == {verifier}
    policy = "application/services/ids_compliance_runner.py"
    assert _files_mentioning("OPENREBAR-ENGINEER-REVIEW") == {verifier, policy}
    assert _files_mentioning("OPENREBAR_REVIEW_RULE_IDS") == {policy}
