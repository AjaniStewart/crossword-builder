
# Crossword Builder

Simple crossword builder with a desktop GUI. Vibe coded

## Run (uv)

- First-time setup (creates venv + installs this project so the `crossword-builder` script exists):
	- `uv sync`
- Run the app:
	- `uv run crossword-builder`

Alternative:

- `uv run python main.py`

If `uv run crossword-builder` says it can't spawn `crossword-builder`, it usually means the project hasn't been installed into the uv environment yet. Run `uv sync` once, or use:

- `uv run python -m crossword_builder.gui`

## Controls

- Click: select a cell
- Double-click: toggle a block (black square)
- Type letters A–Z: fill cells
- Backspace: clear a cell
- Space: toggle a block
- Tab: switch entry direction (Across/Down)
- Arrow keys: move selection

## Clues

Clues are edited by selecting an entry:

1. Select any cell in the entry.
2. Choose Across/Down.
3. Edit the clue text in the right panel (bound to the auto-numbered entry).

Numbers update automatically when blocks change.

## Export

Use **Export JSON** to save a `.json` file containing:

- grid size
- blocks and letters
- across/down clue text keyed by clue number
- basic metadata (title)

Use **Export PDF** to save a printable PDF to the `exports/` folder.

- The PDF includes the grid (blocks + numbering) and the Across/Down clues.
- The PDF does not include filled-in answers.
