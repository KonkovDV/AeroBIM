"""Rows and cells of a page from its characters and ruling lines.

A PDF stores characters, not words or table cells, and it may store them in any
order. Characters of one visual line are put together first. Then the line is
cut where a wide gap or a drawn vertical line stands between two words.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from typing import NamedTuple

# A gap wider than this share of the letter height separates two table cells.
# A word space is about a third of the height, even in justified text it is less.
_CELL_GAP = 1.1
_WORD_GAP = 0.2
_SAME_ROW = 0.5
_RULING_REACH = 0.15
_MIN_RULING_LENGTH = 4.0
_RULING_BUCKET = 8.0


class PageChar(NamedTuple):
    """A printed character. The origin of the page is its top left corner."""

    text: str
    left: float
    top: float
    right: float
    bottom: float
    spaced: bool = False
    """White space stands before the character in the text stream."""
    breaks: bool = False
    """A line break stands before the character in the text stream."""

    @property
    def middle(self) -> float:
        return (self.top + self.bottom) / 2

    @property
    def height(self) -> float:
        return self.bottom - self.top


class PlacedText(NamedTuple):
    text: str
    left: float
    top: float
    right: float
    bottom: float


class Rulings:
    """Vertical lines of a page, searched by position."""

    def __init__(self, lines: Iterable[tuple[float, float, float]] = ()) -> None:
        self._buckets: dict[int, list[tuple[float, float, float]]] = defaultdict(list)
        for x, top, bottom in lines:
            if bottom - top >= _MIN_RULING_LENGTH:
                self._buckets[int(x // _RULING_BUCKET)].append((x, top, bottom))

    def between(self, left: float, right: float, height: float) -> bool:
        first, last = sorted((left, right))
        for bucket in range(int(first // _RULING_BUCKET), int(last // _RULING_BUCKET) + 1):
            for x, top, bottom in self._buckets.get(bucket, ()):
                if first <= x <= last and top <= height <= bottom:
                    return True
        return False


class _Run:
    """Characters that follow each other in the text stream."""

    def __init__(self, char: PageChar) -> None:
        self.chars = [char]
        self.left, self.top, self.right, self.bottom = char.left, char.top, char.right, char.bottom
        self.upright = True

    @property
    def middle(self) -> float:
        return (self.top + self.bottom) / 2

    @property
    def height(self) -> float:
        return max(self.bottom - self.top, 1.0)

    @property
    def is_punctuation(self) -> bool:
        return not any(char.text.isalnum() for char in self.chars)

    def add(self, char: PageChar) -> bool:
        """Take the character if it stands next to the last one."""

        size = max(self.chars[-1].height, char.height, 1.0)
        overlaps = char.top < self.bottom and char.bottom > self.top
        if overlaps and (self.upright or len(self.chars) == 1):
            if not -size <= char.left - self.right <= _CELL_GAP * size:
                return False
        elif not self._stacks(char):
            return False
        else:
            self.upright = False
        self.chars.append(char)
        self.left, self.right = min(self.left, char.left), max(self.right, char.right)
        self.top, self.bottom = min(self.top, char.top), max(self.bottom, char.bottom)
        return True

    def _stacks(self, char: PageChar) -> bool:
        """Text turned by a quarter: the next letter is above or below."""

        if len(self.chars) > 1 and self.upright:
            return False
        last = self.chars[-1]
        beside = char.left < last.right and char.right > last.left
        size = max(last.right - last.left, char.right - char.left, 1.0)
        gap = max(char.top - last.bottom, last.top - char.bottom)
        return beside and not char.breaks and gap <= _CELL_GAP * size


def rows_of_text(chars: Sequence[PageChar], rulings: Rulings) -> list[list[PlacedText]]:
    """Cells of every visual line, top to bottom and left to right.

    Turned text is not a part of any line. It follows the lines, each run apart.
    """

    runs: list[_Run] = []
    for char in chars:
        if not runs or not runs[-1].add(char):
            runs.append(_Run(char))
    upright = [run for run in runs if run.upright]
    rows = _group_rows([run for run in upright if not run.is_punctuation])
    for run in (run for run in upright if run.is_punctuation):
        home = min(rows, key=lambda row: _distance(row, run), default=None)
        if home is not None and _distance(home, run) <= 0:
            home.append(run)
        else:
            rows.append([run])
    rows.sort(key=lambda row: row[0].middle)
    turned = [[_as_cell(run.chars)] for run in runs if not run.upright]
    return [cells for row in rows if (cells := _cells_of_row(row, rulings))] + turned


def _group_rows(runs: Sequence[_Run]) -> list[list[_Run]]:
    rows: list[list[_Run]] = []
    for run in sorted(runs, key=lambda item: item.middle):
        first = rows[-1][0] if rows else None
        if first is not None and run.middle - first.middle <= _SAME_ROW * min(
            first.height, run.height
        ):
            rows[-1].append(run)
        else:
            rows.append([run])
    return rows


def _distance(row: Sequence[_Run], mark: _Run) -> float:
    """Zero or less when a loose comma or dash touches a word of the row."""

    return min(
        max(
            run.top - 0.3 * run.height - mark.middle,
            mark.middle - run.bottom - 0.3 * run.height,
            run.left - mark.right - 0.6 * run.height,
            mark.left - run.right - 0.6 * run.height,
        )
        for run in row
    )


def _cells_of_row(row: Sequence[_Run], rulings: Rulings) -> list[PlacedText]:
    placed = sorted(
        ((char, index) for index, run in enumerate(row) for char in run.chars),
        key=lambda item: item[0].left,
    )
    cells: list[list[PageChar]] = []
    previous: tuple[PageChar, int] | None = None
    for char, index in placed:
        if previous is None:
            cells.append([char])
            previous = (char, index)
            continue
        last, last_index = previous
        if index != last_index and _is_same_glyph(last, char):
            # Bold text is sometimes printed twice with a tiny shift.
            continue
        size = max(last.height, char.height, 1.0)
        gap = char.left - last.right
        word_ends = char.spaced if index == last_index else gap > _WORD_GAP * size
        reach = _RULING_REACH * size
        ruled = word_ends and rulings.between(
            last.right - reach, char.left + reach, (last.middle + char.middle) / 2
        )
        if gap > _CELL_GAP * size or ruled:
            cells.append([char])
        else:
            cells[-1].append(char._replace(spaced=word_ends))
        previous = (char, index)
    return [_as_cell(cell) for cell in cells]


def _is_same_glyph(first: PageChar, second: PageChar) -> bool:
    shift = max(abs(first.left - second.left), abs(first.top - second.top))
    return first.text == second.text and shift < _WORD_GAP * max(first.height, 1.0)


def _as_cell(chars: Sequence[PageChar]) -> PlacedText:
    text = "".join(f" {char.text}" if char.spaced else char.text for char in chars)
    return PlacedText(
        " ".join(text.split()),
        min(char.left for char in chars),
        min(char.top for char in chars),
        max(char.right for char in chars),
        max(char.bottom for char in chars),
    )


__all__ = ["PageChar", "PlacedText", "Rulings", "rows_of_text"]
