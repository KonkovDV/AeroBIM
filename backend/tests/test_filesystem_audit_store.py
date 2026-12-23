from __future__ import annotations

import json
import sys
import unittest
from dataclasses import fields, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from aerobim.domain.models import (
    ComparisonOperator,
    ConflictKind,
    FindingCategory,
    GeneratedRemark,
    ProblemZone,
    Severity,
    ValidationIssue,
    ValidationReport,
)
from aerobim.infrastructure.adapters.filesystem_audit_store import FilesystemAuditStore


def _make_report(
    report_id: str = "rpt-001",
    passed: bool = True,
    issue_count: int = 0,
    project_name: str | None = None,
    discipline: str | None = None,
) -> ValidationReport:
    from aerobim.domain.models import ClashResult, ValidationSummary

    return ValidationReport(
        report_id=report_id,
        request_id="req-001",
        ifc_path=Path("sample.ifc"),
        created_at="2026-04-09T12:00:00Z",
        project_name=project_name,
        discipline=discipline,
        requirements=(),
        issues=(),
        summary=ValidationSummary(
            requirement_count=0,
            issue_count=issue_count,
            error_count=issue_count,
            warning_count=0,
            passed=passed,
        ),
        clash_results=(
            ClashResult(
                element_a_guid="guid-a",
                element_b_guid="guid-b",
                clash_type="hard",
                distance=0.015,
                description="Hard clash between wall and pipe",
            ),
        ),
    )


def _full_issue() -> ValidationIssue:
    """A finding where every field differs from its default."""

    return ValidationIssue(
        rule_id="R-1",
        severity=Severity.WARNING,
        message="Стена СТ-1 тоньше, чем в ведомости",
        ifc_entity="IFCWALL",
        category=FindingCategory.CROSS_DOCUMENT,
        target_ref="СТ-1",
        property_set="Qto_WallBaseQuantities",
        property_name="Width",
        operator=ComparisonOperator.GREATER_OR_EQUAL,
        expected_value="250 мм",
        observed_value="200 мм",
        unit="мм",
        element_guid="2O2Fr$t4X7Zf8NOew3FLOH",
        problem_zone=ProblemZone("АР-1", 1, 10.0, 20.0, 30.0, 40.0, "2O2Fr$t4X7Zf8NOew3FLOH"),
        remark=GeneratedRemark(
            title="Замечание",
            body="Проверьте толщину",
            ai_generated=True,
            expert_confirmation_required=True,
            prompt_version="v1",
            provider="template",
            model="none",
            evidence_refs=("АР-1#1",),
            claim_boundary="совет",
            essence="Стена тоньше",
            clause_cite="п. 4.1",
            clause_bound=True,
            location_line="Этаж 1, ось А",
            detail="Ожидалось 250 мм, в модели 200 мм",
            storey_name="Этаж 1",
            grid_axis="А",
            sheet_id="АР-1",
            element_guid="2O2Fr$t4X7Zf8NOew3FLOH",
        ),
        conflict_kind=ConflictKind.HARD_CONFLICT,
        priority=70,
        source_id="ведомость",
        evidence_modality="drawing",
        confidence=0.9,
        norm_source="СП 54.13330",
        norm_edition="2022",
        norm_clause="4.1",
        approval_status="synthetic",
        approval_ref="протокол 1",
        rase_elements=("R",),
        finding_id="f-1",
        evidence_refs=("ведомость@1#A1",),
        tenant_id="t-1",
        project_id="p-1",
        origin="advisory",
        match_method="exact-mark",
        storey_name="Этаж 1",
        grid_axis="А",
        element_name="Наружная 380",
        gate_class="quality",
        answer_nature="probabilistic",
    )


