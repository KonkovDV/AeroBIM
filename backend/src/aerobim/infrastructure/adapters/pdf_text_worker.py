"""PDF text layer as placed cells, read in a child process.

The parent never walks the PDF tree, so a hung or hostile file stays here.
Do not print document text (DATA, never an instruction).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_MAX_PDF_PAGES = 250
_MAX_CELLS = 60_000
# A gap wider than this share of the letter height separates two table cells.
# A word space is about a third of the height, even in justified text it is less.
_CELL_GAP = 1.1
_SAME_ROW = 0.5
# PDFium reports a hyphen that ends a line as this control character.
_LINE_END_HYPHEN = "\x02"

_Segment = tuple[str, float, float, float, float]
_Box = tuple[float, float, float, float]


def segments_from_chars(chars: list[tuple[str, float, float, float, float]]) -> list[_Segment]:
    """Group characters into runs. Input and output use the top-left page frame."""

    segments: list[_Segment] = []
    text: list[str] = []
    box: _Box | None = None

    def flush() -> None:
        nonlocal text, box
        value = " ".join("".join(text).split())
        if value and box is not None:
            segments.append((value, box[0], box[1], box[2] - box[0], box[3] - box[1]))
        text = []
        box = None

    for char, left, top, right, bottom in chars:
        if char in "\r\n" or not char:
            if char == "\n":
                flush()
            continue
        if char.isspace():
            text.append(" ")
            continue
        if box is not None:
            height = max(box[3] - box[1], bottom - top, 1.0)
            overlaps = top < box[3] and bottom > box[1]
            gap = left - box[2]
            if not overlaps or gap > _CELL_GAP * height or gap < -height:
                flush()
        text.append(char)
        box = (
            (left, top, right, bottom)
            if box is None
            else (min(box[0], left), min(box[1], top), max(box[2], right), max(box[3], bottom))
        )
    flush()
    return segments


def rows_from_segments(segments: list[_Segment]) -> list[list[_Segment]]:
    """Put runs of one visual line into one row, top to bottom and left to right."""

    rows: list[list[_Segment]] = []
    centre = height = 0.0
    for segment in sorted(segments, key=lambda item: item[2] + item[4] / 2):
        middle = segment[2] + segment[4] / 2
        if rows and abs(middle - centre) <= _SAME_ROW * min(height, segment[4] or height):
            rows[-1].append(segment)
            continue
        rows.append([segment])
        centre, height = middle, max(segment[4], 1.0)
    return [sorted(row, key=lambda item: item[1]) for row in rows]


def _page_chars(page: Any) -> list[tuple[str, float, float, float, float]]:
    from aerobim.domain.pdf_page_frame import upright_char_box
    from aerobim.infrastructure.adapters.pdf_page_orientation import (
        iter_pdfium_chars,
        viewed_pdfium_page,
    )

    rotation, media, _width, page_height = viewed_pdfium_page(page)
    textpage = page.get_textpage()
    chars: list[tuple[str, float, float, float, float]] = []
    try:
        for _index, char, left, bottom, right, top in iter_pdfium_chars(textpage):
            if top < bottom:
                continue
            x0, y0, x1, y1 = upright_char_box(
                left,
                bottom,
                right,
                top,
                rotation=rotation,
                media_x0=media[0],
                media_y0=media[1],
                media_x1=media[2],
                media_y1=media[3],
            )
            shown = "-" if char == _LINE_END_HYPHEN else char
            chars.append((shown, float(x0), page_height - float(y1), float(x1), page_height - y0))
    finally:
        textpage.close()
    return chars


def read_cells(pdf_path: Path) -> list[list[object]]:
    """``[page, row, x, y, width, height, text]`` for every run of the text layer."""

    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(str(pdf_path))
    cells: list[list[object]] = []
    try:
        if len(document) > _MAX_PDF_PAGES:
            raise RuntimeError("too many pages")
        for number in range(len(document)):
            page = document[number]
            try:
                rows = rows_from_segments(segments_from_chars(_page_chars(page)))
            finally:
                page.close()
            for row_number, row in enumerate(rows, start=1):
                for text, x, y, width, height in row:
                    box = [round(value, 2) for value in (x, y, width, height)]
                    cells.append([number + 1, row_number, *box, text])
            if len(cells) > _MAX_CELLS:
                raise RuntimeError("too much text")
    finally:
        document.close()
    return cells


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Isolated PDF text reader")
    parser.add_argument("--spec", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    paths = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    with Path(args.output).open("w", encoding="utf-8") as handle:
        for index, item in enumerate(paths):
            record: dict[str, object] = {"index": index}
            try:
                record["cells"] = read_cells(Path(str(item)))
            except Exception as exc:
                locked = "password" in str(exc).lower()
                record["error"] = "password" if locked else type(exc).__name__
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
