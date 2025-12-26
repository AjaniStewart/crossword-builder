from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Optional
from pathlib import Path
from typing import Union

from .clues import ClueStore
from .model import Grid


@dataclass
class PuzzleMeta:
    title: str = ""
    author: str = ""


def dumps_json(grid: Grid, clues: ClueStore, meta: Optional[PuzzleMeta] = None) -> str:
    if meta is None:
        meta = PuzzleMeta()

    cells: list[list[dict[str, object]]] = []
    for r in range(grid.rows):
        row: list[dict[str, object]] = []
        for c in range(grid.cols):
            cell = grid.cell(r, c)
            row.append({"block": cell.is_block, "char": cell.char})
        cells.append(row)

    payload = {
        "version": 1,
        "meta": {"title": meta.title, "author": meta.author},
        "grid": {"rows": grid.rows, "cols": grid.cols, "cells": cells},
        "clues": {"across": clues.across, "down": clues.down},
    }

    return json.dumps(payload, indent=2, sort_keys=True)


def export_json(path: str, grid: Grid, clues: ClueStore, meta: Optional[PuzzleMeta] = None) -> None:
    text = dumps_json(grid, clues, meta)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
        f.write("\n")


def loads_json(text: str) -> tuple[Grid, ClueStore, PuzzleMeta]:
    payload = json.loads(text)
    if not isinstance(payload, dict):
        raise ValueError("Invalid puzzle JSON: expected object")

    version = payload.get("version", 1)
    if version != 1:
        raise ValueError(f"Unsupported puzzle JSON version: {version}")

    meta_raw = payload.get("meta") or {}
    meta = PuzzleMeta(
        title=str(meta_raw.get("title", "") or ""),
        author=str(meta_raw.get("author", "") or ""),
    )

    grid_raw = payload.get("grid")
    if not isinstance(grid_raw, dict):
        raise ValueError("Invalid puzzle JSON: missing grid")
    rows = int(grid_raw.get("rows"))
    cols = int(grid_raw.get("cols"))
    grid = Grid(rows=rows, cols=cols)

    cells = grid_raw.get("cells")
    if not isinstance(cells, list) or len(cells) != rows:
        raise ValueError("Invalid puzzle JSON: grid cells shape mismatch")

    for r in range(rows):
        row = cells[r]
        if not isinstance(row, list) or len(row) != cols:
            raise ValueError("Invalid puzzle JSON: grid row shape mismatch")
        for c in range(cols):
            cell_raw = row[c]
            if not isinstance(cell_raw, dict):
                raise ValueError("Invalid puzzle JSON: cell must be object")
            is_block = bool(cell_raw.get("block", False))
            grid.set_block(r, c, is_block)
            if not is_block:
                ch = str(cell_raw.get("char", "") or "")
                # set_char validates A-Z or empty
                grid.set_char(r, c, ch)

    clues_raw = payload.get("clues") or {}
    across_raw = (clues_raw.get("across") or {}) if isinstance(clues_raw, dict) else {}
    down_raw = (clues_raw.get("down") or {}) if isinstance(clues_raw, dict) else {}

    def _to_int_keyed_map(d) -> dict[int, str]:
        if not isinstance(d, dict):
            return {}
        out: dict[int, str] = {}
        for k, v in d.items():
            try:
                n = int(k)
            except Exception:
                continue
            out[n] = str(v)
        return out

    clues = ClueStore(across=_to_int_keyed_map(across_raw), down=_to_int_keyed_map(down_raw))
    return grid, clues, meta


def import_json(path: str) -> tuple[Grid, ClueStore, PuzzleMeta]:
    with open(path, "r", encoding="utf-8") as f:
        return loads_json(f.read())


def export_json_to_dir(directory: Union[str, Path], filename: str, grid: Grid, clues: ClueStore, meta: Optional[PuzzleMeta] = None) -> str:
    dir_path = Path(directory)
    dir_path.mkdir(parents=True, exist_ok=True)
    out_path = dir_path / filename
    export_json(str(out_path), grid, clues, meta)
    return str(out_path)
