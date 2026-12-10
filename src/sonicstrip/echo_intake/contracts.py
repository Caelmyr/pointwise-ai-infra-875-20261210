from dataclasses import dataclass

from ..storage import field
from ..track_map.contracts import number


@dataclass(frozen=True)
class Echo:
    event: str
    position: int
    amplitude: int
    gain: int
    useful: bool

    @classmethod
    def parse(cls, raw):
        if not isinstance(raw, dict):
            raise ValueError("an echo must be a JSON object")
        return cls(
            field(raw, "event"), number(raw, "position", -10**8, 10**8 + 3999),
            number(raw, "amplitude", 0, 10**10), number(raw, "gain", 1, 1000000),
            field(raw, "useful", bool),
        )

    def document(self):
        return {
            "event": self.event,
            "position": self.position,
            "amplitude": self.amplitude,
            "gain": self.gain,
            "useful": self.useful,
        }


@dataclass(frozen=True)
class Upload:
    panel: str
    transmission: str
    rows: tuple[Echo, ...]

    @classmethod
    def parse(cls, body):
        rows = field(body, "rows", list)
        if not 1 <= len(rows) <= 16000:
            raise ValueError("invalid echo upload length")
        return cls(field(body, "panel"), field(body, "transmission"), tuple(map(Echo.parse, rows)))

    def document(self):
        return {"panel": self.panel, "transmission": self.transmission, "rows": [row.document() for row in self.rows]}
