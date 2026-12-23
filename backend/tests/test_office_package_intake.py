"""Ordinary customer files in a package: Word, Excel, Notepad text, unreadable files.

A customer sends the documents they have. None of them may reject the whole
package, and a file that was not checked must never look approved.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from aerobim.core.config.settings import Settings
from aerobim.core.di.tokens import Tokens
from aerobim.domain.document_intake import (
    RULE_DOCUMENT_NOTHING_TO_CHECK,
    RULE_DOCUMENT_PARTIAL,
    RULE_DOCUMENT_READ,
    RULE_DOCUMENT_UNREAD,
    decode_text_bytes,
    describe_provenance,
    split_requirement_text,
)
from aerobim.domain.models import (
    DrawingSource,
    PackageOutcome,
    RequirementSource,
    Severity,
    SourceKind,
    ValidationReport,
    ValidationRequest,
)
from aerobim.infrastructure.di.bootstrap import bootstrap_container

_REPO = Path(__file__).resolve().parents[2]
_OFFICE_SAMPLES = _REPO / "samples" / "office"
_AREA_PHRASE = "Помещение 101 должно иметь площадь не менее 25 м2"
_PIPE_ROW = "R-FIRE|IfcWall|Pset_WallCommon|FireRating|REI60"
_FIELDS = ("requirement", "technical_spec", "calculation")


def _room_model(path: Path, *, area: float = 20.0) -> Path:
    import ifcopenshell.api

    run = ifcopenshell.api.run
    model = run("project.create_file", version="IFC4")
    project = run("root.create_entity", model, ifc_class="IfcProject", name="Проба")
    run("unit.assign_unit", model, length={"is_metric": True, "raw": "MILLIMETERS"})
    storey = run("root.create_entity", model, ifc_class="IfcBuildingStorey", name="Этаж 1")
    run("aggregate.assign_object", model, relating_object=project, products=[storey])
    room = run("root.create_entity", model, ifc_class="IfcSpace", name="101")
    run("aggregate.assign_object", model, relating_object=storey, products=[room])
    quantities = run("pset.add_qto", model, product=room, name="Qto_SpaceBaseQuantities")
    run("pset.edit_qto", model, qto=quantities, properties={"NetFloorArea": area})
    wall = run("root.create_entity", model, ifc_class="IfcWall", name="СТ-1")
    run("spatial.assign_container", model, relating_structure=storey, products=[wall])
    model.write(str(path))
    return path


def _xlsx(path: Path, rows: list[list[object]], *, title: str = "Лист1") -> Path:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = title
    for row in rows:
        sheet.append(row)
    book.save(path)
    return path


def _docx(path: Path, paragraphs: list[str]) -> Path:
    from docx import Document

    document = Document()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    document.save(str(path))
    return path


def _pdf(path: Path, lines: list[str], *, password: str | None = None) -> Path:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen.canvas import Canvas

    from aerobim.presentation.http.report_pdf import _FONT_PATH

    pdfmetrics.registerFont(TTFont("IntakeSans", str(_FONT_PATH)))
    canvas = Canvas(str(path), pagesize=A4, encrypt=password)
    canvas.setFont("IntakeSans", 11)
    for number, line in enumerate(lines):
        canvas.drawString(60, 760 - 14 * number, line)
    canvas.rect(50, 50, 200, 100)
    canvas.showPage()
    canvas.save()
    return path


def _check(
    tmp_path: Path,
    *,
    ifc: Path | None,
    drawings: tuple[DrawingSource, ...] = (),
    **documents: Path | RequirementSource,
) -> ValidationReport:
    settings = Settings(
        application_name="office-package-intake",
        environment="test",
        host="127.0.0.1",
        port=8080,
        storage_dir=tmp_path / "store",
        debug=True,
        api_bearer_token="secret-token",
        allow_anonymous_dev=False,
    )
    use_case = bootstrap_container(settings).resolve(Tokens.ANALYZE_PROJECT_PACKAGE_USE_CASE)
    kinds = {
        "requirement": SourceKind.STRUCTURED_TEXT,
        "technical_spec": SourceKind.TECHNICAL_SPECIFICATION,
        "calculation": SourceKind.CALCULATION,
    }
    sources = {
        f"{field}_source": document
        if isinstance(document, RequirementSource)
        else RequirementSource(path=document, source_kind=kinds[field])
        for field, document in documents.items()
    }
    sources.setdefault("requirement_source", RequirementSource())
    return use_case.execute(
        ValidationRequest(
            request_id="office-intake",
            ifc_path=ifc,
            drawing_sources=drawings,
            **sources,
        )
    )


def _messages(report: ValidationReport, rule_id: str) -> list[str]:
    return [issue.message for issue in report.issues if issue.rule_id == rule_id]


def _found_small_room(report: ValidationReport) -> bool:
    return any(
        issue.severity is Severity.ERROR
        and issue.target_ref == "101"
        and issue.expected_value == "25"
        and issue.observed_value == "20.0"
        for issue in report.issues
    )


@pytest.mark.parametrize("field", _FIELDS)
@pytest.mark.parametrize("suffix", [".xlsx", ".xlsm", ".docx", ".txt"])
def test_ordinary_phrase_is_checked_in_every_field(tmp_path: Path, field: str, suffix: str) -> None:
    ifc = _room_model(tmp_path / "model.ifc")
    document = tmp_path / f"Требования заказчика{suffix}"
    if suffix == ".docx":
        _docx(document, ["Требования к помещениям", _AREA_PHRASE])
    elif suffix == ".txt":
        document.write_text(f"Требования к помещениям\n{_AREA_PHRASE}\n", encoding="utf-8")
    else:
        _xlsx(document, [["Требования к помещениям"], [_AREA_PHRASE]])

    report = _check(tmp_path, ifc=ifc, **{field: document})

    assert _found_small_room(report), [issue.message for issue in report.issues]
    assert report.summary.passed is False
    if suffix != ".txt":
        read = _messages(report, RULE_DOCUMENT_READ)
        assert read and document.name in read[0]


def test_place_in_the_original_file_is_named(tmp_path: Path) -> None:
    ifc = _room_model(tmp_path / "model.ifc")
    document = _xlsx(tmp_path / "tz.xlsx", [["Раздел 1"], ["", _AREA_PHRASE]], title="Помещения")

    report = _check(tmp_path, ifc=ifc, technical_spec=document)

    evidence = [requirement.evidence_text or "" for requirement in report.requirements]
    assert any("лист «Помещения», ячейка B2" in text for text in evidence), evidence


@pytest.mark.parametrize("encoding", ["cp1251", "utf-16", "utf-8-sig"])
@pytest.mark.parametrize("field", _FIELDS)
def test_notepad_encodings_are_read(tmp_path: Path, field: str, encoding: str) -> None:
    ifc = _room_model(tmp_path / "model.ifc")
    document = tmp_path / "требования.txt"
    document.write_bytes(_AREA_PHRASE.encode(encoding))

    assert _found_small_room(_check(tmp_path, ifc=ifc, **{field: document}))


def test_pipe_rows_inside_office_cells_stay_rules(tmp_path: Path) -> None:
    ifc = _room_model(tmp_path / "model.ifc")
    document = _xlsx(tmp_path / "rules.xlsx", [["Правила проверки"], [_PIPE_ROW], [_AREA_PHRASE]])

    report = _check(tmp_path, ifc=ifc, requirement=document)

    assert {"R-FIRE"} <= {requirement.rule_id for requirement in report.requirements}
    assert _found_small_room(report)


def test_rule_table_with_one_value_per_cell_is_read(tmp_path: Path) -> None:
    ifc = _room_model(tmp_path / "model.ifc")
    document = _xlsx(
        tmp_path / "rules.xlsx",
        [
            ["Код", "Класс IFC", "Набор свойств", "Свойство", "Значение"],
            ["R-FIRE", "IfcWall", "Pset_WallCommon", "FireRating", "REI60"],
        ],
    )

    report = _check(tmp_path, ifc=ifc, requirement=document)

    rule = next(item for item in report.requirements if item.rule_id == "R-FIRE")
    assert (rule.property_set, rule.property_name, rule.expected_value) == (
        "Pset_WallCommon",
        "FireRating",
        "REI60",
    )


@pytest.mark.parametrize("field", _FIELDS)
@pytest.mark.parametrize("name", ["tz-proxy-areas.xlsx", "tz-proxy-brief.docx"])
def test_file_without_requirements_blocks_the_verdict(
    tmp_path: Path, field: str, name: str
) -> None:
    ifc = _room_model(tmp_path / "model.ifc")

    report = _check(tmp_path, ifc=ifc, **{field: _OFFICE_SAMPLES / name})

    if field != "calculation":
        messages = _messages(report, RULE_DOCUMENT_NOTHING_TO_CHECK)
        assert messages and name in messages[0]
    assert report.summary.passed is False
    assert report.summary.outcome is PackageOutcome.BLOCKED


@pytest.mark.parametrize("field", _FIELDS)
@pytest.mark.parametrize(
    ("name", "content", "hint"),
    [
        ("старый.doc", b"\xd0\xcf\x11\xe0" + b"\x00" * 64, ".docx"),
        ("старый.xls", b"\xd0\xcf\x11\xe0" + b"\x00" * 64, ".xlsx"),
        ("битый.xlsx", b"not a zip archive", "Excel"),
        ("битый.docx", b"PK\x03\x04 broken", "Word"),
        ("скан.txt", b"\x00\x01\x02\x03" * 32, "не прочитан"),
    ],
    ids=["old-word", "old-excel", "broken-excel", "broken-word", "binary-text"],
)
def test_unreadable_file_does_not_reject_the_package(
    tmp_path: Path, field: str, name: str, content: bytes, hint: str
) -> None:
    ifc = _room_model(tmp_path / "model.ifc")
    broken = tmp_path / name
    broken.write_bytes(content)
    others = {
        other: _docx(tmp_path / f"{other}.docx", [_AREA_PHRASE])
        for other in _FIELDS
        if other != field
    }

    report = _check(tmp_path, ifc=ifc, **{field: broken}, **others)

    unread = _messages(report, RULE_DOCUMENT_UNREAD)
    assert len(unread) == 1
    assert name in unread[0] and "не прочитан" in unread[0] and hint in unread[0]
    assert _found_small_room(report)
    assert "AEROBIM-LOAD-ERROR" not in {issue.rule_id for issue in report.issues}
    assert report.summary.outcome is PackageOutcome.FAILED


def test_unread_file_blocks_a_package_without_errors(tmp_path: Path) -> None:
    ifc = _room_model(tmp_path / "model.ifc", area=30.0)
    readable = _docx(tmp_path / "tz.docx", [_AREA_PHRASE])
    legacy = tmp_path / "spec.doc"
    legacy.write_bytes(b"\xd0\xcf\x11\xe0" + b"\x00" * 64)

    report = _check(tmp_path, ifc=ifc, requirement=readable, technical_spec=legacy)

    assert not _found_small_room(report)
    assert report.summary.error_count == 0
    assert report.summary.passed is False
    assert report.summary.outcome is PackageOutcome.BLOCKED


def test_office_file_in_the_drawing_role_is_reported(tmp_path: Path) -> None:
    ifc = _room_model(tmp_path / "model.ifc")
    sheet = _docx(tmp_path / "лист.docx", ["План первого этажа"])

    report = _check(
        tmp_path,
        ifc=ifc,
        drawings=(DrawingSource(path=sheet, sheet_id="АР-1"),),
        technical_spec=_docx(tmp_path / "tz.docx", [_AREA_PHRASE]),
    )

    assert _found_small_room(report)
    assert any("лист.docx" in m for m in _messages(report, RULE_DOCUMENT_NOTHING_TO_CHECK))
    assert report.summary.passed is False


@pytest.mark.parametrize("suffix", [".docx", ".txt", "pasted"])
def test_requirement_nobody_understood_is_named(tmp_path: Path, suffix: str) -> None:
    ifc = _room_model(tmp_path / "model.ifc", area=30.0)
    unknown = "Лифты должны быть рассчитаны на перевозку мебели"
    lines = ["Требования заказчика", _AREA_PHRASE, unknown]
    if suffix == "pasted":
        source = RequirementSource(text="\n".join(lines))
    elif suffix == ".docx":
        source = RequirementSource(path=_docx(tmp_path / "tz.docx", lines))
    else:
        path = tmp_path / "tz.txt"
        path.write_text("\n".join(lines), encoding="utf-8")
        source = RequirementSource(path=path)

    report = _check(tmp_path, ifc=ifc, requirement=source)

    messages = _messages(report, RULE_DOCUMENT_PARTIAL)
    assert len(messages) == 1
    assert unknown in messages[0] and "Взято требований: 1" in messages[0]
    assert report.summary.error_count == 0
    assert report.summary.passed is False
    assert report.summary.outcome is PackageOutcome.BLOCKED


def test_sentences_of_one_word_paragraph_are_read_separately(tmp_path: Path) -> None:
    ifc = _room_model(tmp_path / "model.ifc")
    paragraph = f"Общие положения. {_AREA_PHRASE}. Минимальная высота балки — 300 мм."

    report = _check(tmp_path, ifc=ifc, requirement=_docx(tmp_path / "tz.docx", [paragraph]))

    assert _found_small_room(report)
    assert {"NetFloorArea", "Height"} <= {item.property_name for item in report.requirements}


def test_formula_without_a_saved_value_is_reported(tmp_path: Path) -> None:
    ifc = _room_model(tmp_path / "model.ifc", area=30.0)
    document = _xlsx(tmp_path / "tz.xlsx", [[_AREA_PHRASE], ["=1+1"]])

    report = _check(tmp_path, ifc=ifc, requirement=document)

    messages = _messages(report, RULE_DOCUMENT_PARTIAL)
    assert messages and "Формул без сохранённого значения: 1" in messages[0]
    assert report.summary.outcome is PackageOutcome.BLOCKED


@pytest.mark.parametrize("field", _FIELDS)
def test_requirement_in_a_pdf_is_checked(tmp_path: Path, field: str) -> None:
    document = _pdf(tmp_path / "Документ.pdf", ["Требования", _AREA_PHRASE])

    report = _check(tmp_path, ifc=_room_model(tmp_path / "m.ifc"), **{field: document})

    assert _found_small_room(report)
    places = [item.evidence_text or "" for item in report.requirements]
    assert any("страница 1" in place for place in places)


def test_requirement_wrapped_over_two_pdf_lines_is_checked(tmp_path: Path) -> None:
    lines = ["Помещение 101 должно иметь пло-", "щадь не менее 25 м2"]

    report = _check(
        tmp_path,
        ifc=_room_model(tmp_path / "m.ifc"),
        requirement=_pdf(tmp_path / "tz.pdf", lines),
    )

    assert _found_small_room(report)


def test_unreadable_pdf_is_named_and_the_rest_is_checked(tmp_path: Path) -> None:
    damaged = tmp_path / "битый.pdf"
    damaged.write_bytes(b"%PDF-1.7\nnot a document")
    cases = {
        "похоже на скан": _pdf(tmp_path / "скан.pdf", []),
        "PDF не открылся": damaged,
        "защищён паролем": _pdf(tmp_path / "закрыт.pdf", [_AREA_PHRASE], password="secret"),
    }
    model = _room_model(tmp_path / "m.ifc")
    for reason, document in cases.items():
        report = _check(
            tmp_path,
            ifc=model,
            requirement=RequirementSource(text=_AREA_PHRASE),
            technical_spec=document,
        )
        messages = _messages(report, RULE_DOCUMENT_UNREAD)
        assert len(messages) == 1
        assert reason in messages[0] and document.name in messages[0]
        assert _found_small_room(report)
        assert report.summary.passed is False


def test_rule_table_with_one_broken_row_is_checked_and_reported(tmp_path: Path) -> None:
    quantity = ("ifc-quantity", "IfcSpace", "101", "Qto_SpaceBaseQuantities", "NetFloorArea")
    rows: list[list[object]] = [
        ["R-1", *quantity, "≥", "25", "м2"],
        ["R-2", *quantity, "примерно", "25", "м2"],
    ]

    report = _check(
        tmp_path,
        ifc=_room_model(tmp_path / "m.ifc"),
        requirement=_xlsx(tmp_path / "Правила.xlsx", rows),
    )

    assert _found_small_room(report)
    messages = _messages(report, RULE_DOCUMENT_PARTIAL)
    assert len(messages) == 1
    assert "не удалось разобрать" in messages[0] and "R-2" in messages[0]


def test_empty_text_file_is_reported(tmp_path: Path) -> None:
    empty = tmp_path / "пусто.txt"
    empty.write_text(" \n", encoding="utf-8")

    report = _check(tmp_path, ifc=_room_model(tmp_path / "m.ifc"), technical_spec=empty)

    assert any("файл пустой" in message for message in _messages(report, RULE_DOCUMENT_UNREAD))


def test_missing_file_is_still_an_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        _check(tmp_path, ifc=_room_model(tmp_path / "m.ifc"), requirement=tmp_path / "нет.docx")


def test_malformed_rule_row_is_still_rejected(tmp_path: Path) -> None:
    document = tmp_path / "rules.txt"
    document.write_text(f"{_PIPE_ROW}\nR-2|IfcWall|FireRating\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Malformed requirement at line 2"):
        _check(tmp_path, ifc=_room_model(tmp_path / "m.ifc"), requirement=document)


def test_split_keeps_line_numbers() -> None:
    rules, prose = split_requirement_text(f"Введение\n{_PIPE_ROW}\n{_AREA_PHRASE}")

    assert rules.splitlines()[1] == _PIPE_ROW
    assert prose.splitlines()[2] == _AREA_PHRASE
    assert _PIPE_ROW not in prose


def test_binary_file_is_not_text() -> None:
    with pytest.raises(ValueError, match="binary"):
        decode_text_bytes(b"\x00\x01\x02\x03")


@pytest.mark.parametrize(
    ("raw", "words"),
    [
        ("sheet!Стены!R5C28", "лист «Стены», ячейка AB5"),
        ("table:2!R3C1", "таблица 2, строка 3, столбец 1"),
        ("paragraph:7", "абзац 7"),
        ("page:4", "страница 4"),
    ],
)
def test_places_are_described_in_words(raw: str, words: str) -> None:
    assert describe_provenance(raw) == words
