"""Обычные файлы учебного комплекта: модель IFC, Word, Excel, CSV и листы PDF.

Ими пользуются тесты и испытание на подброшенных ошибках. Данных заказчиков здесь нет:
все размеры, марки и помещения придуманы.
"""

from __future__ import annotations

import atexit
from collections.abc import Mapping, Sequence
from functools import cache
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
from typing import Any, NamedTuple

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

Box = tuple[float, float, float, float, float, float]


class Item(NamedTuple):
    """Элемент учебной модели. Размеры в единицах файла: миллиметры и м²."""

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
    box: Box | None = None
    """Угол и размеры параллелепипеда в миллиметрах: x, y, z, длина, ширина, высота."""


def model_file(
    path: Path,
    items: Sequence[Item],
    *,
    schema: str = "IFC4",
    unit: str = "MILLIMETERS",
    project_name: str = "Проба",
    stable: bool = False,
) -> Path:
    """Записать модель. ``stable``: одинаковые исходные данные дают одинаковый файл."""

    import ifcopenshell.api

    run = ifcopenshell.api.run
    model = run("project.create_file", version=schema)
    project = run("root.create_entity", model, ifc_class="IfcProject", name=project_name)
    run("unit.assign_unit", model, length={"is_metric": True, "raw": unit})
    storey = run("root.create_entity", model, ifc_class="IfcBuildingStorey", name="Этаж 1")
    run("aggregate.assign_object", model, relating_object=project, products=[storey])
    zones: dict[str, Any] = {}
    body = _body(model) if any(item.box for item in items) else None
    for item in items:
        product = run("root.create_entity", model, ifc_class=item.ifc_class, name=item.name)
        if item.ifc_class == "IfcSpace":
            run("aggregate.assign_object", model, relating_object=storey, products=[product])
        else:
            run("spatial.assign_container", model, relating_structure=storey, products=[product])
        if item.box is not None:
            _solid(model, body, product, item.box)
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
    if stable:
        _same_every_time(model)
    model.write(str(path))
    return path


def _same_every_time(model: Any) -> None:
    """Номера элементов по порядку записи и дата, которая не зависит от часов."""

    from uuid import NAMESPACE_OID, uuid5

    from ifcopenshell.guid import compress

    for number, entity in enumerate(model.by_type("IfcRoot"), start=1):
        entity.GlobalId = compress(uuid5(NAMESPACE_OID, f"aerobim/{number}").hex)
    # Библиотека складывает эти списки из множеств, и их порядок зависит от памяти.
    for entity in [*model.by_type("IfcRelationship"), *model.by_type("IfcUnitAssignment")]:
        for name in ("RelatedElements", "RelatedObjects", "Units"):
            if members := getattr(entity, name, None):
                setattr(entity, name, sorted(members, key=lambda member: member.id()))
    model.header.file_name.time_stamp = "2026-12-24T00:00:00"


def _body(model: Any) -> Any:
    import ifcopenshell.api

    run = ifcopenshell.api.run
    space = run("context.add_context", model, context_type="Model")
    return run(
        "context.add_context",
        model,
        context_type="Model",
        context_identifier="Body",
        target_view="MODEL_VIEW",
        parent=space,
    )


def _solid(model: Any, body: Any, product: Any, box: Box) -> None:
    """Тело для просмотра в 3D. Сверка идёт по свойствам, а не по нему."""

    x, y, z, length, width, height = map(float, box)

    def axes(*point: float) -> Any:
        return model.createIfcAxis2Placement3D(model.createIfcCartesianPoint(point), None, None)

    middle = model.createIfcAxis2Placement2D(
        model.createIfcCartesianPoint((length / 2, width / 2)), None
    )
    profile = model.createIfcRectangleProfileDef("AREA", None, middle, length, width)
    up = model.createIfcDirection((0.0, 0.0, 1.0))
    solid = model.createIfcExtrudedAreaSolid(profile, axes(0.0, 0.0, 0.0), up, height)
    shape = model.createIfcShapeRepresentation(body, "Body", "SweptSolid", [solid])
    product.Representation = model.createIfcProductDefinitionShape(None, None, [shape])
    product.ObjectPlacement = model.createIfcLocalPlacement(None, axes(x, y, z))


def _quantity(model: Any, product: Any, name: str, values: Mapping[str, float]) -> None:
    import ifcopenshell.api

    quantities = ifcopenshell.api.run("pset.add_qto", model, product=product, name=name)
    ifcopenshell.api.run("pset.edit_qto", model, qto=quantities, properties=dict(values))


def _as_zone(model: Any, group: Any) -> Any:
    from ifcopenshell.util.schema import reassign_class

    return reassign_class(model, group, "IfcZone")


def _layers(model: Any, product: Any, thicknesses: Sequence[float]) -> None:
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
    """Строки становятся абзацами, списки строк становятся таблицами."""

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
    """Строки сверху вниз, а также надписи и линии в заданных местах листа."""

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
    """Начерченная таблица: название над ней, текст в клетках, линии вокруг них."""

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
    """Одна проверка на весь процесс: модели распознавания загружаются один раз."""

    store = TemporaryDirectory(prefix="aerobim-package-files-")
    atexit.register(store.cleanup)
    settings = Settings(
        application_name="package-files",
        environment="test",
        host="127.0.0.1",
        port=8080,
        storage_dir=Path(store.name),
        debug=True,
        api_bearer_token=token_hex(16),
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
    requirement: Path | RequirementSource | None = None,
    technical_spec: Path | RequirementSource | None = None,
    calculation: Path | RequirementSource | None = None,
) -> ValidationReport:
    """Проверить комплект из этих файлов так же, как его проверяет программа."""

    sheets = tuple(
        sheet if isinstance(sheet, DrawingSource) else DrawingSource(path=sheet, sheet_id="АР-1")
        for sheet in drawings
    )
    return _use_case().execute(
        ValidationRequest(
            request_id="package-files",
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
            requirement_source=(
                _source(requirement, SourceKind.STRUCTURED_TEXT) or RequirementSource()
            ),
            technical_spec_source=_source(technical_spec, SourceKind.TECHNICAL_SPECIFICATION),
            calculation_source=_source(calculation, SourceKind.CALCULATION),
        )
    )


def _source(
    document: Path | RequirementSource | None, kind: SourceKind
) -> RequirementSource | None:
    if document is None or isinstance(document, RequirementSource):
        return document
    return RequirementSource(path=document, source_kind=kind)


def messages_of(report: ValidationReport, rule_id: str) -> list[str]:
    return [issue.message for issue in report.issues if issue.rule_id == rule_id]
