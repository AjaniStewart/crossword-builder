from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Sequence, Tuple

from fpdf import FPDF

from .clues import ClueStore
from .model import Grid, compute_numbering, is_start_of_entry
from .serialize import PuzzleMeta


@dataclass
class _ClueLine:
    number: int
    text: str


def _sorted_numbers(numbering: dict[tuple[int, int], int]) -> list[tuple[tuple[int, int], int]]:
    return sorted(numbering.items(), key=lambda kv: kv[1])


def _build_clue_lists(grid: Grid, clues: ClueStore) -> tuple[list[_ClueLine], list[_ClueLine]]:
    numbering = compute_numbering(grid, min_len=2)
    across: list[_ClueLine] = []
    down: list[_ClueLine] = []

    for (r, c), n in _sorted_numbers(numbering):
        if is_start_of_entry(grid, r, c, "across", min_len=2):
            across.append(_ClueLine(number=n, text=clues.get("across", n)))
        if is_start_of_entry(grid, r, c, "down", min_len=2):
            down.append(_ClueLine(number=n, text=clues.get("down", n)))

    return across, down


def _wrap_line_count(pdf: FPDF, text: str, width: float) -> int:
    # Approximate multi_cell wrapping using current font metrics.
    text = text.strip()
    if not text:
        return 1

    words = text.split()
    lines = 1
    cur = ""
    for w in words:
        candidate = (cur + " " + w).strip()
        if pdf.get_string_width(candidate) <= width:
            cur = candidate
            continue
        # If a single word is too wide, force it on its own line.
        if not cur:
            lines += 1 if lines > 0 else 1
            cur = w
        else:
            lines += 1
            cur = w
    return max(1, lines)


def _estimate_clues_height_mm(
    pdf: FPDF,
    clue_title: str,
    items: Sequence[_ClueLine],
    width: float,
    *,
    font_size: int,
) -> float:
    # Title
    pdf.set_font("Helvetica", "B", font_size)
    title_h = pdf.font_size * 1.6

    pdf.set_font("Helvetica", "", font_size)
    line_h = pdf.font_size * 1.35

    h = title_h
    for it in items:
        prefix = f"{it.number}. "
        body = it.text.strip() if it.text else ""
        text = prefix + body
        h += _wrap_line_count(pdf, text, width) * line_h
        h += line_h * 0.15

    return h


@dataclass
class _Layout:
    cell_mm: float
    grid_x: float
    grid_y: float
    grid_w: float
    grid_h: float
    clue_x: float
    clue_y: float
    clue_w: float
    clue_font: int


def _choose_layout(pdf: FPDF, grid: Grid, clues: ClueStore, meta: PuzzleMeta) -> tuple[_Layout, bool]:
    # Returns (layout, fits_on_one_page)
    margin = 10.0
    gap = 8.0

    page_w = pdf.w
    page_h = pdf.h

    # Header estimate
    header_h = 0.0
    if meta.title.strip():
        header_h += 10.0
    header_h += 4.0

    top_y = margin + header_h
    avail_h = page_h - margin - top_y
    avail_w = page_w - 2 * margin

    across, down = _build_clue_lists(grid, clues)

    best: _Layout | None = None
    best_fits = False

    # Try to fit on one page by varying grid/clue proportions + font sizes.
    grid_fracs = [0.60, 0.55, 0.50, 0.45]
    clue_fonts = [10, 9, 8, 7]

    for gf in grid_fracs:
        grid_target_w = avail_w * gf
        clue_w = avail_w - grid_target_w - gap
        if clue_w < 50:
            continue

        cell_mm = min(grid_target_w / grid.cols, avail_h / grid.rows)
        cell_mm = max(4.5, cell_mm)
        grid_w = cell_mm * grid.cols
        grid_h = cell_mm * grid.rows

        for font in clue_fonts:
            # Estimate clue height; both sections stacked.
            clue_h = 0.0
            clue_h += _estimate_clues_height_mm(pdf, "ACROSS", across, clue_w, font_size=font)
            clue_h += 6.0
            clue_h += _estimate_clues_height_mm(pdf, "DOWN", down, clue_w, font_size=font)

            fits = (grid_h <= avail_h) and (clue_h <= avail_h)

            layout = _Layout(
                cell_mm=cell_mm,
                grid_x=margin,
                grid_y=top_y,
                grid_w=grid_w,
                grid_h=grid_h,
                clue_x=margin + grid_w + gap,
                clue_y=top_y,
                clue_w=clue_w,
                clue_font=font,
            )

            if fits:
                if best is None or layout.cell_mm > best.cell_mm or (layout.cell_mm == best.cell_mm and font > best.clue_font):
                    best = layout
                    best_fits = True
            elif best is None:
                best = layout

    if best is None:
        # Very defensive; should never happen.
        best = _Layout(
            cell_mm=6.0,
            grid_x=margin,
            grid_y=top_y,
            grid_w=6.0 * grid.cols,
            grid_h=6.0 * grid.rows,
            clue_x=margin,
            clue_y=top_y,
            clue_w=avail_w,
            clue_font=9,
        )
        best_fits = False

    return best, best_fits


