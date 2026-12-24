"""Tables that state a thickness, an area or a count for a mark.

Every office draws its schedules in its own way. A wall schedule, a room list
and a door schedule still share one shape: a column of marks or room numbers and
a column of values. Only such pairs are taken. A value that cannot be read, and a
table that can be read in two ways, are named instead of being guessed.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import NamedTuple

from aerobim.domain.document_cells import TextCell, rows_of_cells
from aerobim.domain.label_identity import fold_homoglyphs
from aerobim.domain.models import ProblemZone
from aerobim.domain.quantity import parse_localized_number


class TableQuantity(StrEnum):
    THICKNESS = "thickness"
    AREA = "area"
    COUNT = "count"


class ElementKind(StrEnum):
    WALL = "wall"
    SLAB = "slab"
    ROOM = "room"
    DOOR = "door"
    WINDOW = "window"
    COLUMN = "column"
    BEAM = "beam"
    FLAT = "flat"


@dataclass(frozen=True)
class TableFact:
    """One value a document states for one mark."""

    mark: str
    quantity: TableQuantity
    value: float
    """Metres, square metres or pieces."""
    tolerance: float
    """Half of the last written digit, in the unit of the value."""
    document: str
    place: str = ""
    kinds: frozenset[ElementKind] = frozenset()
    """What the table is about. Empty when neither title nor header says it."""
    zone: ProblemZone | None = None
    layered: bool = False
    """The value is the sum of the layers listed under the mark."""
    assumed: bool = False
    """The number stands beside the mark, and nothing says that it is the thickness."""

    @property
    def key(self) -> str:
        return mark_key(self.mark)


@dataclass(frozen=True)
class TableScan:
    facts: tuple[TableFact, ...] = ()
    gaps: tuple[str, ...] = ()
    """Values that were found and could not be used, one sentence per table."""


@dataclass(frozen=True)
class _Column:
    left: float
    right: float
    lines: tuple[str, ...]

    @property
    def text(self) -> str:
        return " ".join(self.lines)

    def says(self, pattern: re.Pattern[str]) -> bool:
        # A narrow column breaks a word without a hyphen: «помеще» + «ния».
        return any(pattern.search(text) for text in (*self.lines, self.text, "".join(self.lines)))


@dataclass(frozen=True)
class _Header:
    end: int
    mark: _Column
    quantity: TableQuantity
    value: _Column
    columns: tuple[_Column, ...]
    """Every caption of the line, those of a neighbouring table included."""
    own: tuple[_Column, ...]

    @property
    def names(self) -> str:
        return " ".join(column.text for column in self.own)

    def crosses(self, other: _Header) -> bool:
        """True when both tables take the same strip of the page."""

        return any(
            _overlap(mine, its) > 0
            for mine in (self.mark, self.value)
            for its in (other.mark, other.value)
        )


class _Line(NamedTuple):
    """One row of a table: what stands under the two headers in use."""

    mark: str
    value: str
    cell: TextCell | None
    total: bool

    @property
    def shown(self) -> str:
        return " ".join(self.cell.text.split()) if self.cell is not None else ""


_DASHES = re.compile(r"\s*[‐-―−-]\s*")
_MARK_SEPARATOR = re.compile(r"(?<=[^\W\d_])[-_. ]+(?=\d)")
_ROOM_WORDS = re.compile(r"^(?:no\.?|номер|пом\.?|помещение|комната)\s*(?=\S*\d)", re.IGNORECASE)
# «Стена СТ-1» and «Стена СТ 1» are the mark with the name of the element before it.
_ELEMENT_WORDS = re.compile(
    r"^(?:тип|марка|стена|перегородка|плита|дверь|окно|type|wall|slab|door|window)[\s-]+"
    r"(?=\S*\d|[^\W\d_]{1,5} \d)",
    re.IGNORECASE,
)
_LONG_WORD = re.compile(r"[a-zа-яё]{3,}")
_NOT_A_MARK = re.compile(r"^(?:гост|ту|сп|снип|серия|din|en|iso)\b|\d\s*[xх×]\s*\d")
_CAPITALS = re.compile(r"^[A-ZА-ЯЁ]{1,5}$")
_MAX_MARK_LENGTH = 24

_ROW_NUMBER = re.compile(r"п\s*[./]?\s*п\b")
_MATERIAL_MARK = re.compile(r"бетон|стал|материал|раствор|кирпич|цемент|металл|кабел|провод")
# A table may have both «Марка» and «Поз.»: the earlier pattern wins.
_MARK_HEADERS = tuple(
    re.compile(pattern)
    for pattern in (
        r"^марк|^(?:no|номер)\.?\s*(?:пом|комн|по план|на план|по экспл)|^помещени[ея],?\s*no",
        r"^поз|^тип\b(?!.*(?:отделк|пола|покрыт))|^наименование или номер пом",
        r"^код\b|^обозначение(?:$|\s+(?:стен|перегород|помещ|двер|ок[оно]|элемент))|^конструкци[яи]$",
        r"^(?:no|номер)\.?$",
        r"^помещени[ея]$",
    )
)
_VALUE_HEADERS = {
    TableQuantity.THICKNESS: re.compile(r"^(?:общая )?толщ|^[tδb]\s*[,(=]"),
    TableQuantity.AREA: re.compile(r"^(?:общая |приведенная )?площадь|^s\s*(?:[,(=]|$)"),
    TableQuantity.COUNT: re.compile(r"^кол(?:$|[-.,\s]|ич)|^(?:всего|итого)\b|^число(?:$|,? шт)"),
}
_TOTAL = re.compile(r"^(?:итог|всего|общ)|\b(?:итого|всего)\b")

_KIND_WORDS = (
    (ElementKind.WALL, re.compile(r"\bстен|перегород|\bwalls?\b")),
    (ElementKind.SLAB, re.compile(r"перекрыти|\bплит|\bslabs?\b")),
    (ElementKind.ROOM, re.compile(r"помещени|\bпом\b|\bкомнат|\bпо плану\b|\brooms?\b")),
    (ElementKind.DOOR, re.compile(r"\bдвер|\bdoors?\b")),
    (ElementKind.WINDOW, re.compile(r"\bок(?:он|на|но)|\bwindows?\b")),
)
_OPENINGS = re.compile(r"проем")
_THICK_KINDS = frozenset({ElementKind.WALL, ElementKind.SLAB})
_COUNTED_KINDS = frozenset({ElementKind.DOOR, ElementKind.WINDOW})
# With these words the thickness is not that of a wall or a slab, and the area
# is not that of a room.
_OTHER_THICKNESS = re.compile(
    r"\bлист|профил|металл|труб|воздуховод|арматур|полотн|двер|окон|проем|стекл|утеплит|изоляц"
    r"|отделк|\bпол(?:а|ов|ы)?\b|кровл|защитн"
)
_OTHER_AREA = re.compile(
    r"отделк|\bпол(?:а|ов|ы)?\b|потол|\bстен|перегород|проем|двер|окон|покрыти|фасад"
)

_UNIT = re.compile(r"(?<![^\W\d_])(мм|см|м|mm|cm|m)(?![^\W_])")
_NUMBER = re.compile(r"^[≈~]?\s*(\d[\d .,]*?)\s*(мм|см|м2|кв\. ?м|м|mm|cm|m2|m|шт)?\.?\*?$")
_BARE_UNIT = re.compile(r"^[(\[,]?\s*(?:мм|см|м2|кв\. ?м|м|шт)\.?\s*[)\]]?$")
_LENGTH_UNITS = {"мм": 0.001, "mm": 0.001, "см": 0.01, "cm": 0.01, "м": 1.0, "m": 1.0}
_NO_VALUE = frozenset({"", "-", "–", "—"})

_HEADER_ROWS = 3
_TITLE_ROWS = 3
_HEADER_PITCH = 3.0
_ROW_PITCH = 8.0
_THICKNESS_RANGE_M = (0.01, 3.0)
_METRES_BELOW = 3.0


def mark_key(value: str) -> str:
    """One key for the spellings of a mark: «СТ-1», «Ст 1» and Latin «CT1»."""

    text = _ROOM_WORDS.sub("", _words(value)).strip(" .,:;«»\"'")
    named = _ELEMENT_WORDS.sub("", text)
    if any(char.isalpha() for char in named):
        text = named
    return _MARK_SEPARATOR.sub("", _DASHES.sub("-", fold_homoglyphs(text).casefold()))


def is_mark(value: str) -> bool:
    """True for «СТ-1», «101» or «ДГ». False for words, sentences, norms and sizes."""

    text = " ".join(unicodedata.normalize("NFKC", value).split())
    plain = _words(value)
    if (
        not text
        or len(text) > _MAX_MARK_LENGTH
        or _TOTAL.search(plain)
        or _NOT_A_MARK.search(plain)
    ):
        return False
    if _CAPITALS.match(text):
        return True
    if not any(char.isdigit() for char in text):
        return False
    number = _NUMBER.match(plain)
    if number is not None and number.group(2):
        return False
    return not _LONG_WORD.search(_ELEMENT_WORDS.sub("", _ROOM_WORDS.sub("", text)))


def scan_tables(cells: Sequence[TextCell], *, document: str) -> TableScan:
    """Take the values stated for marks from every table of one document."""

    blocks: dict[str, list[list[TextCell]]] = {}
    for row in rows_of_cells(cells):
        blocks.setdefault(row[0].block, []).append(row)
    facts: list[TableFact] = []
    gaps: list[str] = []
    for block, rows in blocks.items():
        found: list[tuple[int, _Header]] = []
        for index in range(len(rows)):
            for header in _headers_at(rows, index):
                if not any(index < other.end and other.crosses(header) for _at, other in found):
                    found.append((index, header))
        for start, header in found:
            end = min(
                (at for at, other in found if at >= header.end and other.crosses(header)),
                default=len(rows),
            )
            title = _title(rows, start, header)
            kinds = _kinds(header, title, block, document)
            if not _is_about_elements(header, kinds, title):
                continue
            scan = _read_table(
                header,
                rows[header.end : end],
                bottom=rows[header.end - 1][0].zone,
                kinds=kinds,
                document=document,
            )
            facts.extend(scan.facts)
            gaps.extend(scan.gaps)
    return TableScan(tuple(facts), tuple(dict.fromkeys(gaps)))


def _words(text: str) -> str:
    """Lower case, one space, «ё» as «е», «м²» as «м2», wrapped words joined."""

    plain = unicodedata.normalize("NFKC", text).lower().replace("ё", "е")
    plain = re.sub(r"(?<=[^\W\d_])-\s*\n\s*(?=[^\W\d_])", "", plain)
    return " ".join(plain.split())


def _overlap(first: _Column | TextCell, second: _Column | TextCell) -> float:
    return min(first.right, second.right) - max(first.left, second.left)


def _headers_at(rows: Sequence[Sequence[TextCell]], start: int) -> tuple[_Header, ...]:
    """Mark and value columns of a header that begins at this row."""

    if not any(_is_header_word(_words(cell.text)) for cell in rows[start]):
        return ()
    for size in range(1, _HEADER_ROWS + 1):
        end = start + size
        if end > len(rows) or not _stand_close(rows[start:end]):
            return ()
        if headers := _pair_columns(_merge_columns(rows[start:end]), end):
            break
    else:
        return ()
    while end < len(rows) and end - start < 2 * _HEADER_ROWS:
        if not _stand_close(rows[end - 1 : end + 1]) or not _continues_header(headers, rows[end]):
            break
        end += 1
        headers = _pair_columns(_merge_columns(rows[start:end]), end) or tuple(
            replace(header, end=end) for header in headers
        )
    return headers


def _is_header_word(text: str) -> bool:
    if _ROW_NUMBER.search(text):
        return False
    return any(pattern.search(text) for pattern in (*_MARK_HEADERS, *_VALUE_HEADERS.values()))


def _stand_close(rows: Sequence[Sequence[TextCell]]) -> bool:
    for above, below in zip(rows, rows[1:], strict=False):
        upper, lower = above[0].zone, below[0].zone
        if upper is None or lower is None or upper.y is None or lower.y is None:
            if below[0].row - above[0].row > 1:
                return False
        elif lower.y - upper.y > _HEADER_PITCH * max(upper.height or 1.0, lower.height or 1.0):
            return False
    return True


def _continues_header(headers: Iterable[_Header], row: Sequence[TextCell]) -> bool:
    """Units or sub-headers under a value column, and no mark beside them."""

    below = False
    for header in headers:
        if any(_overlap(header.mark, cell) > 0 for cell in row):
            return False
        for cell in row:
            if _overlap(header.value, cell) > 0:
                if _NUMBER.match(_words(cell.text)):
                    return False
                below = True
    return below


def _merge_columns(window: Sequence[Sequence[TextCell]]) -> tuple[_Column, ...]:
    """Columns of a header of several lines. The lowest line decides their borders."""

    columns: list[_Column] = []
    for row in reversed(window):
        fresh: list[_Column] = []
        for cell in row:
            line = _words(cell.text)
            over = [index for index, column in enumerate(columns) if _overlap(column, cell) > 0]
            for index in over:
                columns[index] = replace(columns[index], lines=(line, *columns[index].lines))
            if not over:
                fresh.append(_Column(cell.left, cell.right, (line,)))
        columns.extend(fresh)
    return tuple(sorted(columns, key=lambda column: column.left))


def _pair_columns(columns: tuple[_Column, ...], end: int) -> tuple[_Header, ...]:
    """Mark columns with the value columns that belong to them.

    A second mark column after a value column opens a second table, or the
    second half of a table that was folded in two.
    """

    marks: list[tuple[int, int]] = []
    seen_value = False
    for index, column in enumerate(columns):
        if any(column.says(pattern) for pattern in _VALUE_HEADERS.values()):
            seen_value = True
            continue
        rank = _mark_rank(column)
        if rank is None:
            continue
        if not marks or seen_value:
            marks.append((index, rank))
            seen_value = False
        elif rank < marks[-1][1]:
            marks[-1] = (index, rank)
    headers: list[_Header] = []
    for number, (mark, _rank) in enumerate(marks):
        limit = marks[number + 1][0] if number + 1 < len(marks) else len(columns)
        own = columns[mark:limit] if len(marks) > 1 else columns
        for quantity, pattern in _VALUE_HEADERS.items():
            values = [column for column in own if column.says(pattern)]
            if len(values) > 1:
                values = [column for column in values if column.says(_TOTAL)]
            if len(values) == 1:
                headers.append(_Header(end, columns[mark], quantity, values[0], columns, own))
    return tuple(headers)


def _mark_rank(column: _Column) -> int | None:
    if column.says(_ROW_NUMBER) or column.says(_MATERIAL_MARK):
        return None
    for rank, pattern in enumerate(_MARK_HEADERS):
        if column.says(pattern):
            return rank
    return None


def _title(rows: Sequence[Sequence[TextCell]], start: int, header: _Header) -> str:
    """Text right above the table, one line per row. The nearest row comes first."""

    pair = (header.mark, header.value)
    strip = _Column(min(c.left for c in pair), max(c.right for c in pair), ())
    lines: list[str] = []
    for row in reversed(rows[max(0, start - _TITLE_ROWS) : start]):
        nearest = max(row, key=lambda cell: _overlap(strip, cell))
        if -_overlap(strip, nearest) <= strip.right - strip.left:
            lines.append(_words(nearest.text))
    return "\n".join(lines)


def _kinds(header: _Header, title: str, block: str, document: str) -> frozenset[ElementKind]:
    """The nearest text that names the elements decides."""

    own = f"{header.mark.text} {header.value.text}"
    for text in (own, *title.split("\n"), header.names, _words(block), _words(document)):
        found = frozenset(kind for kind, pattern in _KIND_WORDS if pattern.search(text))
        if found or _OPENINGS.search(text):
            return found or _COUNTED_KINDS
    return frozenset()


def _is_about_elements(header: _Header, kinds: frozenset[ElementKind], title: str) -> bool:
    own = f"{header.mark.text} {header.value.text}"
    if header.quantity is TableQuantity.COUNT:
        return not kinds or bool(kinds & _COUNTED_KINDS)
    if header.quantity is TableQuantity.AREA:
        return ElementKind.ROOM in kinds and not _OTHER_AREA.search(f"{title} {header.names}")
    if kinds and not kinds & _THICK_KINDS:
        return False
    return not _OTHER_THICKNESS.search(f"{title} {own}")


def _read_table(
    header: _Header,
    rows: Sequence[Sequence[TextCell]],
    *,
    bottom: ProblemZone | None,
    kinds: frozenset[ElementKind],
    document: str,
) -> TableScan:
    lines = _lines(header, rows, bottom)
    unit = _table_unit(header, lines)
    facts: list[TableFact] = []
    group: list[TableFact] = []
    unread: list[str] = []
    loose_layers = False

    def close(total: TableFact | None = None) -> None:
        if group:
            facts.append(_whole(group, total))
        group.clear()

    for line in lines:
        fact = None
        if line.cell is not None and line.value not in _NO_VALUE:
            fact = _fact(line, header.quantity, unit, kinds, document)
        if is_mark(line.mark):
            close()
            if fact is None:
                if line.value not in _NO_VALUE:
                    unread.append(f"{line.mark}: «{line.shown}»")
                continue
            names = _split_marks(line.mark)
            if len(names) == 1:
                group.append(replace(fact, mark=names[0]))
            elif header.quantity is TableQuantity.THICKNESS:
                facts.extend(replace(fact, mark=name) for name in names)
        elif fact is not None and header.quantity is TableQuantity.THICKNESS:
            if line.total:
                close(fact)
            elif not line.mark:
                loose_layers = True
                group.extend([replace(fact, mark=group[0].mark)] if group else [])
    close()

    where = _where(document, lines)
    gaps: list[str] = []
    if loose_layers and any(cell.column is None for row in rows for cell in row):
        # On a page the mark stands in the middle of its layers, so the border
        # between two groups is a guess.
        facts = []
        gaps.append(f"В таблице слоёв ({where}) программа не определила толщину целиком.")
    if unread:
        shown = "; ".join(unread[:3]) + (" и другие" if len(unread) > 3 else "")
        gaps.append(f"В таблице ({where}) не прочитаны значения: {shown}.")
    return TableScan(tuple(fact for fact in facts if _is_plausible(fact, kinds)), tuple(gaps))


def _lines(
    header: _Header, rows: Sequence[Sequence[TextCell]], bottom: ProblemZone | None
) -> list[_Line]:
    """Rows under the header, whose lower line is ``bottom``."""

    lines: list[_Line] = []
    marks: list[TextCell] = []
    last = bottom
    for row in rows:
        if _is_column_numbers(row):
            continue
        mark = _cell_under(header.mark, header, row)
        value = _cell_under(header.value, header, row)
        if mark is None and value is None:
            continue
        zone = (mark or value or row[0]).zone
        if _is_far(last, zone) and not (
            _is_aligned(mark, marks) and _is_aligned(value, [x.cell for x in lines if x.cell])
        ):
            # Further down the sheet stand labels and dimensions of the drawing.
            # A row of a table keeps the indents of the rows above it.
            continue
        last = zone
        if mark is not None:
            marks.append(mark)
        text = " ".join(mark.text.split()) if mark is not None else ""
        total = any(_TOTAL.search(_words(cell.text)) for cell in row)
        lines.append(_Line(text, _words(value.text) if value is not None else "", value, total))
    return lines


def _is_aligned(cell: TextCell | None, above: Sequence[TextCell]) -> bool:
    if cell is None:
        return False
    step = (cell.zone.height if cell.zone is not None else None) or 1.0
    return any(
        abs(cell.left - other.left) <= step
        or abs(cell.right - other.right) <= step
        or abs(cell.left + cell.right - other.left - other.right) <= 2 * step
        for other in above
    )


def _cell_under(column: _Column, header: _Header, row: Sequence[TextCell]) -> TextCell | None:
    """The cell of this row that belongs to the column.

    Text in a PDF may start beside its header: a name aligned to the left under
    a centred caption. Such a cell counts only when no other header is nearer.
    """

    best = max(row, key=lambda cell: _overlap(column, cell))
    if _overlap(column, best) > 0:
        return best
    if best.column is not None:
        return None
    nearest = max(header.columns, key=lambda other: _overlap(other, best))
    reach = 2 * (column.right - column.left)
    return best if nearest == column and -_overlap(column, best) <= reach else None


def _is_far(above: ProblemZone | None, below: ProblemZone | None) -> bool:
    if above is None or below is None or above.y is None or below.y is None:
        return False
    return below.y - above.y > _ROW_PITCH * max(above.height or 1.0, below.height or 1.0)


def _is_column_numbers(row: Sequence[TextCell]) -> bool:
    """The line «1 | 2 | 3» under a header."""

    texts = [cell.text.strip() for cell in row]
    return len(texts) > 2 and texts == [str(number) for number in range(1, len(texts) + 1)]


def _table_unit(header: _Header, lines: Sequence[_Line]) -> str:
    """Unit of a thickness column: from the header, or from the size of the numbers."""

    if match := _UNIT.search(header.value.text):
        return match.group(1)
    numbers = [_parse(line.value)[0] for line in lines]
    return "мм" if any(number >= _METRES_BELOW for number in numbers if number) else "м"


def _parse(text: str) -> tuple[float | None, float, str]:
    """Number, half of its last written digit and the unit beside it."""

    match = _NUMBER.match(text)
    number = parse_localized_number(match.group(1)) if match else None
    if match is None or number is None:
        return None, 0.0, ""
    fraction = re.search(r"[.,](\d+)$", match.group(1).strip())
    return number, 0.5 * 10.0 ** -(len(fraction.group(1)) if fraction else 0), match.group(2) or ""


def _fact(
    line: _Line,
    quantity: TableQuantity,
    table_unit: str,
    kinds: frozenset[ElementKind],
    document: str,
) -> TableFact | None:
    number, half_step, unit = _parse(line.value)
    if number is None or line.cell is None:
        return None
    if quantity is TableQuantity.COUNT and not number.is_integer():
        return None
    scale = 1.0
    if quantity is TableQuantity.THICKNESS:
        scale = _LENGTH_UNITS.get(unit) or _LENGTH_UNITS[table_unit]
    return TableFact(
        mark=line.mark,
        quantity=quantity,
        value=number * scale,
        tolerance=half_step * scale,
        document=document,
        place=line.cell.place,
        kinds=kinds,
        zone=line.cell.zone,
    )


def _split_marks(text: str) -> tuple[str, ...]:
    """«СТ-1, СТ-2» holds two marks. «1.02» and «ПГ-1/2» hold one."""

    pieces = [piece.strip() for piece in re.split(r"[,;]", text) if piece.strip()]
    if len(pieces) > 1 and all(is_mark(piece) and " " not in piece for piece in pieces):
        return tuple(pieces)
    return (text,)


def _whole(group: Sequence[TableFact], total: TableFact | None) -> TableFact:
    first = group[0]
    if total is not None:
        return replace(total, mark=first.mark, layered=len(group) > 1)
    if len(group) == 1:
        return first
    return replace(
        first,
        value=sum(layer.value for layer in group),
        tolerance=max(layer.tolerance for layer in group),
        layered=True,
    )


def _is_plausible(fact: TableFact, kinds: frozenset[ElementKind]) -> bool:
    low, high = _THICKNESS_RANGE_M
    if fact.quantity is TableQuantity.THICKNESS and not low <= fact.value <= high:
        return False
    # «1» in a table that does not say what it is about may be anything.
    return bool(kinds) or any(char.isalpha() for char in fact.mark)


def _where(document: str, lines: Sequence[_Line]) -> str:
    place = next((line.cell.place for line in lines if line.cell is not None), "")
    block = re.split(r"(?:^|, )(?:ячейка|строка)", place)[0]
    return ", ".join(part for part in (f"«{document}»", block) if part)


__all__ = [
    "ElementKind",
    "TableFact",
    "TableQuantity",
    "TableScan",
    "is_mark",
    "mark_key",
    "scan_tables",
]
