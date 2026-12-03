"""RTA-16: a reviewer's empty text stays empty, severity is identity, unknown never closes."""

from __future__ import annotations

import itertools

import pytest

from aerobim.domain.finding_lifecycle import (
    Finding,
    FindingStatus,
    RemarkVersion,
    ReviewAction,
    ReviewEvent,
    classify_finding_against_previous,
)

ALL_STATUSES = tuple(FindingStatus)


def _finding(
    *,
    status: FindingStatus = FindingStatus.NEW,
    severity: str = "error",
    rule_id: str = "AR-COVER-001",
    rule_version: str = "1.0.0",
    evidence_refs: tuple[str, ...] = ("ev-001", "ev-002"),
    finding_id: str = "f-001",
) -> Finding:
    return Finding(
        finding_id=finding_id,
        rule_id=rule_id,
        rule_version=rule_version,
        norm_pack_id="RU-AR-2025",
        norm_pack_version="1.0.0",
        package_id="pkg-001",
        revision_id="Rev-P3",
        tenant_id="T1",
        project_id="P1",
        status=status,
        severity=severity,
        evidence_refs=list(evidence_refs),
    )


# Independent statement of the rules, kept apart from finding_lifecycle.py.
def _expected_final_text(approved: str | None, edited: str | None, generated: str) -> str:
    for layer in (approved, edited):
        if layer is not None:
            return layer
    return generated


def _expected_classification(
    current: FindingStatus, previous: FindingStatus | None
) -> FindingStatus:
    if current is FindingStatus.NOT_VERIFIED:
        return FindingStatus.NOT_VERIFIED
    if previous is None or previous is FindingStatus.NOT_VERIFIED:
        return FindingStatus.NEW
    if previous is FindingStatus.RESOLVED:
        return FindingStatus.REGRESSED
    return FindingStatus.PERSISTED


def test_final_text_takes_the_first_written_layer_on_every_combination() -> None:
    disagreements = []
    for approved, edited, generated in itertools.product(
        (None, "", "approved"), (None, "", "edited"), ("", "draft")
    ):
        remark = RemarkVersion(
            remark_version_id="rv-1",
            generated_remark=generated,
            reviewer_edited_remark=edited,
            approved_remark=approved,
        )
        expected = _expected_final_text(approved, edited, generated)
        if remark.final_text != expected:
            disagreements.append((approved, edited, generated, remark.final_text, expected))
    assert disagreements == []


def test_a_cleared_reviewer_text_does_not_bring_the_draft_back() -> None:
    finding = _finding()
    finding.add_remark_version(
        RemarkVersion(
            remark_version_id="rv-1",
            generated_remark="AI draft the reviewer deleted",
            reviewer_edited_remark="",
        )
    )
    assert finding.current_remark is not None
    assert finding.current_remark.final_text == ""
    assert finding.to_dict()["current_remark"] == ""


def test_severity_is_part_of_the_fingerprint() -> None:
    warning = _finding(severity="warning")
    error = _finding(severity="error")
    assert warning.fingerprint != error.fingerprint
    # Spelling of the same severity does not split one finding in two.
    assert _finding(severity=" ERROR ").fingerprint == error.fingerprint


def test_an_escalated_finding_is_not_persisted_from_the_warning() -> None:
    previous = _finding(severity="warning", status=FindingStatus.PERSISTED)
    current = _finding(severity="error")
    status = classify_finding_against_previous(current, {previous.fingerprint: previous})
    assert status is FindingStatus.NEW


def test_fingerprint_fields_cannot_bleed_into_each_other() -> None:
    variants = [
        _finding(rule_id="A:1", rule_version="0"),
        _finding(rule_id="A", rule_version="1:0"),
        _finding(evidence_refs=("a|b",)),
        _finding(evidence_refs=("a", "b")),
        _finding(rule_id="R", evidence_refs=("x",)),
        _finding(rule_id="R", evidence_refs=("x", "")),
    ]
    fingerprints = [variant.fingerprint for variant in variants]
    assert len(set(fingerprints)) == len(variants)


def test_fingerprint_ignores_evidence_order() -> None:
    assert (
        _finding(evidence_refs=("ev-2", "ev-1")).fingerprint
        == _finding(evidence_refs=("ev-1", "ev-2")).fingerprint
    )


def test_classifier_and_rule_agree_on_every_status_pair() -> None:
    disagreements = []
    for current_status, previous_status in itertools.product(ALL_STATUSES, (None, *ALL_STATUSES)):
        current = _finding(status=current_status)
        previous_map: dict[str, Finding] = {}
        if previous_status is not None:
            previous_map[current.fingerprint] = _finding(status=previous_status)
        expected = _expected_classification(current_status, previous_status)
        actual = classify_finding_against_previous(current, previous_map)
        if actual is not expected:
            disagreements.append((current_status, previous_status, actual, expected))
    assert disagreements == []


def test_close_resolves_every_status_except_not_verified() -> None:
    for status in ALL_STATUSES:
        finding = _finding(status=status)
        event = ReviewEvent(
            event_id=f"ev-{status}",
            finding_id=finding.finding_id,
            action=ReviewAction.CLOSE,
            actor="reviewer@t",
        )
        if status is FindingStatus.NOT_VERIFIED:
            with pytest.raises(ValueError, match="NOT_VERIFIED"):
                finding.record_review(event)
            assert finding.status is FindingStatus.NOT_VERIFIED
            assert finding.review_events == []
        else:
            finding.record_review(event)
            assert finding.status is FindingStatus.RESOLVED
            assert finding.review_events == [event]


def test_not_verified_cannot_be_resolved_directly_either() -> None:
    finding = _finding(status=FindingStatus.NOT_VERIFIED)
    with pytest.raises(ValueError, match="NOT_VERIFIED"):
        finding.transition_to(FindingStatus.RESOLVED)
    assert finding.status is FindingStatus.NOT_VERIFIED
    # Leaving NOT_VERIFIED for a real status after a re-check stays possible.
    finding.transition_to(FindingStatus.NEW)
    assert finding.status is FindingStatus.NEW


def test_other_review_actions_on_not_verified_are_recorded() -> None:
    for action in ReviewAction:
        if action is ReviewAction.CLOSE:
            continue
        finding = _finding(status=FindingStatus.NOT_VERIFIED)
        event = ReviewEvent(
            event_id=f"ev-{action}",
            finding_id=finding.finding_id,
            action=action,
            actor="reviewer@t",
        )
        finding.record_review(event)
        assert finding.review_events == [event]
        expected = (
            FindingStatus.REOPENED if action is ReviewAction.REOPEN else FindingStatus.NOT_VERIFIED
        )
        assert finding.status is expected
