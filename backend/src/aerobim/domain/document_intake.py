"""What was read from an ordinary project document, and what was not.

Customers send Word, Excel, PDF and Notepad files, not pipe-separated rows. A
file that cannot be read, or that holds nothing to check, is named in the
report: silence about a document reads as approval of it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from aerobim.domain.document_cells import (
    PROVENANCE_PREFIX,
    TextCell,
    describe_provenance,
    rows_of_cells,
)
from aerobim.domain.models import FindingCategory, RuleScope, Severity, ValidationIssue

DOCUMENT_RULE_PREFIX = "AEROBIM-DOC-"
RULE_DOCUMENT_UNREAD = "AEROBIM-DOC-UNREAD"
RULE_DOCUMENT_NOTHING_TO_CHECK = "AEROBIM-DOC-NOTHING-TO-CHECK"
RULE_DOCUMENT_PARTIAL = "AEROBIM-DOC-PARTIAL"
RULE_DOCUMENT_READ = "AEROBIM-DOC-READ"

# Findings that mean "a submitted document, or a part of it, stayed unchecked".
# The package outcome is BLOCKED while one of them is present: what nobody
# checked is missing evidence.
DOCUMENT_BLOCKING_RULES = frozenset(
    {RULE_DOCUMENT_UNREAD, RULE_DOCUMENT_NOTHING_TO_CHECK, RULE_DOCUMENT_PARTIAL}
)

MIN_RULE_COLUMNS = 5
_RULE_CLASS = re.compile(r"^ifc[a-z]{3,}$", re.IGNORECASE)
_RULE_SCOPES = frozenset(scope.value for scope in RuleScope) | {"property", "quantity", "drawing"}
GAP_PREFIX = "# gap:"

_SENTENCE_BREAK = re.compile(r"(?<!\d\.)(?<=[.;!?])\s+(?=[A-ZА-ЯЁ«\"])")
_UNITS = r"(?:мкм|мм|см|м2|м²|м3|м³|м|кв\.\s?м|кг|т|кН|МПа|кПа|Вт|дБ|%|°)"
_REQUIREMENT_LIKE = re.compile(
    r"\b(?:долж(?:ен|на|но|ны)|следует|необходимо|предусмотреть|обеспечить|требуется"
    r"|не\s+(?:менее|более|ниже|выше|допуска\w+|превыша\w+)|минимальн\w+|максимальн\w+"
    r"|shall|must|at\s+least|no\s+(?:less|more)\s+than)\b"
    r"|[≥≤]"
    rf"|(?:[—–:-]|\bот|\bдо)\s*\d+(?:[.,]\d+)?\s*{_UNITS}(?!\w)"
    r"|[—–:-]\s*(?:REI|EI|RE|E|R)\s?\d{2,3}\b",
    re.IGNORECASE,
)
_QUOTES_SHOWN = 3
_QUOTE_LENGTH = 110


class DocumentRole(StrEnum):
    REQUIREMENT = "requirement"
    TECHNICAL_SPEC = "technical-spec"
    CALCULATION = "calculation"
    OTHER = "document"
    DRAWING = "drawing"


_ROLE_LABELS: dict[DocumentRole, str] = {
    DocumentRole.REQUIREMENT: "требования",
    DocumentRole.TECHNICAL_SPEC: "спецификация",
    DocumentRole.CALCULATION: "расчёт",
    DocumentRole.OTHER: "документ",
    DocumentRole.DRAWING: "чертёж",
}


@dataclass(frozen=True)
class DocumentReading:
    """One submitted document: whether it was read and how much of it was understood."""

    role: DocumentRole
    name: str
    """File name. Empty for text pasted into the form."""
    read: bool
    reason: str = ""
    advice: str = ""
    gaps: tuple[str, ...] = ()
    """Sentences about parts of the file that could not be read."""
    unparsed: tuple[tuple[str, str], ...] = ()
    """Sentences that read like requirements and gave no rule, each with its place."""
    rules_found: int = 0
    table_rows_found: int = 0
    tables_only: bool = False
    """Only the tables of the file were read here. Another check reads the sheet itself."""

    @property
    def understood(self) -> bool:
        return self.tables_only or self.rules_found > 0 or self.table_rows_found > 0


def is_rule_row(line: str) -> bool:
    stripped = line.strip()
    return not stripped.startswith("#") and stripped.count("|") >= MIN_RULE_COLUMNS - 1


def has_broken_rule_row(text: str) -> bool:
    """True when a line uses the column separator but has too few columns."""

    return any(
        "|" in line and not line.strip().startswith("#") and not is_rule_row(line)
        for line in text.splitlines()
    )


def split_requirement_text(text: str) -> tuple[str, str]:
    """Separate rule rows from ordinary sentences.

    Line numbers are kept in both halves: rule ids and messages name the line.
    """

    rules: list[str] = []
    prose: list[str] = []
    for line in text.splitlines():
        if is_rule_row(line):
            rules.append(line)
            prose.append("")
        else:
            rules.append("")
            prose.append("" if line.strip().startswith("#") else line)
    return "\n".join(rules), "\n".join(prose)


def rule_rows_from_cells(cells: Sequence[TextCell]) -> tuple[tuple[str, str], ...]:
    """Rules written one value per cell: code, IFC class, property set, property, value.

    The class (or the rule scope) in the second column is what tells a rule from
    any other table row. Each row comes with the place of its first cell.
    """

    rows: list[tuple[str, str]] = []
    for row in rows_of_cells(cells):
        by_column = {cell.column: cell.text for cell in row if cell.column is not None}
        if not by_column:
            continue
        first = min(by_column)
        last = max(by_column)
        values = [
            " ".join(by_column.get(column, "").split()).replace("|", "/")
            for column in range(first, last + 1)
        ]
        if len(values) < MIN_RULE_COLUMNS:
            continue
        marker = values[1].casefold()
        if _RULE_CLASS.match(marker) or marker in _RULE_SCOPES:
            rows.append((" | ".join(values), row[0].place))
    return tuple(rows)


def decode_text_bytes(raw: bytes) -> str:
    """Decode a text file. Windows Notepad still writes cp1251 and UTF-16."""

    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    if b"\x00" in raw:
        raise ValueError("the file is binary, not text")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1251", errors="replace")


def locations_by_line(text: str) -> dict[str, str]:
    """Map every sentence of a read document to its place in the original file."""

    places: dict[str, str] = {}
    current = ""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(PROVENANCE_PREFIX):
            current = describe_provenance(stripped.removeprefix(PROVENANCE_PREFIX))
            continue
        if stripped and current:
            places.setdefault(stripped, current)
    return places


def gaps_of(text: str) -> tuple[str, ...]:
    """What the reader could not take from the file, in its own words."""

    return tuple(
        line.strip().removeprefix(GAP_PREFIX).strip()
        for line in text.splitlines()
        if line.strip().startswith(GAP_PREFIX)
    )


def split_sentences(line: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_BREAK.split(line) if part.strip()]


def one_sentence_per_line(text: str) -> str:
    """Break paragraphs into sentences. Service lines and rule rows stay whole."""

    lines: list[str] = []
    for line in text.splitlines():
        whole = line.strip().startswith("#") or "|" in line
        lines.extend([line] if whole else split_sentences(line))
    return "\n".join(lines)


def unparsed_requirements(text: str, rules_per_line: Mapping[str, int]) -> tuple[str, ...]:
    """Lines that promise more requirements than the number of rules taken from them."""

    missed: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "|" in stripped:
            continue
        claims = [part for part in split_sentences(stripped) if _REQUIREMENT_LIKE.search(part)]
        found = rules_per_line.get(stripped, 0)
        if len(claims) > found:
            missed.append(claims[0] if len(claims) == 1 else stripped)
    return tuple(dict.fromkeys(missed))


def _document_label(reading: DocumentReading) -> str:
    role = _ROLE_LABELS[reading.role]
    return f"Файл «{reading.name}» ({role})" if reading.name else f"Вставленный текст ({role})"


def _unparsed_words(unparsed: Sequence[tuple[str, str]]) -> str:
    if not unparsed:
        return ""
    quotes = "; ".join(
        f"«{_shortened(text.rstrip('.'))}»" + (f" ({place})" if place else "")
        for text, place in unparsed[:_QUOTES_SHOWN]
    )
    lead = "Это" if len(unparsed) <= _QUOTES_SHOWN else "Например"
    return (
        f"Похоже на требования, но программа их не поняла: {len(unparsed)}. "
        f"{lead}: {quotes}. Проверьте их вручную."
    )


def _shortened(text: str) -> str:
    return text if len(text) <= _QUOTE_LENGTH else f"{text[:_QUOTE_LENGTH].rstrip()}…"


def _issue(rule_id: str, severity: Severity, message: str, name: str) -> ValidationIssue:
    return ValidationIssue(
        rule_id=rule_id,
        severity=severity,
        message=message,
        category=FindingCategory.CROSS_DOCUMENT,
        source_id=name or None,
        origin="deterministic",
        evidence_refs=(f"document:{name or 'pasted-text'}",),
        answer_nature="deterministic",
        gate_class="quality",
    )


def _sentence(*parts: str) -> str:
    return " ".join(part.strip() for part in parts if part.strip())


def document_reading_issue(reading: DocumentReading) -> ValidationIssue:
    """Say what happened to one submitted document."""

    label = _document_label(reading)
    if not reading.read:
        return _issue(
            RULE_DOCUMENT_UNREAD,
            Severity.WARNING,
            _sentence(
                f"{label} не прочитан: {reading.reason}.",
                reading.advice,
                "Всё, что в нём написано, осталось непроверенным.",
            ),
            reading.name,
        )
    missing = _sentence(*reading.gaps, _unparsed_words(reading.unparsed))
    if not reading.understood:
        return _issue(
            RULE_DOCUMENT_NOTHING_TO_CHECK,
            Severity.WARNING,
            _sentence(
                f"{label} прочитан, но программа не нашла в нём ни одного требования или "
                "таблицы, которые умеет сверять.",
                missing or "Содержание файла осталось непроверенным.",
            ),
            reading.name,
        )
    taken = f"Взято требований: {reading.rules_found}, строк таблиц: {reading.table_rows_found}."
    if reading.tables_only:
        taken = f"Взято строк таблиц: {reading.table_rows_found}."
    if missing:
        return _issue(
            RULE_DOCUMENT_PARTIAL,
            Severity.WARNING,
            _sentence(f"{label} проверен не полностью.", taken, missing),
            reading.name,
        )
    return _issue(
        RULE_DOCUMENT_READ,
        Severity.INFO,
        _sentence(f"{label} прочитан.", taken, "Остальной текст программа не сверяла."),
        reading.name,
    )


def documents_block_outcome(issues: Sequence[ValidationIssue]) -> bool:
    return any(issue.rule_id in DOCUMENT_BLOCKING_RULES for issue in issues)


__all__ = [
    "DOCUMENT_BLOCKING_RULES",
    "DOCUMENT_RULE_PREFIX",
    "DocumentReading",
    "DocumentRole",
    "GAP_PREFIX",
    "MIN_RULE_COLUMNS",
    "RULE_DOCUMENT_NOTHING_TO_CHECK",
    "RULE_DOCUMENT_PARTIAL",
    "RULE_DOCUMENT_READ",
    "RULE_DOCUMENT_UNREAD",
    "decode_text_bytes",
    "document_reading_issue",
    "documents_block_outcome",
    "gaps_of",
    "has_broken_rule_row",
    "is_rule_row",
    "locations_by_line",
    "one_sentence_per_line",
    "rule_rows_from_cells",
    "split_requirement_text",
    "split_sentences",
    "unparsed_requirements",
]
