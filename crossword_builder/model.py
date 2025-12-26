from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal, Optional

Direction = Literal["across", "down"]


@dataclass
class Cell:
    is_block: bool = False
    char: str = ""  # single uppercase A-Z or ""


class Grid:
    def __init__(self, rows: int, cols: int):
        if rows <= 0 or cols <= 0:
            raise ValueError("rows and cols must be positive")
        self.rows = rows
        self.cols = cols
        self._cells: list[list[Cell]] = [[Cell() for _ in range(cols)] for _ in range(rows)]

    def in_bounds(self, r: int, c: int) -> bool:
        return 0 <= r < self.rows and 0 <= c < self.cols

    def cell(self, r: int, c: int) -> Cell:
        if not self.in_bounds(r, c):
            raise IndexError("cell out of bounds")
        return self._cells[r][c]

    def is_block(self, r: int, c: int) -> bool:
        return self.cell(r, c).is_block

    def set_block(self, r: int, c: int, value: bool) -> None:
        cell = self.cell(r, c)
        cell.is_block = value
        if value:
            cell.char = ""

    def toggle_block(self, r: int, c: int) -> None:
        self.set_block(r, c, not self.is_block(r, c))

    def set_char(self, r: int, c: int, ch: str) -> None:
        ch = ch.strip().upper()
        if ch and (len(ch) != 1 or not ("A" <= ch <= "Z")):
            raise ValueError("ch must be A-Z or empty")
        cell = self.cell(r, c)
        if cell.is_block:
            return
        cell.char = ch

    def clear_char(self, r: int, c: int) -> None:
        self.set_char(r, c, "")

    def iter_cells(self) -> Iterable[tuple[int, int, Cell]]:
        for r in range(self.rows):
            for c in range(self.cols):
                yield r, c, self._cells[r][c]


def _entry_cells_from_start(grid: Grid, start_r: int, start_c: int, direction: Direction) -> list[tuple[int, int]]:
    cells: list[tuple[int, int]] = []
    r, c = start_r, start_c
    dr, dc = (0, 1) if direction == "across" else (1, 0)
    while grid.in_bounds(r, c) and not grid.is_block(r, c):
        cells.append((r, c))
        r += dr
        c += dc
    return cells


def _entry_length_from_start(grid: Grid, start_r: int, start_c: int, direction: Direction) -> int:
    return len(_entry_cells_from_start(grid, start_r, start_c, direction))


def is_start_of_entry(grid: Grid, r: int, c: int, direction: Direction, *, min_len: int = 2) -> bool:
    if grid.is_block(r, c):
        return False

    if direction == "across":
        left_block = (c == 0) or grid.is_block(r, c - 1)
        if not left_block:
            return False
        return _entry_length_from_start(grid, r, c, "across") >= min_len

    above_block = (r == 0) or grid.is_block(r - 1, c)
    if not above_block:
        return False
    return _entry_length_from_start(grid, r, c, "down") >= min_len


def compute_numbering(grid: Grid, *, min_len: int = 2) -> dict[tuple[int, int], int]:
    """Assign classic crossword numbers scanning row-major.

    A cell gets a number if it starts an across and/or down entry.
    """
    numbers: dict[tuple[int, int], int] = {}
    n = 1
    for r in range(grid.rows):
        for c in range(grid.cols):
            if grid.is_block(r, c):
                continue
            if is_start_of_entry(grid, r, c, "across", min_len=min_len) or is_start_of_entry(
                grid, r, c, "down", min_len=min_len
            ):
                numbers[(r, c)] = n
                n += 1
    return numbers


def find_entry_start_for_cell(grid: Grid, r: int, c: int, direction: Direction) -> Optional[tuple[int, int]]:
    if not grid.in_bounds(r, c) or grid.is_block(r, c):
        return None

    dr, dc = (0, -1) if direction == "across" else (-1, 0)
    sr, sc = r, c
    while True:
        pr, pc = sr + dr, sc + dc
        if not grid.in_bounds(pr, pc) or grid.is_block(pr, pc):
            break
        sr, sc = pr, pc
    return sr, sc


@dataclass(frozen=True)
class Entry:
    direction: Direction
    number: int
    cells: list[tuple[int, int]]


def entry_for_cell(
    grid: Grid,
    r: int,
    c: int,
    direction: Direction,
    numbering: Optional[dict[tuple[int, int], int]] = None,
    *,
    min_len: int = 2,
) -> Optional[Entry]:
    if numbering is None:
        numbering = compute_numbering(grid, min_len=min_len)

    start = find_entry_start_for_cell(grid, r, c, direction)
    if start is None:
        return None

    cells = _entry_cells_from_start(grid, start[0], start[1], direction)
    if len(cells) < min_len:
        return None

    number = numbering.get(start)
    if number is None:
        # Defensive: should exist if min_len matches numbering rules.
        return None

    return Entry(direction=direction, number=number, cells=cells)


def next_cell_in_direction(grid: Grid, r: int, c: int, direction: Direction) -> Optional[tuple[int, int]]:
    dr, dc = (0, 1) if direction == "across" else (1, 0)
    nr, nc = r + dr, c + dc
    if not grid.in_bounds(nr, nc):
        return None
    if grid.is_block(nr, nc):
        return None
    return nr, nc


def prev_cell_in_direction(grid: Grid, r: int, c: int, direction: Direction) -> Optional[tuple[int, int]]:
    dr, dc = (0, -1) if direction == "across" else (-1, 0)
    nr, nc = r + dr, c + dc
    if not grid.in_bounds(nr, nc):
        return None
    if grid.is_block(nr, nc):
        return None
    return nr, nc
