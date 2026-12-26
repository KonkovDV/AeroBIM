"""Rows and cells of a page from its characters and ruling lines.

A PDF stores characters, not words or table cells, and it may store them in any
order. Characters of one visual line are put together first. Then the line is
cut where a wide gap or a drawn vertical line stands between two words.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from statistics import median
from typing import NamedTuple

# A gap wider than this share of the letter height separates two table cells.
_CELL_GAP = 1.1
_WORD_GAP = 0.2
# Justified text stretches every space of a line alike, so equal gaps are spaces.
_EVEN_GAPS = 0.4
_WIDEST_SPACE = 3.0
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
    chars: list[PageChar] = []
    gaps: list[float] = []
    ruled: set[int] = set()
    previous: tuple[PageChar, int] | None = None
    for char, index in placed:
        if previous is None:
            chars.append(char)
            gaps.append(0.0)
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
        if word_ends and rulings.between(
            last.right - reach, char.left + reach, (last.middle + char.middle) / 2
        ):
            ruled.add(len(chars))
        chars.append(char._replace(spaced=word_ends))
        gaps.append(gap)
        previous = (char, index)
    space = _stretched_space(chars, gaps, ruled)
    cells: list[list[PageChar]] = []
    for number, (char, gap) in enumerate(zip(chars, gaps, strict=True)):
        size = max(chars[number - 1].height, char.height, 1.0) if number else 1.0
        if not cells or number in ruled or gap > max(_CELL_GAP * size, space):
            cells.append([char])
        else:
            cells[-1].append(char)
    return [_as_cell(cell) for cell in cells]


def _stretched_space(
    chars: Sequence[PageChar], gaps: Sequence[float], ruled: Collection[int]
) -> float:
    """The widest gap that is still a word space. Zero when the line is not justified prose."""

    starts = [number for number, char in enumerate(chars) if char.spaced]
    spaces = [gaps[number] for number in starts if number not in ruled]
    if len(spaces) < 2:
        return 0.0
    # A row of a table holds marks, numbers and names. Prose is mostly small letters.
    small = sum(chars[number].text.islower() for number in starts)
    heights = [char.height for char in chars]
    size = min(max(heights), 1.6 * median(heights))
    middle = median(spaces)
    even = max(spaces) - min(spaces) <= _EVEN_GAPS * size
    if 2 * small < len(starts) or middle > _WIDEST_SPACE * size or (len(spaces) < 4 and not even):
        return 0.0
    return middle + _EVEN_GAPS * size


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
