"""Fragments of a document together with their place in the original file.

Word tables, Excel sheets and PDF pages end up in one shape, so the code that
looks for rules and tables does not depend on the file format.
"""

from __future__ import annotations

import csv
import re
from bisect import bisect_left
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import groupby

from aerobim.domain.models import ProblemZone

PROVENANCE_PREFIX = "# provenance:"

_SHEET_CELL = re.compile(r"^sheet!(?P<block>.*)!R(?P<row>\d+)C(?P<col>\d+)$")
_TABLE_CELL = re.compile(r"^table:(?P<block>\d+)!R(?P<row>\d+)C(?P<col>\d+)$")
_PARAGRAPH = re.compile(r"^paragraph:(?P<number>\d+)$")
_PAGE = re.compile(r"^page:(?P<number>\d+)$")

# A line that ends a sentence, or the next line that opens a list item, stops
# the joining of wrapped PDF lines into one paragraph.
_SENTENCE_END = re.compile(r"[.;:!?]$")
_LIST_ITEM = re.compile(r"^(?:\d+(?:\.\d+)*[.)]?\s|[-–—•*]\s)")
# "… не менее REI 120" and "Перегородки …" are two items without a full stop.
_VALUE_END = re.compile(r"(?:\d|\d\s?(?:мм|см|м|м2|м²|м3|м³|%|кг|т|мин))$", re.IGNORECASE)
_NEW_SENTENCE = re.compile(r"^[А-ЯЁA-Z][а-яёa-z]")
_LINE_PITCH = 1.9
# Lines of one column start close to each other: an indent is narrower than this.
_COLUMN_WIDTH = 60.0
_WIDEST_INDENT = 45.0
_NARROWEST_INDENT = 10.0
# A longer paragraph above a table is a paragraph, not the title of the table.
_MAX_CAPTION = 160
_CAPTION_WIDTH = 100.0
_DELIMITERS = (";", "\t", ",")


@dataclass(frozen=True)
class TextCell:
    """One piece of text. Cells of different blocks never form one table."""

    text: str
    block: str
    row: int
    left: float
    right: float
    place: str
    column: int | None = None
    """Grid column of Word and Excel. A PDF has only coordinates."""
    zone: ProblemZone | None = None