def _draw_header(pdf: FPDF, meta: PuzzleMeta) -> float:
    margin = 10.0
    y = margin

    if meta.title.strip():
        pdf.set_xy(margin, y)
        pdf.set_font("Helvetica", "B", 16)
        pdf.cell(0, 8, meta.title.strip(), ln=1)
        y = pdf.get_y()

    # Keep a small gap even if title missing.
    pdf.set_xy(margin, y)
    pdf.set_font("Helvetica", "", 10)
    y += 4.0
    return y


def _draw_grid(pdf: FPDF, grid: Grid, layout: _Layout, *, with_answers: bool) -> None:
    numbering = compute_numbering(grid, min_len=2)

    pdf.set_line_width(0.3)
    pdf.set_draw_color(0, 0, 0)

    # Dynamic font sizes based on cell size
    # NOTE: In fpdf2, `text(x, y, ...)` uses `y` as a baseline, not a top-left.
    # So we compute y offsets using `pdf.font_size` (in current units, mm).
    # Keep clue numbers small relative to the cell.
    num_font = max(5, min(9, int(layout.cell_mm * 0.85)))
    letter_font = max(10, int(layout.cell_mm * 3.0))
    inset_x = max(0.6, layout.cell_mm * 0.08)
    inset_y = max(0.6, layout.cell_mm * 0.10)

    for r in range(grid.rows):
        for c in range(grid.cols):
            x = layout.grid_x + c * layout.cell_mm
            y = layout.grid_y + r * layout.cell_mm
            cell = grid.cell(r, c)

            if cell.is_block:
                pdf.set_fill_color(0, 0, 0)
                pdf.rect(x, y, layout.cell_mm, layout.cell_mm, style="F")
                pdf.set_fill_color(255, 255, 255)
                pdf.rect(x, y, layout.cell_mm, layout.cell_mm)
                continue

            pdf.rect(x, y, layout.cell_mm, layout.cell_mm)

            n = numbering.get((r, c))
            if n is not None:
                pdf.set_font("Helvetica", "", num_font)
                pdf.set_text_color(0, 0, 0)
                # Place number near the top-left; `y` must be the baseline.
                pdf.text(x + inset_x, y + inset_y + pdf.font_size, str(n))

            if with_answers and cell.char:
                pdf.set_font("Helvetica", "B", letter_font)
                pdf.text(x + layout.cell_mm * 0.35, y + layout.cell_mm * 0.70, cell.char)


def _draw_clue_section(
    pdf: FPDF,
    title: str,
    items: Sequence[_ClueLine],
    x: float,
    y: float,
    w: float,
    *,
    font_size: int,
    margin_bottom: float,
) -> float:
    pdf.set_xy(x, y)
    pdf.set_font("Helvetica", "B", font_size)
    pdf.cell(w, pdf.font_size * 1.6, title, ln=1)

    pdf.set_font("Helvetica", "", font_size)
    line_h = pdf.font_size * 1.35

    for it in items:
        prefix = f"{it.number}. "
        body = it.text.strip() if it.text else ""
        txt = prefix + body

        # Page break if needed
        if pdf.get_y() + line_h * 2 > pdf.h - margin_bottom:
            pdf.add_page()
            pdf.set_xy(x, margin_bottom)
            pdf.set_font("Helvetica", "B", font_size)
            pdf.cell(w, pdf.font_size * 1.6, f"{title} (cont.)", ln=1)
            pdf.set_font("Helvetica", "", font_size)

        pdf.set_x(x)
        pdf.multi_cell(w, line_h, txt)
        pdf.ln(line_h * 0.15)

    return pdf.get_y()


def export_pdf(path: str, grid: Grid, clues: ClueStore, meta: PuzzleMeta, *, with_answers: bool = False) -> None:
    """Export a printable crossword PDF.

    - Always renders blocks + numbering.
    - Renders filled letters only if with_answers=True.
    - Includes Across/Down clue lists.
    """
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    pdf = FPDF(orientation="P", unit="mm", format="Letter")
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()

    header_y = _draw_header(pdf, meta)

    layout, fits_one_page = _choose_layout(pdf, grid, clues, meta)

    # Ensure layout grid_y aligns with actual header.
    layout.grid_y = header_y
    layout.clue_y = header_y

    _draw_grid(pdf, grid, layout, with_answers=with_answers)

    across, down = _build_clue_lists(grid, clues)

    margin_bottom = 10.0
    y = layout.clue_y
    y = _draw_clue_section(
        pdf,
        "ACROSS",
        across,
        layout.clue_x,
        y,
        layout.clue_w,
        font_size=layout.clue_font,
        margin_bottom=margin_bottom,
    )
    y += 4.0
    _draw_clue_section(
        pdf,
        "DOWN",
        down,
        layout.clue_x,
        y,
        layout.clue_w,
        font_size=layout.clue_font,
        margin_bottom=margin_bottom,
    )

    pdf.output(str(out_path))
