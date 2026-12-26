"""Ordinary customer files for tests: models, Word, Excel, CSV and PDF sheets."""

from __future__ import annotations

import atexit
from collections.abc import Mapping, Sequence
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

from aerobim.application.use_cases.analyze_project_package import AnalyzeProjectPackageUseCase
from aerobim.core.config.settings import Settings
from aerobim.core.di.tokens import Tokens
from aerobim.domain.models import (
    DrawingSource,
    RequirementSource,
    SourceKind,
    ValidationReport,
    ValidationRequest,
)
from aerobim.infrastructure.di.bootstrap import bootstrap_container


class Item(NamedTuple):
    """An element of a test model. Sizes are in the units of the file: mm and m²."""

    ifc_class: str
    name: str | None = None
    mark: str | None = None
    width: float | None = None
    layers: tuple[float, ...] = ()
    area: float | None = None
    type_name: str | None = None
    properties: Mapping[str, Mapping[str, object]] | None = None
    quantities: Mapping[str, Mapping[str, float]] | None = None
    attributes: Mapping[str, object] | None = None
    material: str | None = None
    zone: str | None = None


def model_file(
    path: Path, items: Sequence[Item], *, schema: str = "IFC4", unit: str = "MILLIMETERS"
) -> Path:
    import ifcopenshell.api

    run = ifcopenshell.api.run
    model = run("project.create_file", version=schema)
    project = run("root.create_entity", model, ifc_class="IfcProject", name="Проба")
    run("unit.assign_unit", model, length={"is_metric": True, "raw": unit})
    storey = run("root.create_entity", model, ifc_class="IfcBuildingStorey", name="Этаж 1")
    run("aggregate.assign_object", model, relating_object=project, products=[storey])
    zones: dict[str, object] = {}
    for item in items:
        product = run("root.create_entity", model, ifc_class=item.ifc_class, name=item.name)
        if item.ifc_class == "IfcSpace":
            run("aggregate.assign_object", model, relating_object=storey, products=[product])
        else:
            run("spatial.assign_container", model, relating_structure=storey, products=[product])
        if item.mark is not None:
            texts = run("pset.add_pset", model, product=product, name="Текст")
            run("pset.edit_pset", model, pset=texts, properties={"Марка": item.mark})
        if item.width is not None:
            _quantity(model, product, "Qto_WallBaseQuantities", {"Width": item.width})
        if item.area is not None:
            _quantity(model, product, "Qto_SpaceBaseQuantities", {"NetFloorArea": item.area})
        if item.layers:
            _layers(model, product, item.layers)
        if item.type_name is not None:
            type_class = f"{item.ifc_class}Type"
            kind = run("root.create_entity", model, ifc_class=type_class, name=item.type_name)
            run("type.assign_type", model, related_objects=[product], relating_type=kind)
        for name, properties in (item.properties or {}).items():
            texts = run("pset.add_pset", model, product=product, name=name)
            run("pset.edit_pset", model, pset=texts, properties=dict(properties))
        for name, quantities in (item.quantities or {}).items():
            _quantity(model, product, name, quantities)
        if item.attributes:
            attributes = dict(item.attributes)
            run("attribute.edit_attributes", model, product=product, attributes=attributes)
        if item.material is not None:
            material = run("material.add_material", model, name=item.material)
            run("material.assign_material", model, products=[product], material=material)
        if item.zone is not None:
            if item.zone not in zones:
                zones[item.zone] = run("group.add_group", model, name=item.zone)
                zones[item.zone] = _as_zone(model, zones[item.zone])
            run("group.assign_group", model, products=[product], group=zones[item.zone])
    model.write(str(path))
    return path


def _quantity(model: object, product: object, name: str, values: Mapping[str, float]) -> None:
    import ifcopenshell.api

    quantities = ifcopenshell.api.run("pset.add_qto", model, product=product, name=name)
    ifcopenshell.api.run("pset.edit_qto", model, qto=quantities, properties=dict(values))


def _as_zone(model: object, group: object) -> object:
    from ifcopenshell.util.schema import reassign_class

    return reassign_class(model, group, "IfcZone")


def _layers(model: object, product: object, thicknesses: Sequence[float]) -> None:
    import ifcopenshell.api

    run = ifcopenshell.api.run
    layer_set = run(
        "material.add_material_set", model, name="Состав", set_type="IfcMaterialLayerSet"
    )
    for thickness in thicknesses:
        material = run("material.add_material", model, name="Слой")
        layer = run("material.add_layer", model, layer_set=layer_set, material=material)
        run("material.edit_layer", model, layer=layer, attributes={"LayerThickness": thickness})
    run(
        "material.assign_material",
        model,
        products=[product],
        type="IfcMaterialLayerSet",
        material=layer_set,
    )


