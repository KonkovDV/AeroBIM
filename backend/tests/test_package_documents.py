"""A package holds as many Word, Excel, PDF and text documents as the project has."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from customer_files import Item, check_package, docx_file, messages_of, model_file, xlsx_file

from aerobim.application.services.analyze_orchestrators import _advisory_object_kind
from aerobim.application.services.package_file_entries import collect_file_entries
from aerobim.domain.analyze_job_idempotency import analyze_job_payload_fingerprint
from aerobim.domain.document_intake import RULE_DOCUMENT_READ, RULE_DOCUMENT_UNREAD
from aerobim.domain.mark_consistency import RULE_AREA, RULE_THICKNESS
from aerobim.domain.models import RequirementSource, ValidationRequest
from aerobim.infrastructure.adapters.redis_analyze_job_queue import RedisAnalyzeJobQueue
from aerobim.presentation.http.package_request_builders import build_project_package_request
from aerobim.presentation.http.schemas import AnalyzeProjectPackageRequest


def _request(*others: RequirementSource, ifc: Path | None = None) -> ValidationRequest:
    return ValidationRequest(
        request_id="documents",
        ifc_path=ifc,
        requirement_source=RequirementSource(text="Помещение 101"),
        other_documents=others,
    )


def test_every_schedule_of_the_package_is_compared(tmp_path: Path) -> None:
    house = model_file(
        tmp_path / "Дом.ifc",
        [
            Item("IfcWall", name="СТ-1", mark="СТ-1", width=200),
            Item("IfcSpace", name="101", area=20.0),
        ],
    )
    walls = xlsx_file(
        tmp_path / "Ведомость стен.xlsx",
        [["Ведомость стен"], ["Марка", "Толщина, мм"], ["СТ-1", 250]],
    )
    rooms = xlsx_file(
        tmp_path / "Экспликация.xlsx",
        [["Экспликация помещений"], ["№", "Наименование", "Площадь, м²"], ["101", "Зал", 25.0]],
    )
    task = docx_file(tmp_path / "ТЗ.docx", ["Помещение 101 должно иметь площадь не менее 22 м2."])
    broken = tmp_path / "Смета.xlsx"
    broken.write_bytes(b"PK\x03\x04 not a workbook")

    report = check_package(ifc=house, requirement=task, others=[walls, rooms, broken])

    assert len(messages_of(report, RULE_THICKNESS)) == 1
    assert len(messages_of(report, RULE_AREA)) == 1
    assert [issue for issue in report.issues if issue.observed_value == "20 м²"]
    read = " ".join(messages_of(report, RULE_DOCUMENT_READ))
    assert "«Ведомость стен.xlsx» (документ)" in read and "«Экспликация.xlsx» (документ)" in read
    [unread] = messages_of(report, RULE_DOCUMENT_UNREAD)
    assert "«Смета.xlsx»" in unread
    assert report.summary.passed is False


def test_api_takes_a_list_of_documents_through_the_storage_guard(tmp_path: Path) -> None:
    asked: list[str] = []

    def resolve(path: str, *, principal: object | None = None) -> Path:
        asked.append(path)
        if ".." in path:
            raise ValueError("path is outside the storage")
        return tmp_path / path

    def build(*paths: str) -> ValidationRequest:
        return build_project_package_request(
            AnalyzeProjectPackageRequest(document_paths=list(paths)),
            resolve_path=resolve,
            enforce_ifc_size=lambda _path: None,
            storage_dir=tmp_path,
        )

    request = build("a/Ведомость.xlsx", "b/Записка.docx")
    assert [source.path for source in request.other_documents] == [
        tmp_path / "a/Ведомость.xlsx",
        tmp_path / "b/Записка.docx",
    ]
    assert len({source.source_id for source in request.other_documents}) == 2
    assert asked == ["a/Ведомость.xlsx", "b/Записка.docx"]
    with pytest.raises(ValueError, match="outside the storage"):
        build("../secret.xlsx")


def test_the_list_survives_the_queue_and_counts_in_the_job_identity(tmp_path: Path) -> None:
    schedule = RequirementSource(path=tmp_path / "Ведомость.xlsx", sha256="a" * 64)
    request = _request(schedule)
    decoded = RedisAnalyzeJobQueue.decode_request(RedisAnalyzeJobQueue.encode_request(request))
    assert decoded == request

    plain = analyze_job_payload_fingerprint(_request())
    assert analyze_job_payload_fingerprint(request) != plain
    assert analyze_job_payload_fingerprint(replace(request, other_documents=())) == plain
    assert [entry.logical_path for entry in collect_file_entries(request)] == ["Ведомость.xlsx"]


def test_a_customer_document_makes_a_public_sample_confidential() -> None:
    sample = Path("samples/ifc/wall.ifc")
    assert _advisory_object_kind(_request(ifc=sample)) == "public_fixture"
    uploaded = RequirementSource(path=Path("var/tenants/acme/uploads/Ведомость.xlsx"))
    assert _advisory_object_kind(_request(uploaded, ifc=sample)) != "public_fixture"
