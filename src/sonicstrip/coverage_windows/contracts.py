from dataclasses import dataclass

from ..track_map.contracts import number


@dataclass(frozen=True, order=True)
class Window:
    start: int
    stop: int

    @classmethod
    def parse(cls, data):
        if not isinstance(data, dict):
            raise ValueError("expected range object")
        start = number(data, "start", -10**8, 10**8 + 3999)
        stop = number(data, "stop", start + 1, 10**8 + 4000)
        return cls(start, stop)

    @property
    def length(self):
        return self.stop - self.start

    def document(self):
        return {"start": self.start, "stop": self.stop}

    def contains(self, other):
        return self.start <= other.start and other.stop <= self.stop


@dataclass(frozen=True)
class ValidatedPlan:
    panel: str
    windows: tuple[Window, ...]
    material: int
    support: int
    strategy: dict | None = None

    def document(self):
        document = {
            "panel": self.panel,
            "windows": [window.document() for window in self.windows],
            "material_cells": self.material,
            "support_cells": self.support,
            "total_cells": self.material + self.support,
            "entries": len(self.windows),
        }
        if self.strategy is not None:
            document["strategy"] = self.strategy
        return document
