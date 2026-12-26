"""OfficeDocumentIngestor — native python-docx/openpyxl by default; Docling optional."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING

from aerobim.domain.document_intake import GAP_PREFIX, decode_text_bytes
from aerobim.domain.models import RequirementSource, SourceKind

if TYPE_CHECKING:
    from docx.table import Table

_TEXT_SUFFIXES = {".txt", ".md", ".csv"}
_NATIVE_DOCX = {".docx"}
_NATIVE_XLSX = {".xlsx", ".xlsm"}
_LEGACY_BINARY = {".doc", ".xls"}
_DOCLING_SUFFIXES = {".pptx", ".ppt", ".odt", ".ods"}
_OFFICE_SUFFIXES = _NATIVE_DOCX | _NATIVE_XLSX | _LEGACY_BINARY | _DOCLING_SUFFIXES

_MAX_OFFICE_BYTES = 25 * 1024 * 1024
_MAX_ZIP_MEMBERS = 512
_MAX_CELLS = 200_000
_MAX_DOCX_PARAGRAPHS = 50_000
_MAX_DOCX_TABLES = 2_000
_MAX_WORKSHEET_XML_BYTES = 64 * 1024 * 1024
_FORMULA_WITHOUT_VALUE = re.compile(rb"<f\b[^>]*(?:/>|>[^<]*</f>)\s*(?:<v\s*/>|<v></v>|</c>)")
_LEGACY_FAIL_MESSAGE = (
    "Legacy binary Office format not supported; convert to OOXML (.docx/.xlsx/.pptx). "
    "available_as_derived_input"
)


class OfficeDocumentIngestor:
    """Extract text from MS Office documents into RequirementSource with cell/para provenance."""

    def ingest(self, path: Path) -> RequirementSource:
        if not path.exists():
            raise FileNotFoundError(path)
        if path.stat().st_size > _MAX_OFFICE_BYTES:
            raise ValueError(f"Office file exceeds {_MAX_OFFICE_BYTES} bytes: {path.name}")

        suffix = path.suffix.lower()
        if suffix in _LEGACY_BINARY:
            raise RuntimeError(_LEGACY_FAIL_MESSAGE)

        text = self._load_text(path, suffix)
        kind = (
            SourceKind.TECHNICAL_SPECIFICATION
            if suffix in _OFFICE_SUFFIXES
            else SourceKind.STRUCTURED_TEXT
        )
        return RequirementSource(
            text=text,
            path=path,
            source_kind=kind,
            source_id=path.stem,
            doc_type=suffix.lstrip(".") or None,
        )

    def _load_text(self, path: Path, suffix: str) -> str:
        if suffix in _TEXT_SUFFIXES:
            return decode_text_bytes(path.read_bytes())
        if suffix in _NATIVE_DOCX:
            return self._ingest_docx(path)
        if suffix in _NATIVE_XLSX:
            return self._ingest_xlsx(path)
        if suffix in {".pptx", ".odt", ".ods"}:
            self._guard_zip_bomb(path)
        return self._ingest_via_docling(path, suffix)

    def _guard_zip_bomb(self, path: Path) -> None:
        if path.suffix.lower() not in {".docx", ".xlsx", ".xlsm", ".pptx", ".odt", ".ods"}:
            return
        from aerobim.core.security.zip_limits import ZipBombError, guard_office_archive

        try:
            guard_office_archive(
                path,
                max_file_bytes=_MAX_OFFICE_BYTES,
                max_members=_MAX_ZIP_MEMBERS,
            )
        except ZipBombError as exc:
            raise ValueError(str(exc)) from exc

    def _ingest_docx(self, path: Path) -> str:
        self._guard_zip_bomb(path)
        try:
            from docx import Document
            from docx.table import Table
        except ModuleNotFoundError as exc:
            raise RuntimeError(
                "python-docx is required for .docx ingest (core dependency)"
            ) from exc
        lines: list[str] = []
        paragraphs = tables = cells = 0
        # The order of the document keeps the title of a table right above it.
        for item in Document(str(path)).iter_inner_content():
            if isinstance(item, Table):
                tables += 1
                if tables > _MAX_DOCX_TABLES:
                    raise ValueError(f"DOCX exceeds {_MAX_DOCX_TABLES} tables")
                table_lines, table_cells = self._docx_table(item, tables)
                cells += table_cells
                if cells > _MAX_CELLS:
                    raise ValueError(f"DOCX exceeds {_MAX_CELLS} filled cells")
                lines.extend(table_lines)
                continue
            paragraphs += 1
            if paragraphs > _MAX_DOCX_PARAGRAPHS:
                raise ValueError(f"DOCX exceeds {_MAX_DOCX_PARAGRAPHS} paragraphs")
            if text := item.text.strip():
                lines.extend((f"# provenance: paragraph:{paragraphs}", text))
        return "\n".join(lines).strip()

    @staticmethod
    def _docx_table(table: Table, number: int) -> tuple[list[str], int]:
        lines: list[str] = []
        seen: set[object] = set()
        filled = 0
        for row_idx, row in enumerate(table.rows, start=1):
            for col_idx, cell in enumerate(row.cells, start=1):
                # A merged cell is listed once per grid position it covers.
                if cell._tc in seen:
                    continue
                seen.add(cell._tc)
                if text := cell.text.strip():
                    filled += 1
                    if filled > _MAX_CELLS:
                        raise ValueError(f"DOCX exceeds {_MAX_CELLS} filled cells")
                    lines.extend((f"# provenance: table:{number}!R{row_idx}C{col_idx}", text))
        return lines, filled

    def _ingest_xlsx(self, path: Path) -> str:
        self._guard_zip_bomb(path)
        try:
            from openpyxl import load_workbook
        except ModuleNotFoundError as exc:
            raise RuntimeError("openpyxl is required for .xlsx ingest (core dependency)") from exc
        workbook = load_workbook(path, read_only=True, data_only=True)
        lines: list[str] = []
        cells = 0
        try:
            for sheet_name in workbook.sheetnames:
                sheet = workbook[sheet_name]
                for row_idx, row in enumerate(sheet.iter_rows(values_only=True), start=1):
                    for col_idx, value in enumerate(row, start=1):
                        if value is None or str(value).strip() == "":
                            continue
                        cells += 1
                        if cells > _MAX_CELLS:
                            raise ValueError(f"Workbook exceeds {_MAX_CELLS} filled cells")
                        prov = f"sheet!{sheet_name}!R{row_idx}C{col_idx}"
                        lines.append(f"# provenance: {prov}")
                        lines.append(self._cell_text(value))
        finally:
            workbook.close()
        missing = self._formulas_without_value(path)
        if missing:
            lines.insert(
                0,
                f"{GAP_PREFIX} Формул без сохранённого значения: {missing}. Эти ячейки не "
                "прочитаны: откройте файл в Excel и сохраните его.",
            )
        return "\n".join(lines).strip()

    @staticmethod
    def _cell_text(value: object) -> str:
        # A computed 25.4 is stored as 25.400000000000002.
        return format(value, ".12g") if isinstance(value, float) else str(value).strip()

    @staticmethod
    def _formulas_without_value(path: Path) -> int:
        """Exporters write formulas and leave the value for Excel to compute."""

        from aerobim.core.security.zip_limits import read_zip_member_capped

        with zipfile.ZipFile(path) as archive:
            return sum(
                len(
                    _FORMULA_WITHOUT_VALUE.findall(
                        read_zip_member_capped(
                            archive, name, max_member_bytes=_MAX_WORKSHEET_XML_BYTES
                        )
                    )
                )
                for name in archive.namelist()
                if name.startswith("xl/worksheets/") and name.endswith(".xml")
            )

    def _ingest_via_docling(self, path: Path, suffix: str) -> str:
        try:
            from docling.document_converter import DocumentConverter
        except ModuleNotFoundError as exc:
            raise RuntimeError(
                f"Docling optional extra required for {suffix} "
                "(pip install aerobim-backend[docling]); "
                f"native path supports .docx/.xlsx only"
            ) from exc
        converter = DocumentConverter()
        result = converter.convert(str(path))
        return self._normalize_markdown(result.document.export_to_markdown())

    def _normalize_markdown(self, markdown: str) -> str:
        normalized_lines: list[str] = []
        for line in markdown.splitlines():
            stripped = line.strip()
            if not stripped:
                normalized_lines.append("")
                continue
            stripped = re.sub(r"^#+\s*", "", stripped)
            stripped = re.sub(r"^[-*+]\s*", "", stripped)
            stripped = stripped.replace(r"\_", "_")
            normalized_lines.append(stripped)
        return "\n".join(normalized_lines)


DoclingOfficeDocumentIngestor = OfficeDocumentIngestor

__all__ = ["DoclingOfficeDocumentIngestor", "OfficeDocumentIngestor", "_LEGACY_FAIL_MESSAGE"]
