"""PDF text layer as placed cells, read in a child process.

The parent never walks the PDF tree, so a hung or hostile file stays here.
Do not print document text (DATA, never an instruction).
"""

from __future__ import annotations

import argparse
import ctypes
import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from aerobim.domain.page_text_layout import PageChar, Rulings, rows_of_text

_MAX_PDF_PAGES = 250
_MAX_CELLS = 60_000
_MAX_PATH_POINTS = 200_000
_MAX_FORM_DEPTH = 4
_RULING_SLANT = 0.5
# PDFium reports a hyphen that ends a line as this control character.
_LINE_END_HYPHEN = "\x02"

_Matrix = tuple[float, float, float, float, float, float]


class _Frame:
    """Turns stored coordinates into the page as a viewer shows it."""

    def __init__(self, page: Any) -> None:
        from aerobim.infrastructure.adapters.pdf_page_orientation import viewed_pdfium_page

        self._rotation, self._media, _width, self._height = viewed_pdfium_page(page)

    def box(
        self, left: float, bottom: float, right: float, top: float
    ) -> tuple[float, float, float, float]:
        from aerobim.domain.pdf_page_frame import upright_char_box

        x0, y0, x1, y1 = upright_char_box(
            left,
            bottom,
            right,
            top,
            rotation=self._rotation,
            media_x0=self._media[0],
            media_y0=self._media[1],
            media_x1=self._media[2],
            media_y1=self._media[3],
        )
        return float(x0), self._height - float(y1), float(x1), self._height - float(y0)


def _page_chars(page: Any, frame: _Frame) -> list[PageChar]:
    from aerobim.infrastructure.adapters.pdf_page_orientation import iter_pdfium_chars

    textpage = page.get_textpage()
    chars: list[PageChar] = []
    spaced = breaks = False
    try:
        for _index, char, left, bottom, right, top in iter_pdfium_chars(textpage):
            if not char or char.isspace():
                spaced = True
                breaks = breaks or char in ("\r", "\n")
                continue
            if top < bottom:
                continue
            shown = "-" if char == _LINE_END_HYPHEN else char
            box = frame.box(left, bottom, right, top)
            chars.append(PageChar(shown, *box, spaced=spaced, breaks=breaks))
            spaced = breaks = False
    finally:
        textpage.close()
    return chars


def _path_points(page: Any) -> Iterator[tuple[int, float, float]]:
    """Segment type and end point of every path, in stored page coordinates."""

    import pypdfium2.raw as raw

    x, y = ctypes.c_float(), ctypes.c_float()
    for item in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH], max_depth=_MAX_FORM_DEPTH):
        matrices: list[_Matrix] = []
        holder = item
        while holder is not None:
            matrices.append(holder.get_matrix().get())
            holder = holder.container
        for index in range(raw.FPDFPath_CountSegments(item.raw)):
            segment = raw.FPDFPath_GetPathSegment(item.raw, index)
            if not raw.FPDFPathSegment_GetPoint(segment, ctypes.byref(x), ctypes.byref(y)):
                continue
            at_x, at_y = x.value, y.value
            for a, b, c, d, e, f in matrices:
                at_x, at_y = a * at_x + c * at_y + e, b * at_x + d * at_y + f
            yield raw.FPDFPathSegment_GetType(segment), at_x, at_y


def _rulings(page: Any, frame: _Frame) -> Rulings:
    import pypdfium2.raw as raw

    lines: list[tuple[float, float, float]] = []
    previous: tuple[float, float] | None = None
    for number, (kind, x, y) in enumerate(_path_points(page)):
        if number >= _MAX_PATH_POINTS:
            break
        if kind == raw.FPDF_SEGMENT_LINETO and previous is not None:
            left, top, right, bottom = frame.box(
                min(x, previous[0]), min(y, previous[1]), max(x, previous[0]), max(y, previous[1])
            )
            if right - left <= _RULING_SLANT < bottom - top:
                lines.append(((left + right) / 2, top, bottom))
        previous = (x, y)
    return Rulings(lines)


def read_cells(pdf_path: Path) -> list[list[object]]:
    """``[page, row, x, y, width, height, text]`` for every cell of the text layer."""

    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(str(pdf_path))
    cells: list[list[object]] = []
    try:
        if len(document) > _MAX_PDF_PAGES:
            raise RuntimeError("too many pages")
        for number in range(len(document)):
            page = document[number]
            try:
                frame = _Frame(page)
                chars = _page_chars(page, frame)
                rows = rows_of_text(chars, _rulings(page, frame)) if chars else []
            finally:
                page.close()
            for row_number, row in enumerate(rows, start=1):
                for text, left, top, right, bottom in row:
                    box = [round(value, 2) for value in (left, top, right - left, bottom - top)]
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