def _column_letters(index: int) -> str:
    letters = ""
    while index > 0:
        index, remainder = divmod(index - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


def describe_provenance(raw: str) -> str:
    """Turn a stored locator into words a reviewer can follow in the original file."""

    token = raw.strip()
    if match := _SHEET_CELL.match(token):
        cell = f"{_column_letters(int(match['col']))}{match['row']}"
        return f"лист «{match['block']}», ячейка {cell}"
    if match := _TABLE_CELL.match(token):
        return f"таблица {match['block']}, строка {match['row']}, столбец {match['col']}"
    if match := _PARAGRAPH.match(token):
        return f"абзац {match['number']}"
    if match := _PAGE.match(token):
        return f"страница {match['number']}"
    return token


def cells_from_text(text: str) -> tuple[TextCell, ...]:
    """Rebuild the grid of Word and Excel tables from the text of a read document.

    The title of a Word table is the paragraph above it. It becomes row 0.
    """

    cells: list[TextCell] = []
    locator = ""
    caption = ""
    lines: list[str] = []

    def flush() -> None:
        nonlocal caption
        value = "\n".join(lines).strip()
        if value and _PARAGRAPH.match(locator):
            caption = value if len(value) <= _MAX_CAPTION else ""
        match = _SHEET_CELL.match(locator) or _TABLE_CELL.match(locator)
        if match is None or not value:
            return
        column = int(match["col"])
        kind = "sheet" if locator.startswith("sheet!") else "table"
        block = f"{kind}:{match['block']}"
        if caption:
            place = f"таблица {match['block']}"
            cells.append(TextCell(caption, block, 0, 0.0, _CAPTION_WIDTH, place))
            caption = ""
        cells.append(
            TextCell(
                text=value,
                block=block,
                row=int(match["row"]),
                left=float(column - 1),
                right=float(column),
                place=describe_provenance(locator),
                column=column,
            )
        )

    for line in text.splitlines():
        if line.strip().startswith(PROVENANCE_PREFIX):
            flush()
            locator = line.strip().removeprefix(PROVENANCE_PREFIX).strip()
            lines = []
        else:
            lines.append(line)
    flush()
    return tuple(cells)


def cells_from_delimited_text(text: str) -> tuple[TextCell, ...]:
    """The grid of a CSV or TSV file. Excel in Russian writes «;» between the columns."""

    import io

    lines = [line for line in text.splitlines() if line.strip()]
    counts = {mark: sum(mark in line for line in lines) for mark in _DELIMITERS}
    delimiter = max(_DELIMITERS, key=lambda mark: counts[mark])
    if not counts[delimiter]:
        return ()
    return tuple(
        TextCell(
            text=value.strip(),
            block="sheet:1",
            row=row,
            left=float(column - 1),
            right=float(column),
            place=f"строка {row}, столбец {column}",
            column=column,
        )
        for row, values in enumerate(
            csv.reader(io.StringIO(text, newline=""), delimiter=delimiter), start=1
        )
        for column, value in enumerate(values, start=1)
        if value.strip()
    )


def rows_of_cells(cells: Sequence[TextCell]) -> list[list[TextCell]]:
    """Rows from top to bottom, block by block, each from left to right."""

    order: dict[str, int] = {}
    for cell in cells:
        order.setdefault(cell.block, len(order))
    ranked = sorted(cells, key=lambda cell: (order[cell.block], cell.row, cell.left))
    return [list(group) for _key, group in groupby(ranked, key=lambda c: (c.block, c.row))]


def text_from_page_cells(cells: Sequence[TextCell]) -> str:
    """Text of a PDF with page locators. Wrapped lines are joined into paragraphs.

    A row with several cells is a table row: its cells stay separate lines, so
    neighbouring columns never read as one sentence.
    """

    lines: list[str] = []
    paragraph = ""
    page = ""
    previous: TextCell | None = None
    columns = _Columns(cells)

    def flush() -> None:
        nonlocal paragraph
        if paragraph:
            lines.extend((f"{PROVENANCE_PREFIX} {page}", paragraph))
        paragraph = ""

    for row in rows_of_cells(cells):
        first = row[0]
        if len(row) > 1:
            flush()
            previous = None
            for cell in row:
                lines.extend((f"{PROVENANCE_PREFIX} {cell.block}", cell.text))
            continue
        if not (previous is not None and _continues_paragraph(previous, first, columns)):
            flush()
            page = first.block
            paragraph = first.text
        elif paragraph.endswith("-"):
            # "помеще-" + "ний" is one word. The hyphen of a mark ("СТ-" + "1") stays.
            wrapped_word = first.text[:1].islower()
            paragraph = (paragraph[:-1] if wrapped_word else paragraph) + first.text
        else:
            paragraph = f"{paragraph} {first.text}"
        previous = first
    flush()
    return "\n".join(lines)


class _Columns:
    """How far to the right the lines of each column of each page reach."""

    def __init__(self, cells: Iterable[TextCell]) -> None:
        self._edges: dict[tuple[str, int], list[float]] = {}
        for cell in cells:
            key = (cell.block, int(cell.left // _COLUMN_WIDTH))
            self._edges.setdefault(key, []).append(cell.right)
        for edges in self._edges.values():
            edges.sort()

    def of(self, *lines: TextCell) -> tuple[float, bool]:
        """The right edge of the text around the lines, and whether it is justified."""

        near = {int(line.left // _COLUMN_WIDTH) + step for line in lines for step in (-1, 0, 1)}
        edges = [self._edges.get((lines[0].block, column), []) for column in near]
        edge = max((column[-1] for column in edges if column), default=0.0)
        reaching = sum(len(column) - bisect_left(column, edge - 1.5) for column in edges)
        return edge, reaching >= 3


def _broken_on_purpose(previous: TextCell, current: TextCell, columns: _Columns) -> bool:
    """A line wraps when the next word does not fit. A heading ends long before that."""

    shift = current.left - previous.left
    if shift < -_WIDEST_INDENT:
        # A centred heading above the text.
        return True
    if shift > _NARROWEST_INDENT and not _LIST_ITEM.match(previous.text):
        # The first line of the next paragraph. Under a list item it is the item itself.
        return True
    edge, justified = columns.of(previous, current)
    letter = (current.right - current.left) / max(len(current.text), 1)
    word = current.text.split(maxsplit=1)[0] if current.text.strip() else ""
    needed = 0.5 if justified else 1.1 * (len(word) + 1)
    return edge - previous.right > needed * letter


def _continues_paragraph(previous: TextCell, current: TextCell, columns: _Columns) -> bool:
    if previous.block != current.block:
        return False
    if _SENTENCE_END.search(previous.text) or _LIST_ITEM.match(current.text):
        return False
    if _VALUE_END.search(previous.text) and _NEW_SENTENCE.match(current.text):
        return False
    if not previous.text.endswith("-") and _broken_on_purpose(previous, current, columns):
        return False
    before, after = previous.zone, current.zone
    if before is None or after is None or before.y is None or after.y is None:
        return False
    height = max(before.height or 0.0, after.height or 0.0, 1.0)
    return 0.0 < after.y - before.y <= _LINE_PITCH * height


__all__ = [
    "PROVENANCE_PREFIX",
    "TextCell",
    "cells_from_delimited_text",
    "cells_from_text",
    "describe_provenance",
    "rows_of_cells",
    "text_from_page_cells",
]
