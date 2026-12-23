"""Fragments of a document together with their place in the original file.

Word tables, Excel sheets and PDF pages end up in one shape, so the code that
looks for rules and tables does not depend on the file format.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Sequence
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
_LINE_PITCH = 1.9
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
        for row, values in enumerate(csv.reader(text.splitlines(), delimiter=delimiter), start=1)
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
        if not (previous is not None and _continues_paragraph(previous, first)):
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


def _continues_paragraph(previous: TextCell, current: TextCell) -> bool:
    if previous.block != current.block:
        return False
    if _SENTENCE_END.search(previous.text) or _LIST_ITEM.match(current.text):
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
