"""Focused regression tests for the December 2026 deep audit hardening pass."""

from __future__ import annotations

import json
import zipfile
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from fastapi import HTTPException

from aerobim.core.config.settings import Settings
from aerobim.core.di.tokens import Tokens
from aerobim.core.security.zip_limits import ZipBombError, guard_office_archive
from aerobim.domain.building_grades import parse_concrete_class
from aerobim.domain.clause_judgement import Verdict, number_verdict, set_aside
from aerobim.domain.document_cells import TextCell
from aerobim.domain.mark_tables import scan_tables
from aerobim.domain.model_elements import ElementKind, ElementTraits, ModelElement
from aerobim.domain.models import (
    ComparisonOperator,
    FindingCategory,
    Severity,
    ValidationIssue,
    ValidationReport,
    ValidationSummary,
)
from aerobim.domain.plain_words import unit_words
from aerobim.domain.requirement_clauses import (
    ClauseQuantity,
    ClauseSubject,
    RequirementClause,
)
from aerobim.infrastructure.adapters.spreadsheet_load_evidence_adapter import _extract_xlsx
from aerobim.infrastructure.di.bootstrap import bootstrap_container
from aerobim.presentation.http.context import ApiContext
from aerobim.tools.export_information_takeoff import extract_takeoff_records_from_ifc
from aerobim.tools.run_live_review_smoke import build_frontend_env
from aerobim.tools.verify_evidence_bundle import verify_evidence_bundle


