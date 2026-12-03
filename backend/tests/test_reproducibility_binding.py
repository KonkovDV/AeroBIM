"""RTA-06: the reproducibility hash names the failing element and spells out absence."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from aerobim.domain.models import CapabilityState
from aerobim.domain.package_outcome import PackageOutcome
from aerobim.domain.run_manifest import (
    CAPABILITY_ABSENT,
    CAPABILITY_TABLE_KEY,
    build_run_manifest,
    capability_digest,
    compute_report_reproducibility_hash,
)

_SUMMARY = SimpleNamespace(passed=False, outcome=PackageOutcome.BLOCKED)


def _issue(**overrides: Any) -> SimpleNamespace:
    fields: dict[str, Any] = {
        "rule_id": "IDS-REQ-01",
        "severity": "error",
        "category": "ids_validation",
        "target_ref": "IfcWall",
        "element_guid": "2O2Fr$t4X7Zf8NOew3FLOH",
        "property_set": "Pset_WallCommon",
        "property_name": "FireRating",
        "message": "FireRating is missing",
        "origin": "deterministic",
    }
    fields.update(overrides)
    return SimpleNamespace(**fields)


def _report(issues: list[SimpleNamespace], capabilities: object | None) -> SimpleNamespace:
    return SimpleNamespace(issues=issues, capabilities=capabilities, summary=_SUMMARY)


def _ok_table() -> SimpleNamespace:
    ok = SimpleNamespace(status=CapabilityState.OK)
    return SimpleNamespace(clash=ok, ids=ok, ifc_validation=ok, unit_scale=ok)


def test_a_finding_moved_to_another_element_changes_the_hash() -> None:
    base = compute_report_reproducibility_hash(_report([_issue()], _ok_table()))
    for field, value in (
        ("element_guid", "0K7w7JxRv1Qx2Dk3n3u9gH"),
        ("property_set", "Pset_Other"),
        ("property_name", "LoadBearing"),
    ):
        moved = compute_report_reproducibility_hash(
            _report([_issue(**{field: value})], _ok_table())
        )
        assert moved != base, field


def test_no_table_an_empty_table_and_a_full_table_are_three_states() -> None:
    assert capability_digest(_report([], None)) == {CAPABILITY_TABLE_KEY: CAPABILITY_ABSENT}
    empty = capability_digest(_report([], SimpleNamespace()))
    assert CAPABILITY_TABLE_KEY not in empty
    assert set(empty.values()) == {CAPABILITY_ABSENT}
    hashes = {
        compute_report_reproducibility_hash(_report([], table))
        for table in (None, SimpleNamespace(), _ok_table())
    }
    assert len(hashes) == 3


def test_the_source_chain_is_bound_into_the_hash_and_the_manifest() -> None:
    report = _report([_issue()], _ok_table())
    hashes = {
        compute_report_reproducibility_hash(report, sources_sha256=chain)
        for chain in (None, "a" * 64, "b" * 64)
    }
    assert len(hashes) == 3
    first = build_run_manifest(report, request_id="req-1", sources_sha256="a" * 64)
    second = build_run_manifest(report, request_id="req-1", sources_sha256="b" * 64)
    assert first.as_dict()["sources_sha256"] == "a" * 64
    assert first.reproducibility_hash != second.reproducibility_hash
