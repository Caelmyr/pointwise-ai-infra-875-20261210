from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class Point:
    position: int
    exact: Fraction
    count: int
    event_ids: tuple[str, ...]

    def document(self):
        return {
            "position": self.position,
            "level": str(self.exact),
            "count": self.count,
            "events": list(self.event_ids),
        }


@dataclass(frozen=True)
class Profile:
    points: tuple[Point, ...]
    conflicts: tuple[str, ...]
    ignored: int
    duplicates: int

    def document(self):
        return {
            "points": [point.document() for point in self.points],
            "discarded_conflicts": list(self.conflicts),
            "ignored": self.ignored,
            "duplicates": self.duplicates,
        }