def test_guard_office_archive_rejects_traversal_member(tmp_path: Path) -> None:
    bad = tmp_path / "evil.xlsx"
    with zipfile.ZipFile(bad, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("../escape.xml", "<x/>")
    with pytest.raises(ZipBombError):
        guard_office_archive(bad)
    extracted = _extract_xlsx(bad, ".xlsx")
    assert extracted.status == "unreadable"
    assert "unsafe archive" in extracted.reason


def _make_report_ctx(
    tmp_path: Path, report_id: str, ifc_path: Path | None, *, passed: bool = False
) -> ApiContext:
    settings = Settings(
        application_name="audit-test",
        environment="test",
        host="127.0.0.1",
        port=8080,
        storage_dir=tmp_path,
        debug=True,
        allow_anonymous_dev=True,
    )
    container = bootstrap_container(settings)
    report = ValidationReport(
        report_id=report_id,
        request_id="req-audit-test",
        ifc_path=ifc_path,
        created_at="2026-12-26T00:00:00+00:00",
        requirements=(),
        issues=(),
        summary=ValidationSummary(0, 0, 0, 0, passed),
    )
    container.resolve(Tokens.AUDIT_REPORT_STORE).save(report)
    return ApiContext(container=container)


def test_document_only_ifc_source_returns_404_not_500(tmp_path: Path) -> None:
    ctx = _make_report_ctx(tmp_path, "c" * 32, None)
    with pytest.raises(HTTPException) as exc:
        ctx.resolve_report_ifc_source("c" * 32)
    assert exc.value.status_code == 404


def test_clause_judgement_rejects_non_finite_and_keeps_insulated_wall() -> None:
    clause = RequirementClause(
        line=1,
        text="Толщина стены не менее 200 мм",
        subject=ClauseSubject(frozenset({ElementKind.WALL})),
        quantity=ClauseQuantity.THICKNESS,
        operator=ComparisonOperator.GREATER_OR_EQUAL,
        written="200 мм",
        plain=False,
        number=0.2,
    )
    assert number_verdict(float("inf"), clause) is Verdict.BREAKS
    assert number_verdict(float("nan"), clause) is Verdict.BREAKS
    assert number_verdict(float("-inf"), clause) is Verdict.BREAKS
    assert number_verdict(0.2, clause) is Verdict.MEETS

    insulated_wall = ModelElement(
        kind=ElementKind.WALL,
        ifc_entity="IfcWall",
        global_id="2O2Fr$t4X7Zf8NOew3FLOH",
        name="Стена наружная газобетон с утеплителем 400",
        keys=("ст1",),
        traits=ElementTraits(
            words="стена наружная газобетон с утеплителем 400",
            external=True,
            load_bearing=True,
        ),
        thickness_m=0.4,
    )
    assert set_aside(insulated_wall, clause.subject) is False


def test_gost_si_case_and_slash_concrete_grade() -> None:
    assert unit_words("mPa") == "мПа"
    assert unit_words("MPa") == "МПа"
    assert parse_concrete_class("Бетон B25/F150/W6") == 25.0
    assert parse_concrete_class("В25/W6/F100") == 25.0


def test_mark_tables_keeps_gost_room_schedule_and_rejects_wrong_thickness_unit() -> None:
    cells = (
        TextCell(
            text="Экспликация помещений",
            block="sheet:1",
            row=1,
            left=0.0,
            right=4.0,
            place="r1c1",
            column=1,
        ),
        TextCell(text="№", block="sheet:1", row=2, left=0.0, right=1.0, place="r2c1", column=1),
        TextCell(
            text="Площадь, м2",
            block="sheet:1",
            row=2,
            left=1.0,
            right=2.0,
            place="r2c2",
            column=2,
        ),
        TextCell(
            text="Тип пола",
            block="sheet:1",
            row=2,
            left=2.0,
            right=3.0,
            place="r2c3",
            column=3,
        ),
        TextCell(
            text="Отделка стен",
            block="sheet:1",
            row=2,
            left=3.0,
            right=4.0,
            place="r2c4",
            column=4,
        ),
        TextCell(text="101", block="sheet:1", row=3, left=0.0, right=1.0, place="r3c1", column=1),
        TextCell(text="18.5", block="sheet:1", row=3, left=1.0, right=2.0, place="r3c2", column=2),
        TextCell(
            text="Плитка",
            block="sheet:1",
            row=3,
            left=2.0,
            right=3.0,
            place="r3c3",
            column=3,
        ),
        TextCell(
            text="Окраска",
            block="sheet:1",
            row=3,
            left=3.0,
            right=4.0,
            place="r3c4",
            column=4,
        ),
    )
    scan = scan_tables(cells, document="Экспликация помещений.xlsx")
    assert any(fact.mark == "101" and fact.value == pytest.approx(18.5) for fact in scan.facts)

    bad_unit_cells = (
        TextCell(
            text="Ведомость стен",
            block="sheet:1",
            row=1,
            left=0.0,
            right=2.0,
            place="r1c1",
            column=1,
        ),
        TextCell(text="Марка", block="sheet:1", row=2, left=0.0, right=1.0, place="r2c1", column=1),
        TextCell(
            text="Толщина, мм",
            block="sheet:1",
            row=2,
            left=1.0,
            right=2.0,
            place="r2c2",
            column=2,
        ),
        TextCell(text="СТ-1", block="sheet:1", row=3, left=0.0, right=1.0, place="r3c1", column=1),
        TextCell(text="25 шт", block="sheet:1", row=3, left=1.0, right=2.0, place="r3c2", column=2),
    )
    bad_scan = scan_tables(bad_unit_cells, document="Ведомость стен.xlsx")
    assert bad_scan.facts == ()


def test_verify_evidence_bundle_blocks_traversal_and_unlisted_files() -> None:
    with TemporaryDirectory() as tmp:
        bundle = Path(tmp) / "bundle"
        bundle.mkdir()
        (bundle / "manifest.json").write_text(
            json.dumps(
                {
                    "artifact_type": "aerobim_evidence_bundle",
                    "artifacts": {"../secret.txt": "escape"},
                    "output_file_sha256": {"../secret.txt": "0" * 64},
                }
            ),
            encoding="utf-8",
        )
        (bundle / "extra.txt").write_text("rogue", encoding="utf-8")
        result = verify_evidence_bundle(bundle)
        assert result["ok"] is False
        assert any("unsafe" in err for err in result["errors"])
        assert any("unlisted file" in err for err in result["errors"])


def test_build_frontend_env_same_origin_proxy_enables_hitl() -> None:
    env = build_frontend_env(
        base_env={"PATH": "bin"},
        backend_base_url="http://127.0.0.1:8080",
        reviewer_token="tok-review",
        same_origin_proxy=True,
    )
    assert env["VITE_AEROBIM_API_BASE_URL"] == ""
    assert env["AEROBIM_PROXY_TARGET"] == "http://127.0.0.1:8080"
    assert env["VITE_AEROBIM_LAB_REVIEWER"] == "1"
    assert env["AEROBIM_DEV_REVIEWER_TOKEN"] == "tok-review"


def test_ito_scales_millimeter_demo_ifc_and_skips_openings() -> None:
    house_ifc = (
        Path(__file__).resolve().parents[2]
        / "samples"
        / "packages"
        / "house-with-errors"
        / "Модель дома.ifc"
    )
    if not house_ifc.is_file():
        pytest.skip("demo house IFC missing")
    records = extract_takeoff_records_from_ifc(house_ifc)
    assert records
    assert all(rec.ifc_class != "IfcOpeningElement" for rec in records)
    lengths = [rec.length_m for rec in records if isinstance(rec.length_m, Decimal)]
    assert all(val < Decimal("100") for val in lengths)


def test_sarif_multi_doc_uri_and_no_infra_import() -> None:
    from aerobim.domain.sarif_export import build_sarif_report

    issue = ValidationIssue(
        rule_id="AEROBIM-MARK-AREA",
        severity=Severity.ERROR,
        message="Area mismatch",
        category=FindingCategory.CROSS_DOCUMENT,
        source_id="Экспликация помещений.xlsx",
        target_ref="102",
        finding_id="f-102",
    )
    report = ValidationReport(
        report_id="d" * 32,
        request_id="req-sarif-doc",
        ifc_path=Path("Модель дома.ifc"),
        created_at="2026-12-26T00:00:00+00:00",
        requirements=(),
        issues=(issue,),
        summary=ValidationSummary(1, 1, 1, 0, False),
    )
    sarif = build_sarif_report(report)
    uri = sarif["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"][
        "uri"
    ]
    assert uri.endswith(".xlsx")
    assert " " not in uri


def test_reproducibility_hash_matches_across_windows_and_linux_source_paths() -> None:
    from aerobim.domain.run_manifest import compute_report_reproducibility_hash

    def _report_with_source(source: str) -> ValidationReport:
        issue = ValidationIssue(
            rule_id="REQ-AREA-001",
            severity=Severity.ERROR,
            message="No elements found for entity IFCSPACE",
            category=FindingCategory.IFC_VALIDATION,
            source_id=source,
            target_ref="ROOM-101",
        )
        return ValidationReport(
            report_id="e" * 32,
            request_id="req-os-parity",
            ifc_path=Path("model.ifc"),
            created_at="2026-12-26T00:00:00+00:00",
            requirements=(),
            issues=(issue,),
            summary=ValidationSummary(1, 1, 1, 0, False),
        )

    win_hash = compute_report_reproducibility_hash(
        _report_with_source(r"C:\AeroBIM\samples\rules.txt")
    )
    linux_hash = compute_report_reproducibility_hash(
        _report_with_source("/home/runner/work/AeroBIM/samples/rules.txt")
    )
    assert win_hash == linux_hash


def test_export_ito_bytes_source_uses_safe_temp_filename(tmp_path: Path) -> None:
    from unittest.mock import patch

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from aerobim.presentation.http.routes.exports import build_exports_router
    from aerobim.tools import export_information_takeoff as ito_mod

    ifc_bytes = (
        Path(__file__).resolve().parents[2] / "samples/ifc/wall-pset-qto-pass.ifc"
    ).read_bytes()
    rid = "f" * 32
    ctx = _make_report_ctx(tmp_path, rid, Path("model.ifc"), passed=True)
    app = FastAPI()
    app.include_router(build_exports_router(ctx))
    real_run, seen_names = ito_mod.run_ifc_information_takeoff, []

    def _spy(
        path: Path, group_by: tuple[str, ...] | None = None, model_name: str | None = None
    ) -> object:
        seen_names.append(path.name)
        return real_run(path, group_by=group_by, model_name=model_name)

    with (
        patch.object(
            ctx, "resolve_report_ifc_source", return_value=("../../escape.ifc", ifc_bytes)
        ),
        patch.object(ito_mod, "run_ifc_information_takeoff", side_effect=_spy),
    ):
        resp = TestClient(app).get(f"/v1/reports/{rid}/export/ito?format=json")
    assert resp.status_code == 200 and seen_names == ["model.ifc"]
    assert resp.json()["model_name"] == "escape.ifc" and not (tmp_path / "escape.ifc").exists()