class FilesystemAuditStoreTests(unittest.TestCase):
    def test_every_field_of_a_finding_survives_the_store(self) -> None:
        import tempfile

        issue = _full_issue()
        blank = ValidationIssue(rule_id="", severity=Severity.ERROR, message="")
        for part, empty in ((issue, blank), (issue.remark, GeneratedRemark("", ""))):
            same = [f.name for f in fields(part) if getattr(part, f.name) == getattr(empty, f.name)]
            self.assertEqual(same, [], "give the new field a value in _full_issue")

        with tempfile.TemporaryDirectory() as tmp:
            store = FilesystemAuditStore(Path(tmp))
            store.save(replace(_make_report("rpt-full"), issues=(issue,)))
            loaded = store.get("rpt-full")

        assert loaded is not None
        self.assertEqual(loaded.issues, (issue,))

    def test_save_and_get_roundtrip(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            store = FilesystemAuditStore(Path(tmp))
            report = _make_report("rpt-roundtrip", passed=True)

            stored_id = store.save(report)
            self.assertEqual(stored_id, "rpt-roundtrip")

            loaded = store.get("rpt-roundtrip")
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(loaded.report_id, "rpt-roundtrip")
            self.assertEqual(loaded.request_id, "req-001")
            self.assertEqual(loaded.created_at, "2026-04-09T12:00:00Z")
            self.assertTrue(loaded.summary.passed)

    def test_save_and_get_roundtrip_preserves_metadata(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            store = FilesystemAuditStore(Path(tmp))
            report = _make_report(
                "rpt-metadata",
                project_name="Residential Tower Alpha",
                discipline="mechanical",
            )

            store.save(report)
            loaded = store.get("rpt-metadata")

            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(loaded.project_name, "Residential Tower Alpha")
            self.assertEqual(loaded.discipline, "mechanical")

    def test_save_and_get_roundtrip_preserves_i7_fields(self) -> None:
        import tempfile

        from aerobim.domain.models import (
            ClashResult,
            DivergenceRecord,
            DrawingRegionRef,
            ValidationSummary,
        )
        from aerobim.domain.norm_assist import IdsCompileDraft

        with tempfile.TemporaryDirectory() as tmp:
            store = FilesystemAuditStore(Path(tmp))
            report = ValidationReport(
                report_id="rpt-i7",
                request_id="req-i7",
                ifc_path=Path("sample.ifc"),
                created_at="2026-07-17T12:00:00Z",
                requirements=(),
                issues=(),
                summary=ValidationSummary(
                    requirement_count=0,
                    issue_count=0,
                    error_count=0,
                    warning_count=0,
                    passed=True,
                ),
                clash_results=(
                    ClashResult(
                        element_a_guid="guid-a",
                        element_b_guid="guid-b",
                        clash_type="hard",
                        distance=0.01,
                        description="fixture",
                    ),
                ),
                divergences=(
                    DivergenceRecord(
                        finding_key="rule:A",
                        engine_verdict="fail",
                        advisory_verdict="pass",
                    ),
                ),
                advisory_ids_draft=IdsCompileDraft(
                    suggested_ids_xml="<ids/>",
                    rationale="advisory draft",
                    source_requirement_count=2,
                    advisory_only=True,
                    confidence=0.55,
                ),
                drawing_regions=(
                    DrawingRegionRef(
                        sheet_id="AR-01",
                        bbox_xyxy=(0.1, 0.2, 0.3, 0.4),
                        confidence=0.91,
                        modality="ocr",
                    ),
                ),
            )
            store.save(report)
            loaded = store.get("rpt-i7")
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(len(loaded.divergences), 1)
            self.assertEqual(loaded.divergences[0].finding_key, "rule:A")
            self.assertIsNotNone(loaded.advisory_ids_draft)
            assert loaded.advisory_ids_draft is not None
            self.assertEqual(loaded.advisory_ids_draft.suggested_ids_xml, "<ids/>")
            self.assertEqual(loaded.advisory_ids_draft.confidence, 0.55)
            self.assertEqual(len(loaded.drawing_regions), 1)
            self.assertEqual(loaded.drawing_regions[0].sheet_id, "AR-01")
            self.assertEqual(loaded.drawing_regions[0].bbox_xyxy, (0.1, 0.2, 0.3, 0.4))

    def test_get_nonexistent_returns_none(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            store = FilesystemAuditStore(Path(tmp))
            self.assertIsNone(store.get("does-not-exist"))

    def test_list_reports_returns_summaries(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            store = FilesystemAuditStore(Path(tmp))
            store.save(_make_report("rpt-a", passed=True, issue_count=0))
            store.save(_make_report("rpt-b", passed=False, issue_count=3))

            entries = store.list_reports()
            self.assertEqual(len(entries), 2)
            ids = {e.report_id for e in entries}
            self.assertEqual(ids, {"rpt-a", "rpt-b"})

            failed_entry = next(e for e in entries if e.report_id == "rpt-b")
            self.assertFalse(failed_entry.passed)
            self.assertEqual(failed_entry.issue_count, 3)

    def test_list_reports_returns_metadata_in_summaries(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            store = FilesystemAuditStore(Path(tmp))
            store.save(
                _make_report(
                    "rpt-meta-summary",
                    project_name="Residential Tower Alpha",
                    discipline="architecture",
                )
            )

            entries = store.list_reports()
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].project_name, "Residential Tower Alpha")
            self.assertEqual(entries[0].discipline, "architecture")

    def test_atomic_write_produces_json_file(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            store = FilesystemAuditStore(Path(tmp))
            store.save(_make_report("rpt-json"))

            json_path = Path(tmp) / "reports" / "rpt-json.json"
            self.assertTrue(json_path.exists())

            data = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(data["report_id"], "rpt-json")

    def test_no_tmp_files_remain_after_save(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            store = FilesystemAuditStore(Path(tmp))
            store.save(_make_report("rpt-clean"))

            tmp_files = list((Path(tmp) / "reports").glob("*.tmp"))
            self.assertEqual(len(tmp_files), 0)

    def test_save_and_get_preserve_clash_results(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            store = FilesystemAuditStore(Path(tmp))
            store.save(_make_report("rpt-clash"))

            loaded = store.get("rpt-clash")
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(len(loaded.clash_results), 1)
            self.assertEqual(loaded.clash_results[0].element_a_guid, "guid-a")
            self.assertEqual(loaded.clash_results[0].element_b_guid, "guid-b")
            self.assertEqual(loaded.clash_results[0].clash_type, "hard")
            self.assertAlmostEqual(loaded.clash_results[0].distance, 0.015)

    def test_save_and_get_preserve_conflict_kind(self) -> None:
        import tempfile

        from aerobim.domain.models import ConflictKind, FindingCategory, Severity, ValidationIssue

        with tempfile.TemporaryDirectory() as tmp:
            store = FilesystemAuditStore(Path(tmp))
            report = ValidationReport(
                report_id="rpt-conflict-kind",
                request_id="req-conflict-kind",
                ifc_path=Path("sample.ifc"),
                created_at="2026-04-09T12:00:00Z",
                requirements=(),
                issues=(
                    ValidationIssue(
                        rule_id="CROSS-DOC-IFCWALL-FireRating",
                        severity=Severity.WARNING,
                        message="Cross-document contradiction",
                        category=FindingCategory.CROSS_DOCUMENT,
                        conflict_kind=ConflictKind.UNIT_MISMATCH,
                    ),
                ),
                summary=_make_report("ignored").summary,
            )

            store.save(report)
            loaded = store.get("rpt-conflict-kind")

            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(len(loaded.issues), 1)
            self.assertEqual(loaded.issues[0].conflict_kind, ConflictKind.UNIT_MISMATCH)


if __name__ == "__main__":
    unittest.main()