def xlsx_file(path: Path, rows: Sequence[Sequence[object]], *, title: str = "Лист1") -> Path:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = title
    for row in rows:
        sheet.append(list(row))
    book.save(path)
    return path


def docx_file(path: Path, parts: Sequence[str | Sequence[Sequence[object]]]) -> Path:
    """Paragraphs, and tables given as lists of rows."""

    from docx import Document

    document = Document()
    for part in parts:
        if isinstance(part, str):
            document.add_paragraph(part)
            continue
        table = document.add_table(rows=len(part), cols=len(part[0]))
        for row, values in enumerate(part):
            for column, value in enumerate(values):
                table.cell(row, column).text = str(value)
    document.save(str(path))
    return path


def csv_file(path: Path, rows: Sequence[Sequence[object]], *, encoding: str = "cp1251") -> Path:
    text = "\n".join(";".join(map(str, row)) for row in rows)
    path.write_bytes(text.encode(encoding))
    return path


def pdf_file(
    path: Path,
    lines: Sequence[str] = (),
    *,
    texts: Sequence[tuple[float, float, str]] = (),
    rulings: Sequence[tuple[float, float, float, float]] = (),
    password: str | None = None,
) -> Path:
    """Lines from the top left corner, and texts and rulings at given places."""

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen.canvas import Canvas

    from aerobim.presentation.http.report_pdf import _FONT_PATH

    pdfmetrics.registerFont(TTFont("CustomerSans", str(_FONT_PATH)))
    canvas = Canvas(str(path), pagesize=A4, encrypt=password)
    canvas.setFont("CustomerSans", 11)
    for number, line in enumerate(lines):
        canvas.drawString(60, 760 - 14 * number, line)
    for x, y, text in texts:
        canvas.drawString(x, y, text)
    for ruling in rulings:
        canvas.line(*ruling)
    canvas.rect(50, 50, 200, 100)
    canvas.showPage()
    canvas.save()
    return path


def pdf_table(
    path: Path,
    title: str,
    rows: Sequence[Sequence[str]],
    *,
    widths: Sequence[float],
    top: float = 700.0,
    more: Sequence[tuple[float, float, str]] = (),
) -> Path:
    """A drawn table: the title above it, text in the cells and lines around them."""

    left, height = 60.0, 20.0
    edges = [left]
    for width in widths:
        edges.append(edges[-1] + width)
    bottom = top - height * len(rows)
    texts = [(left + 40, top + 8, title)]
    texts.extend(
        (edges[column] + 4, top - height * (row + 1) + 6, value)
        for row, values in enumerate(rows)
        for column, value in enumerate(values)
        if value
    )
    rulings = [(x, bottom, x, top) for x in edges]
    rulings.extend(
        (left, top - height * row, edges[-1], top - height * row) for row in range(len(rows) + 1)
    )
    return pdf_file(path, texts=[*texts, *more], rulings=rulings)


@cache
def _use_case() -> AnalyzeProjectPackageUseCase:
    """One use case for all tests of a process: it loads the recognition models once."""

    store = TemporaryDirectory(prefix="aerobim-customer-files-")
    atexit.register(store.cleanup)
    settings = Settings(
        application_name="customer-files",
        environment="test",
        host="127.0.0.1",
        port=8080,
        storage_dir=Path(store.name),
        debug=True,
        api_bearer_token="secret-token",
        allow_anonymous_dev=False,
    )
    use_case = bootstrap_container(settings).resolve(Tokens.ANALYZE_PROJECT_PACKAGE_USE_CASE)
    assert isinstance(use_case, AnalyzeProjectPackageUseCase)
    return use_case


def check_package(
    *,
    ifc: Path | None,
    drawings: Sequence[Path | DrawingSource] = (),
    others: Sequence[Path] = (),
    revision: str | None = None,
    **documents: Path | RequirementSource,
) -> ValidationReport:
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
    sheets = tuple(
        sheet if isinstance(sheet, DrawingSource) else DrawingSource(path=sheet, sheet_id="АР-1")
        for sheet in drawings
    )
    return _use_case().execute(
        ValidationRequest(
            request_id="customer-files",
            ifc_path=ifc,
            other_documents=tuple(
                RequirementSource(
                    path=path,
                    source_kind=SourceKind.TECHNICAL_SPECIFICATION,
                    source_id=f"document-{number}",
                )
                for number, path in enumerate(others, start=1)
            ),
            drawing_sources=sheets,
            revision=revision,
            **sources,
        )
    )


def messages_of(report: ValidationReport, rule_id: str) -> list[str]:
    return [issue.message for issue in report.issues if issue.rule_id == rule_id]
