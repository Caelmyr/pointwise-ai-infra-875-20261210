from dataclasses import dataclass

from ..storage import field


def number(body, key, low, high):
    value = field(body, key, int)
    if not low <= value <= high:
        raise ValueError(f"{key} outside supported range")
    return value


@dataclass(frozen=True)
class Track:
    panel: str
    origin: int
    states: tuple[str, ...]
    max_cells: int
    max_entries: int

    @classmethod
    def parse(cls, body):
        grid = field(body, "cells", list)
        if not 1 <= len(grid) <= 4000:
            raise ValueError("expected 1 to 4000 grid cells")
        if any(type(cell) is not str or cell not in {"material", "support", "blocked"} for cell in grid):
            raise ValueError("unknown grid cell state")
        return cls(
            field(body, "panel"), number(body, "origin", -10**8, 10**8), tuple(grid),
            number(body, "max_cells", 1, 4000), number(body, "max_entries", 1, 4000),
        )

    @property
    def stop(self):
        return self.origin + len(self.states)

    def document(self):
        return {
            "panel": self.panel,
            "origin": self.origin,
            "cells": list(self.states),
            "max_cells": self.max_cells,
            "max_entries": self.max_entries,
        }

    def region(self, start, stop):
        if not self.origin <= start < stop <= self.stop:
            raise ValueError("span outside registered track")
        return self.states[start - self.origin:stop - self.origin]
