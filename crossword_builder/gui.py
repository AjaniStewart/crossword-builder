from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Literal, Optional, Tuple
from datetime import datetime
from pathlib import Path
import re

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox
    from tkinter import simpledialog
except Exception as e:  # pragma: no cover
    raise RuntimeError(
        "tkinter is required to run the GUI. On macOS, install a Python that bundles Tk (often python.org)."
    ) from e

from .clues import ClueStore
from .model import Direction, Grid, compute_numbering, entry_for_cell, is_start_of_entry, prev_cell_in_direction
from .serialize import PuzzleMeta, export_json, export_json_to_dir, import_json
from .pdf_export import export_pdf


@dataclass
class UIState:
    direction: Direction = "across"
    selected: Optional[Tuple[int, int]] = None
    numbering: Optional[Dict[Tuple[int, int], int]] = None


class CrosswordApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Crossword Builder")

        self.grid_model = Grid(rows=15, cols=15)
        self.clues = ClueStore()
        self.meta = PuzzleMeta()
        self.state = UIState(direction="across", selected=(0, 0))

        # Cell size is dynamically computed to fit the current canvas.
        self.cell_size = 32
        self.pad = 10
        self._setting_size_programmatically = False

        self._build_ui()
        self._recompute_numbering(prune_clues=True)
        self._redraw()

    def _build_ui(self) -> None:
        root = tk.Frame(self)
        root.pack(fill=tk.BOTH, expand=True)

        left = tk.Frame(root)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        right = tk.Frame(root, padx=12, pady=12)
        right.pack(side=tk.RIGHT, fill=tk.Y)

        # Canvas (grid)
        self.canvas = tk.Canvas(left, bg="white", highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Double-Button-1>", self._on_double_click)
        self.canvas.bind("<Key>", self._on_key)
        self.canvas.bind("<Configure>", self._on_canvas_configure)

        # Right panel
        tk.Label(right, text="Grid Size").pack(anchor="w")
        size_row = tk.Frame(right)
        size_row.pack(fill=tk.X, pady=(4, 12))

        self.rows_var = tk.IntVar(value=self.grid_model.rows)
        self.cols_var = tk.IntVar(value=self.grid_model.cols)

        self.preset_var = tk.StringVar(value="Normal (15x15)")
        self._size_presets: Dict[str, Tuple[int, int]] = {
            "Mini (5x5)": (5, 5),
            "Normal (15x15)": (15, 15),
            "Sunday (21x21)": (21, 21),
        }

        tk.Label(size_row, text="Rows").grid(row=0, column=0, sticky="w")
        tk.Spinbox(size_row, from_=3, to=40, width=6, textvariable=self.rows_var).grid(
            row=0, column=1, sticky="w", padx=(6, 12)
        )
        tk.Label(size_row, text="Cols").grid(row=0, column=2, sticky="w")
        tk.Spinbox(size_row, from_=3, to=40, width=6, textvariable=self.cols_var).grid(
            row=0, column=3, sticky="w", padx=(6, 0)
        )

        tk.Label(size_row, text="Preset").grid(row=1, column=0, sticky="w", pady=(8, 0))
        preset_menu = tk.OptionMenu(
            size_row,
            self.preset_var,
            "Custom",
            *self._size_presets.keys(),
            command=lambda _v: self._on_preset_change(),
        )
        preset_menu.grid(row=1, column=1, columnspan=3, sticky="we", pady=(8, 0))

        self.rows_var.trace_add("write", lambda *_args: self._sync_preset_from_size())
        self.cols_var.trace_add("write", lambda *_args: self._sync_preset_from_size())

        tk.Button(right, text="New Grid", command=self._new_grid).pack(fill=tk.X, pady=(0, 12))

        # Direction
        tk.Label(right, text="Entry Direction").pack(anchor="w")
        self.direction_var = tk.StringVar(value=self.state.direction)
        dir_row = tk.Frame(right)
        dir_row.pack(fill=tk.X, pady=(4, 12))
        tk.Radiobutton(dir_row, text="Across", value="across", variable=self.direction_var, command=self._on_dir_change).pack(
            side=tk.LEFT
        )
        tk.Radiobutton(dir_row, text="Down", value="down", variable=self.direction_var, command=self._on_dir_change).pack(
            side=tk.LEFT, padx=(12, 0)
        )

        # Clue editor
        self.clue_title = tk.Label(right, text="Clue", font=("TkDefaultFont", 12, "bold"))
        self.clue_title.pack(anchor="w")
        self.clue_text = tk.Text(right, width=32, height=6, wrap="word")
        self.clue_text.pack(fill=tk.X, pady=(6, 12))
        self.clue_text.bind("<KeyRelease>", self._on_clue_change)

        # Metadata
        tk.Label(right, text="Name").pack(anchor="w")
        self.title_var = tk.StringVar(value="")
        title_entry = tk.Entry(right, textvariable=self.title_var)
        title_entry.pack(fill=tk.X, pady=(4, 12))
        title_entry.bind("<KeyRelease>", lambda _e: self._on_meta_change())

        # Export
        tk.Button(right, text="Save Crossword", command=self._save_local).pack(fill=tk.X)
        tk.Button(right, text="Load Crossword", command=self._load_local).pack(fill=tk.X, pady=(6, 0))
        tk.Button(right, text="Export PDF", command=self._export_pdf).pack(fill=tk.X, pady=(12, 0))
        tk.Button(right, text="Export JSON", command=self._export_json).pack(fill=tk.X, pady=(12, 0))

        # Help
        help_text = (
            "Controls:\n"
            "- Click: select cell\n"
            "- Double-click: toggle block\n"
            "- Letters: fill\n"
            "- Backspace: clear\n"
            "- Space: toggle block\n"
            "- Tab: toggle direction\n"
            "- Arrows: move selection"
        )
        tk.Label(right, text=help_text, justify=tk.LEFT, fg="white").pack(anchor="w", pady=(12, 0))

    def _on_canvas_configure(self, _event) -> None:
        # Keep squares fitting the available space when the window is resized.
        self._redraw()

    def _compute_cell_size_to_fit(self) -> int:
        # Use the current canvas size so changing grid size scales squares, not the window.
        cw = int(self.canvas.winfo_width())
        ch = int(self.canvas.winfo_height())
        if cw <= 1 or ch <= 1:
            return self.cell_size

        avail_w = max(1, cw - 2 * self.pad)
        avail_h = max(1, ch - 2 * self.pad)
        size = min(avail_w // self.grid_model.cols, avail_h // self.grid_model.rows)
        # Clamp so the UI stays usable.
        size = max(12, min(60, int(size)))
        return max(1, size)

    def _on_preset_change(self) -> None:
        preset = self.preset_var.get()
        if preset == "Custom":
            return
        dims = self._size_presets.get(preset)
        if dims is None:
            return
        rows, cols = dims
        self._setting_size_programmatically = True
        try:
            self.rows_var.set(rows)
            self.cols_var.set(cols)
        finally:
            self._setting_size_programmatically = False

        # Selecting a preset should immediately create a new grid.
        self._new_grid()

    def _sync_preset_from_size(self) -> None:
        if self._setting_size_programmatically:
            return
        rows = int(self.rows_var.get())
        cols = int(self.cols_var.get())
        for name, (pr, pc) in self._size_presets.items():
            if rows == pr and cols == pc:
                self.preset_var.set(name)
                return
        self.preset_var.set("Custom")

    def _canvas_dims(self) -> tuple[int, int]:
        w = self.pad * 2 + self.grid_model.cols * self.cell_size
        h = self.pad * 2 + self.grid_model.rows * self.cell_size
        return w, h

    def _recompute_numbering(self, *, prune_clues: bool) -> None:
        numbering = compute_numbering(self.grid_model, min_len=2)
        self.state.numbering = numbering

        if prune_clues:
            valid_across: set[int] = set()
            valid_down: set[int] = set()
            for (r, c), num in numbering.items():
                if is_start_of_entry(self.grid_model, r, c, "across", min_len=2):
                    valid_across.add(num)
                if is_start_of_entry(self.grid_model, r, c, "down", min_len=2):
                    valid_down.add(num)
            self.clues.prune_to_valid_numbers(valid_across, valid_down)

    def _redraw(self) -> None:
        self.canvas.delete("all")

        # Recompute cell size so the full grid fits the current canvas.
        self.cell_size = self._compute_cell_size_to_fit()

        w, h = self._canvas_dims()
        self.canvas.config(scrollregion=(0, 0, w, h))

        numbering = self.state.numbering or {}

        num_font_size = max(7, int(self.cell_size * 0.25))
        letter_font_size = max(10, int(self.cell_size * 0.45))

        # Row/column highlight (based on current direction + selection)
        if self.state.selected is not None and self.grid_model.in_bounds(self.state.selected[0], self.state.selected[1]):
            sr, sc = self.state.selected
            if self.state.direction == "across":
                x1 = self.pad
                x2 = self.pad + self.grid_model.cols * self.cell_size
                y1 = self.pad + sr * self.cell_size
                y2 = y1 + self.cell_size
            else:
                x1 = self.pad + sc * self.cell_size
                x2 = x1 + self.cell_size
                y1 = self.pad
                y2 = self.pad + self.grid_model.rows * self.cell_size
            self.canvas.create_rectangle(x1, y1, x2, y2, fill="gray92", outline="")

        for r in range(self.grid_model.rows):
            for c in range(self.grid_model.cols):
                x1 = self.pad + c * self.cell_size
                y1 = self.pad + r * self.cell_size
                x2 = x1 + self.cell_size
                y2 = y1 + self.cell_size

                cell = self.grid_model.cell(r, c)
                fill = "black" if cell.is_block else "white"
                outline = "#333"

                self.canvas.create_rectangle(x1, y1, x2, y2, fill=fill, outline=outline)

                if not cell.is_block:
                    num = numbering.get((r, c))
                    if num is not None:
                        self.canvas.create_text(
                            x1 + 4,
                            y1 + 3,
                            text=str(num),
                            anchor="nw",
                            fill="#111",
                            font=("TkDefaultFont", num_font_size),
                        )

                    if cell.char:
                        self.canvas.create_text(
                            (x1 + x2) / 2,
                            (y1 + y2) / 2,
                            text=cell.char,
                            fill="#111",
                            font=("TkDefaultFont", letter_font_size, "bold"),
                        )

        # Selection highlight
        if self.state.selected is not None:
            sr, sc = self.state.selected
            if self.grid_model.in_bounds(sr, sc):
                x1 = self.pad + sc * self.cell_size
                y1 = self.pad + sr * self.cell_size
                x2 = x1 + self.cell_size
                y2 = y1 + self.cell_size
                self.canvas.create_rectangle(x1, y1, x2, y2, outline="#1a73e8", width=3)

        self._refresh_clue_panel()

    def _cell_from_xy(self, x: int, y: int) -> Optional[Tuple[int, int]]:
        x -= self.pad
        y -= self.pad
        if x < 0 or y < 0:
            return None
        c = x // self.cell_size
        r = y // self.cell_size
        if not self.grid_model.in_bounds(int(r), int(c)):
            return None
        return int(r), int(c)

    def _on_click(self, event) -> None:
        cell = self._cell_from_xy(event.x, event.y)
        if cell is None:
            return
        self.state.selected = cell
        self.canvas.focus_set()
        self._redraw()

    def _on_double_click(self, event) -> None:
        cell = self._cell_from_xy(event.x, event.y)
        if cell is None:
            return
        r, c = cell
        self.grid_model.toggle_block(r, c)
        if self.grid_model.is_block(r, c) and self.state.selected == (r, c):
            # Move selection off a block if possible.
            self.state.selected = None
        self._recompute_numbering(prune_clues=True)
        self._redraw()

    def _on_dir_change(self) -> None:
        v: Literal["across", "down"] = self.direction_var.get()  # type: ignore[assignment]
        self.state.direction = v
        self._redraw()

    def _toggle_direction(self) -> None:
        self.state.direction = "down" if self.state.direction == "across" else "across"
        self.direction_var.set(self.state.direction)

    def _on_key(self, event) -> None:
        if self.state.selected is None:
            return
        r, c = self.state.selected

        if event.keysym in ("Tab", "Return"):
            self._toggle_direction()
            self._redraw()
            return

        if event.keysym in ("Up", "Down", "Left", "Right"):
            dr, dc = {
                "Up": (-1, 0),
                "Down": (1, 0),
                "Left": (0, -1),
                "Right": (0, 1),
            }[event.keysym]
            nr, nc = r + dr, c + dc
            if self.grid_model.in_bounds(nr, nc):
                self.state.selected = (nr, nc)
                self._redraw()
            return

        if event.keysym == "space":
            self.grid_model.toggle_block(r, c)
            self._recompute_numbering(prune_clues=True)
            self._redraw()
            return

        if event.keysym == "BackSpace":
            # Typical crossword-editor behavior:
            # - If current cell has a letter, clear it then move back.
            # - If current cell is empty, move back and clear that cell.
            cell = self.grid_model.cell(r, c)
            if cell.char:
                self.grid_model.clear_char(r, c)
                prev_cell = prev_cell_in_direction(self.grid_model, r, c, self.state.direction)
                if prev_cell is not None:
                    self.state.selected = prev_cell
            else:
                prev_cell = prev_cell_in_direction(self.grid_model, r, c, self.state.direction)
                if prev_cell is not None:
                    pr, pc = prev_cell
                    self.grid_model.clear_char(pr, pc)
                    self.state.selected = prev_cell
            self._redraw()
            return

        ch = event.char
        if ch and ch.isalpha():
            self.grid_model.set_char(r, c, ch)
            # advance within direction if possible
            if self.state.direction == "across":
                nr, nc = r, c + 1
            else:
                nr, nc = r + 1, c
            if self.grid_model.in_bounds(nr, nc) and not self.grid_model.is_block(nr, nc):
                self.state.selected = (nr, nc)
            self._redraw()

    def _current_entry_key(self) -> Optional[Tuple[Direction, int]]:
        if self.state.selected is None:
            return None
        numbering = self.state.numbering or {}
        entry = entry_for_cell(self.grid_model, self.state.selected[0], self.state.selected[1], self.state.direction, numbering)
        if entry is None:
            return None
        return entry.direction, entry.number

    def _refresh_clue_panel(self) -> None:
        key = self._current_entry_key()
        if key is None:
            self.clue_title.config(text="Clue")
            self._set_clue_text("", enabled=False)
            return

        direction, number = key
        label = f"{direction.title()} {number}"
        self.clue_title.config(text=label)
        self._set_clue_text(self.clues.get(direction, number), enabled=True)

    def _set_clue_text(self, text: str, *, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        # Only update if different, to avoid cursor jumps.
        current = self.clue_text.get("1.0", "end-1c")
        self.clue_text.config(state="normal")
        if current != text:
            self.clue_text.delete("1.0", "end")
            self.clue_text.insert("1.0", text)
        self.clue_text.config(state=state)

    def _on_clue_change(self, _event) -> None:
        key = self._current_entry_key()
        if key is None:
            return
        direction, number = key
        text = self.clue_text.get("1.0", "end-1c")
        self.clues.set(direction, number, text)

    def _on_meta_change(self) -> None:
        self.meta.title = self.title_var.get()

    def _crosswords_dir(self) -> Path:
        # Local folder for saving/loading puzzles.
        p = Path.cwd() / "crosswords"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _exports_dir(self) -> Path:
        p = Path.cwd() / "exports"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _safe_filename_base(self) -> str:
        title = (self.title_var.get() or "").strip()
        base = title if title else "crossword"
        base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._-")
        return base or "crossword"

    def _ensure_named(self, *, purpose: str) -> bool:
        """Ensure the puzzle has a name.

        Uses the Name field (meta.title). If missing, prompts once and stores it.
        """
        current = (self.title_var.get() or "").strip()
        if current:
            self._on_meta_change()
            return True

        name = simpledialog.askstring(
            purpose,
            "Crossword name:",
            initialvalue="crossword",
            parent=self,
        )
        if name is None:
            return False
        name = name.strip()
        if not name:
            messagebox.showerror(purpose, "Please enter a crossword name.")
            return False

        self.title_var.set(name)
        self._on_meta_change()
        return True

    def _save_local(self) -> None:
        if not self._ensure_named(purpose="Save Crossword"):
            return
        filename = f"{self._safe_filename_base()}.json"
        out_path_obj = self._crosswords_dir() / filename
        if out_path_obj.exists():
            ok = messagebox.askyesno(
                "Overwrite?",
                f"A file named '{filename}' already exists in crosswords/.\n\nOverwrite it?",
                parent=self,
            )
            if not ok:
                return
        try:
            out_path = export_json_to_dir(self._crosswords_dir(), filename, self.grid_model, self.clues, self.meta)
        except Exception as e:
            messagebox.showerror("Save failed", str(e))
            return
        messagebox.showinfo("Saved", f"Saved to:\n{out_path}")

    def _load_local(self) -> None:
        folder = self._crosswords_dir()
        path = filedialog.askopenfilename(
            title="Load Crossword",
            initialdir=str(folder),
            filetypes=[("JSON", "*.json")],
        )
        if not path:
            return
        try:
            grid, clues, meta = import_json(path)
        except Exception as e:
            messagebox.showerror("Load failed", str(e))
            return

        self.grid_model = grid
        self.clues = clues
        self.meta = meta

        # Sync UI state
        self._setting_size_programmatically = True
        try:
            self.rows_var.set(self.grid_model.rows)
            self.cols_var.set(self.grid_model.cols)
        finally:
            self._setting_size_programmatically = False
        self._sync_preset_from_size()

        self.title_var.set(self.meta.title)
        self.state.selected = (0, 0) if self.grid_model.rows > 0 and self.grid_model.cols > 0 else None
        self._recompute_numbering(prune_clues=True)
        self._redraw()

    def _new_grid(self) -> None:
        rows = int(self.rows_var.get())
        cols = int(self.cols_var.get())
        self.grid_model = Grid(rows=rows, cols=cols)
        self.clues = ClueStore()
        self.state.selected = (0, 0)
        self._recompute_numbering(prune_clues=False)
        self._redraw()

    def _export_json(self) -> None:
        if not self._ensure_named(purpose="Export Crossword (JSON)"):
            return
        default_base = self._safe_filename_base()
        path = filedialog.asksaveasfilename(
            title="Export Crossword (JSON)",
            defaultextension=".json",
            initialdir=str(self._exports_dir()),
            initialfile=f"{default_base}.json",
            filetypes=[("JSON", "*.json")],
        )
        if not path:
            return
        try:
            export_json(path, self.grid_model, self.clues, self.meta)
        except Exception as e:
            messagebox.showerror("Export failed", str(e))
            return
        messagebox.showinfo("Export", f"Saved to:\n{path}")

    def _export_pdf(self) -> None:
        # Export a shareable PDF without filled answers.
        if not self._ensure_named(purpose="Export PDF"):
            return

        out_path = self._exports_dir() / f"{self._safe_filename_base()}.pdf"
        if out_path.exists():
            ok = messagebox.askyesno(
                "Overwrite?",
                f"A file named '{out_path.name}' already exists in exports/.\n\nOverwrite it?",
                parent=self,
            )
            if not ok:
                return

        try:
            export_pdf(str(out_path), self.grid_model, self.clues, self.meta, with_answers=False)
        except Exception as e:
            messagebox.showerror("Export failed", str(e))
            return
        messagebox.showinfo("Export", f"Saved to:\n{out_path}")


def main() -> None:
    app = CrosswordApp()
    app.mainloop()
