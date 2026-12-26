"""Reads the text documents of a package: Word, Excel, PDF and plain text.

A file that cannot be read stays in the package as an unread document with a
reason. It never rejects the other files and never counts as checked.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from aerobim.application.services.confidence_scorer import score_confidence
from aerobim.domain.clause_check import DocumentClause
from aerobim.domain.document_cells import (
    TextCell,
    cells_from_delimited_text,
    cells_from_text,
    text_from_page_cells,
)
from aerobim.domain.document_intake import (
    DocumentReading,
    DocumentRole,
    decode_text_bytes,
    document_reading_issue,
    gaps_of,
    has_broken_rule_row,
    locations_by_line,
    one_sentence_per_line,
    rule_rows_from_cells,
    split_requirement_text,
    unparsed_requirements,
)
from aerobim.domain.mark_callouts import scan_callouts
from aerobim.domain.mark_tables import TableFact, scan_tables
from aerobim.domain.models import (
    CapabilityState,
    CapabilityStatus,
    ParsedRequirement,
    RequirementSource,
    ValidationIssue,
    ValidationRequest,
)
from aerobim.domain.ports import (
    NarrativeRuleSynthesizer,
    OfficeDocumentIngestor,
    PdfTextReader,
    RequirementExtractor,
)
from aerobim.domain.requirement_clauses import (
    RequirementClause,
    read_clauses,
    requirement_of,
)

_logger = logging.getLogger("aerobim.analyze")

OFFICE_SUFFIXES = frozenset(
    {".docx", ".xlsx", ".xlsm", ".pptx", ".doc", ".xls", ".odt", ".ods"},
)
_DELIMITED_SUFFIXES = frozenset({".csv", ".tsv"})
_PLAIN_TEXT_SUFFIXES = frozenset({"", ".txt", ".md"}) | _DELIMITED_SUFFIXES
_ENGINES = {".docx": "python-docx", ".xlsx": "openpyxl", ".xlsm": "openpyxl", ".pdf": "pdfium"}
_WORD = "Откройте его в Word и сохраните заново как .docx."
_EXCEL = "Откройте его в Excel и сохраните заново как .xlsx."
_ADVICE = {
    ".doc": _WORD,
    ".docx": _WORD,
    ".odt": _WORD,
    ".rtf": _WORD,
    ".xls": _EXCEL,
    ".xlsx": _EXCEL,
    ".xlsm": _EXCEL,
    ".ods": _EXCEL,
    ".pptx": "Сохраните его как PDF.",
    ".pdf": "Нужен PDF, в котором текст можно выделить мышью, или файл Word.",
}
_DEFAULT_ADVICE = "Подойдут файлы .docx, .xlsx, .pdf и .txt."
_OLE_MAGIC = b"\xd0\xcf\x11\xe0"
# Shorter fragments are table captions and numbers. No requirement fits in them.
_PROSE_LINE = re.compile(r"[^\W\d_]{3,}.*\s.*\S")
_MIN_PROSE_CHARS = 12
_PASTED = "вставленный текст"


@dataclass(frozen=True)
class PackageDocument:
    """A document of the package after reading. ``source.text`` holds what was read."""

    role: DocumentRole
    source: RequirementSource
    reading: DocumentReading | None = None
    """None when nothing was submitted, or when another check owns the file."""
    cells: tuple[TextCell, ...] = ()
    structured: bool = False
    """The file has cells or places of its lines: Word, Excel, PDF and CSV."""
    facts: tuple[TableFact, ...] = ()
    """Thicknesses, areas and counts that the tables of the file state for marks."""
    callouts: tuple[TableFact, ...] = ()
    """Thicknesses written beside the marks of a sheet, outside its tables."""
    clauses: tuple[DocumentClause, ...] = ()
    """Sentences understood in full. The model is checked against them."""

    @property
    def unread(self) -> bool:
        return self.reading is not None and not self.reading.read


@dataclass(frozen=True)
class PackageDocuments:
    request: ValidationRequest
    documents: tuple[PackageDocument, ...] = ()
    capability: CapabilityStatus | None = None

    def unread(self, role: DocumentRole) -> bool:
        return any(item.unread for item in self.documents if item.role is role)


@dataclass(frozen=True)
class DocumentRequirements:
    structured: tuple[ParsedRequirement, ...]
    synthesized: tuple[ParsedRequirement, ...]
    documents: tuple[PackageDocument, ...]


@dataclass(frozen=True)
class _Taken:
    """What one document gave, and what it contains besides that."""

    rules: list[ParsedRequirement]
    sentences: list[ParsedRequirement]
    clauses: tuple[DocumentClause, ...] = ()
    unparsed: tuple[tuple[str, str], ...] = ()
    gaps: tuple[str, ...] = ()


class PackageDocumentReader:
    def __init__(
        self,
        *,
        requirement_extractor: RequirementExtractor,
        narrative_rule_synthesizer: NarrativeRuleSynthesizer,
        office_document_ingestor: OfficeDocumentIngestor | None = None,
        pdf_text_reader: PdfTextReader | None = None,
    ) -> None:
        self._requirement_extractor = requirement_extractor
        self._narrative_rule_synthesizer = narrative_rule_synthesizer
        self._office_document_ingestor = office_document_ingestor
        self._pdf_text_reader = pdf_text_reader

    def read(self, request: ValidationRequest) -> PackageDocuments:
        sources: list[tuple[DocumentRole, RequirementSource]] = [
            (DocumentRole.REQUIREMENT, request.requirement_source)
        ]
        if request.technical_spec_source is not None:
            sources.append((DocumentRole.TECHNICAL_SPEC, request.technical_spec_source))
        if request.calculation_source is not None:
            sources.append((DocumentRole.CALCULATION, request.calculation_source))
        sources.extend((DocumentRole.OTHER, source) for source in request.other_documents)
        sheets: list[RequirementSource] = []
        for drawing in request.drawing_sources:
            if drawing.path is None:
                continue
            source = RequirementSource(path=drawing.path, source_id=drawing.sheet_id)
            if drawing.path.suffix.lower() in OFFICE_SUFFIXES:
                sources.append((DocumentRole.DRAWING, source))
            elif drawing.path.suffix.lower() == ".pdf" and drawing.path.exists():
                sheets.append(source)

        pages = self._read_pdfs([*(source for _role, source in sources), *sheets])
        documents = (
            *(self._read_one(role, source, pages) for role, source in sources),
            *(_sheet(source, pages) for source in sheets),
        )
        by_role = {item.role: item.source for item in documents if not item.unread}
        return PackageDocuments(
            request=replace(
                request,
                requirement_source=by_role.get(
                    DocumentRole.REQUIREMENT, request.requirement_source
                ),
                technical_spec_source=by_role.get(
                    DocumentRole.TECHNICAL_SPEC, request.technical_spec_source
                ),
                calculation_source=by_role.get(
                    DocumentRole.CALCULATION, request.calculation_source
                ),
            ),
            documents=documents,
            capability=_office_capability(documents),
        )

    def requirements(self, package: PackageDocuments) -> DocumentRequirements:
        """Rules and sentences of the documents, with the place each one came from."""

        structured: list[ParsedRequirement] = []
        synthesized: list[ParsedRequirement] = []
        documents: list[PackageDocument] = []
        for document in map(_with_tables, package.documents):
            if document.unread or document.role is DocumentRole.DRAWING:
                documents.append(document)
                continue
            if document.structured:
                taken = self._from_placed_text(document)
            elif document.role in (DocumentRole.REQUIREMENT, DocumentRole.OTHER):
                taken = self._from_plain_requirement(document)
            else:
                taken = self._sentences(document.source)
            structured.extend(taken.rules)
            synthesized.extend(taken.sentences)
            reading = document.reading
            if reading is not None:
                reading = replace(
                    reading,
                    rules_found=len(taken.rules) + len(taken.sentences),
                    unparsed=taken.unparsed,
                    gaps=(*reading.gaps, *taken.gaps),
                )
            documents.append(replace(document, reading=reading, clauses=taken.clauses))
        return DocumentRequirements(tuple(structured), tuple(synthesized), tuple(documents))

    @staticmethod
    def issues(documents: Sequence[PackageDocument]) -> tuple[ValidationIssue, ...]:
        """What the report says about each document.

        Plain text that was understood in full adds nothing to the report: its
        rules speak for it. The load check reports a calculation table by itself.
        """

        issues: list[ValidationIssue] = []
        for document in documents:
            reading = document.reading
            if reading is None:
                continue
            plain = reading.read and not document.structured
            covered = reading.understood or document.role is DocumentRole.CALCULATION
            if plain and covered and not (reading.unparsed or reading.gaps):
                continue
            issues.append(document_reading_issue(reading))
        return tuple(issues)

    def _read_pdfs(
        self, sources: Sequence[RequirementSource]
    ) -> dict[Path, tuple[TextCell, ...] | Exception]:
        paths = [
            source.path
            for source in sources
            if source.path is not None
            and not source.text.strip()
            and source.path.suffix.lower() == ".pdf"
        ]
        for path in paths:
            if not path.exists():
                raise FileNotFoundError(path)
        if not paths or self._pdf_text_reader is None:
            return {}
        return dict(zip(paths, self._pdf_text_reader.read_many(paths), strict=True))

    def _read_one(
        self,
        role: DocumentRole,
        source: RequirementSource,
        pages: dict[Path, tuple[TextCell, ...] | Exception],
    ) -> PackageDocument:
        path = source.path
        if path is None or source.text.strip():
            # Never fabricate read=True for an uninspected disk file when inline text shadowed it.
            name = "" if source.text.strip() else (path.name if path is not None else "")
            pasted = DocumentReading(role=role, name=name, read=True)
            return PackageDocument(
                role=role, source=source, reading=pasted if source.text.strip() else None
            )
        if not path.exists():
            raise FileNotFoundError(path)
        suffix = path.suffix.lower()
        if suffix == ".json":
            return PackageDocument(role=role, source=source)
        if suffix == ".pdf":
            return self._placed_pdf(role, source, path, pages.get(path))
        if suffix in OFFICE_SUFFIXES:
            return self._placed_office(role, source, path)
        if suffix not in _PLAIN_TEXT_SUFFIXES:
            return _unread(role, source, path, f"формат {suffix} программа не читает")
        if path.stat().st_size > 25 * 1024 * 1024:
            return _unread(role, source, path, "файл слишком большой")
        try:
            text = decode_text_bytes(path.read_bytes())
        except ValueError:
            return _unread(role, source, path, "внутри не текст")
        if not text.strip():
            return _unread(role, source, path, "файл пустой")
        cells = cells_from_delimited_text(text) if suffix in _DELIMITED_SUFFIXES else ()
        return PackageDocument(
            role=role,
            source=replace(source, text=text),
            reading=DocumentReading(role=role, name=path.name, read=True),
            cells=cells,
            structured=bool(cells),
        )

    def _placed_office(
        self, role: DocumentRole, source: RequirementSource, path: Path
    ) -> PackageDocument:
        if self._office_document_ingestor is None:
            return _unread(role, source, path, "чтение Word и Excel не подключено")
        try:
            text = self._office_document_ingestor.ingest(path).text
        except FileNotFoundError:
            raise
        except Exception as exc:
            _logger.warning("Document was not read: %s (%s)", path.suffix, type(exc).__name__)
            return _unread(role, source, path, _office_failure(path, exc))
        if not text.strip():
            return _unread(role, source, path, "в файле нет текста")
        return PackageDocument(
            role=role,
            source=replace(source, text=text),
            reading=DocumentReading(role=role, name=path.name, read=True, gaps=gaps_of(text)),
            cells=cells_from_text(text),
            structured=True,
        )

    def _placed_pdf(
        self,
        role: DocumentRole,
        source: RequirementSource,
        path: Path,
        cells: tuple[TextCell, ...] | Exception | None,
    ) -> PackageDocument:
        if cells is None:
            return _unread(role, source, path, "чтение PDF не подключено")
        if isinstance(cells, PermissionError):
            return _unread(role, source, path, "файл защищён паролем")
        if isinstance(cells, Exception):
            return _unread(role, source, path, "PDF не открылся")
        if not cells:
            return _unread(role, source, path, "в PDF нет текста, похоже на скан")
        return PackageDocument(
            role=role,
            source=replace(source, text=text_from_page_cells(cells)),
            reading=DocumentReading(role=role, name=path.name, read=True),
            cells=cells,
            structured=True,
        )

    def _from_placed_text(self, document: PackageDocument) -> _Taken:
        source = document.source
        text = one_sentence_per_line(source.text)
        places = locations_by_line(text)
        rule_text, prose = split_requirement_text(text)
        rows = [(line, places.get(line, "")) for line in rule_text.splitlines() if line.strip()]
        rows.extend(rule_rows_from_cells(document.cells))
        rules: list[ParsedRequirement] = []
        broken: list[str] = []
        for row, place in rows:
            try:
                found = self._rules(replace(source, text=row))
            except ValueError:
                broken.append(f"«{row}»" + (f" ({place})" if place else ""))
                continue
            rules.extend(_with_place(rule, place) for rule in found)
        taken = self._sentences(replace(source, text=_requirement_sentences(prose)), places)
        gaps = (f"Строки правил, которые не удалось разобрать: {'; '.join(broken)}.",)
        return replace(taken, rules=rules, gaps=gaps if broken else ())

    def _from_plain_requirement(self, document: PackageDocument) -> _Taken:
        source = document.source
        try:
            return _Taken(list(self._requirement_extractor.extract(source)), [])
        except ValueError:
            is_markdown = source.path is not None and source.path.suffix.lower() == ".md"
            if not source.text.strip() or (not is_markdown and has_broken_rule_row(source.text)):
                raise
        rule_text, prose = split_requirement_text(source.text)
        rules = self._rules(replace(source, text=rule_text))
        return replace(self._sentences(replace(source, text=prose)), rules=rules)

    def _rules(self, source: RequirementSource) -> list[ParsedRequirement]:
        if not source.text.strip():
            return []
        return list(self._requirement_extractor.extract(source))

    def _sentences(
        self, source: RequirementSource, places: Mapping[str, str] | None = None
    ) -> _Taken:
        """Requirements of a text. ``places`` tells where each line stands in the file."""

        if not source.text.strip() and (source.path is None or source.path.suffix != ".json"):
            return _Taken([], [])
        places = places or {}
        scan = read_clauses(source.text)
        clauses = _document_clauses(scan.clauses, source, places)
        found: list[ParsedRequirement] = []
        if scan.rest.strip() or not source.text.strip():
            found = list(
                self._narrative_rule_synthesizer.synthesize(replace(source, text=scan.rest))
            )
        # A pattern that skipped a word of its sentence knows no limits: «стены
        # лестничных клеток» became a demand for every wall. A person decides then.
        blind = [rule for rule in found if rule.evidence_text and not rule.target_ref]
        named = [rule for rule in found if rule not in blind]
        quotes = [str(rule.evidence_text).strip() for rule in blind]
        missed = dict.fromkeys([*_unparsed(scan.rest, named), *quotes])
        return _Taken(
            rules=[],
            sentences=[
                *(clause.requirement for clause in clauses),
                *(_with_place(rule, places.get(rule.evidence_text or "")) for rule in named),
            ],
            clauses=clauses,
            unparsed=tuple((line, places.get(line, "")) for line in missed),
        )


def _document_clauses(
    clauses: Sequence[RequirementClause], source: RequirementSource, places: Mapping[str, str]
) -> tuple[DocumentClause, ...]:
    prefix = (source.source_id or source.source_kind.value).replace(" ", "-")
    document = source.path.name if source.path is not None else _PASTED
    used: Counter[str] = Counter()
    found: list[DocumentClause] = []
    for clause in clauses:
        rule_id = f"{prefix}-{clause.quantity}-{clause.line:03d}"
        used[rule_id] += 1
        if used[rule_id] > 1:
            rule_id = f"{rule_id}-{used[rule_id]}"
        place = places.get(clause.text, "")
        requirement = _with_place(requirement_of(clause, source, rule_id=rule_id), place)
        requirement = replace(requirement, confidence=score_confidence(requirement))
        found.append(DocumentClause(clause, requirement, document, place))
    return tuple(found)


def _sheet(
    source: RequirementSource, pages: dict[Path, tuple[TextCell, ...] | Exception]
) -> PackageDocument:
    """A PDF drawing: only its tables are taken, the drawing pipeline reads the rest."""

    cells = pages.get(source.path) if source.path is not None else None
    if not isinstance(cells, tuple):
        return PackageDocument(role=DocumentRole.DRAWING, source=source)
    placed = tuple(
        replace(cell, zone=replace(cell.zone, sheet_id=source.source_id)) if cell.zone else cell
        for cell in cells
    )
    return PackageDocument(role=DocumentRole.DRAWING, source=source, cells=placed)


def _with_tables(document: PackageDocument) -> PackageDocument:
    path = document.source.path
    if not document.cells or path is None:
        return document
    scan = scan_tables(document.cells, document=path.name)
    callouts: tuple[TableFact, ...] = ()
    reading = document.reading
    if document.role is DocumentRole.DRAWING:
        callouts = scan_callouts(document.cells, document=path.name)
        if reading is None and scan.gaps:
            reading = DocumentReading(
                role=document.role, name=path.name, read=True, tables_only=True
            )
    if reading is not None:
        reading = replace(
            reading, table_rows_found=len(scan.facts), gaps=(*reading.gaps, *scan.gaps)
        )
    return replace(document, facts=scan.facts, callouts=callouts, reading=reading)


def _unparsed(text: str, requirements: Iterable[ParsedRequirement]) -> tuple[str, ...]:
    """Requirement-like lines without a rule.

    A synthesizer that does not quote the line it used cannot be measured, so
    nothing is claimed about its coverage.
    """

    lines = {line.strip() for line in text.splitlines()}
    raw_quoted = Counter((requirement.evidence_text or "").strip() for requirement in requirements)
    if "" in raw_quoted:
        return ()
    matched = Counter({key: count for key, count in raw_quoted.items() if key in lines})
    if raw_quoted and not matched:
        return ()
    return unparsed_requirements(text, matched)


def _requirement_sentences(text: str) -> str:
    """Drop captions and numbers, keep line numbers."""

    return "\n".join(
        line if len(line.strip()) >= _MIN_PROSE_CHARS and _PROSE_LINE.search(line) else ""
        for line in text.splitlines()
    )


def _with_place(requirement: ParsedRequirement, place: str | None) -> ParsedRequirement:
    if not place:
        return requirement
    evidence = requirement.evidence_text or requirement.rule_id
    return replace(requirement, evidence_text=f"{evidence} ({place})")


def _unread(
    role: DocumentRole, source: RequirementSource, path: Path, reason: str
) -> PackageDocument:
    return PackageDocument(
        role=role,
        source=source,
        reading=DocumentReading(
            role=role,
            name=path.name,
            read=False,
            reason=reason,
            advice=_ADVICE.get(path.suffix.lower(), _DEFAULT_ADVICE),
        ),
    )


def _office_failure(path: Path, exc: Exception) -> str:
    suffix = path.suffix.lower()
    if suffix in {".doc", ".xls"}:
        return f"это старый формат {suffix}"
    if isinstance(exc, RuntimeError):
        return f"формат {suffix} программа не читает"
    if isinstance(exc, ValueError) and "exceeds" in str(exc):
        return "файл слишком большой"
    with path.open("rb") as handle:
        if handle.read(4) == _OLE_MAGIC:
            return "файл защищён паролем или сохранён в старом формате"
    return "файл повреждён или внутри не документ Word и не книга Excel"


def _office_capability(documents: Sequence[PackageDocument]) -> CapabilityStatus | None:
    """State of Word, Excel and PDF reading for the capability table of the report."""

    done: list[str] = []
    failed: list[str] = []
    for document in documents:
        path = document.source.path
        if document.reading is None or path is None:
            continue
        suffix = path.suffix.lower()
        if document.unread:
            failed.append(f"{suffix.lstrip('.') or 'text'}: {document.reading.reason}")
        elif document.structured and suffix not in _DELIMITED_SUFFIXES:
            done.append(f"{suffix.lstrip('.')} via {_ENGINES.get(suffix, 'docling')}")
    if failed:
        return CapabilityStatus(
            CapabilityState.NOT_VERIFIED,
            "office_ingest: document not read; " + "; ".join(dict.fromkeys(failed)),
        )
    if done:
        return CapabilityStatus(
            CapabilityState.OK, "office_ingest:" + "; ".join(dict.fromkeys(done))
        )
    return None


__all__ = [
    "DocumentRequirements",
    "OFFICE_SUFFIXES",
    "PackageDocument",
    "PackageDocumentReader",
    "PackageDocuments",
]
