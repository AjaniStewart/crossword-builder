from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Direction = Literal["across", "down"]


@dataclass
class ClueStore:
    across: dict[int, str] = field(default_factory=dict)
    down: dict[int, str] = field(default_factory=dict)

    def get(self, direction: Direction, number: int) -> str:
        d = self.across if direction == "across" else self.down
        return d.get(number, "")

    def set(self, direction: Direction, number: int, text: str) -> None:
        text = text.rstrip("\n")
        d = self.across if direction == "across" else self.down
        if text.strip() == "":
            d.pop(number, None)
        else:
            d[number] = text

    def prune_to_valid_numbers(self, valid_across: set[int], valid_down: set[int]) -> None:
        self.across = {k: v for k, v in self.across.items() if k in valid_across}
        self.down = {k: v for k, v in self.down.items() if k in valid_down}
