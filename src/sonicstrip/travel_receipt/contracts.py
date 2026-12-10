from dataclasses import dataclass

from ..coverage_windows.contracts import Window
from ..storage import digest, field
from ..track_map.contracts import number


@dataclass(frozen=True)
class Traversal:
    order: str
    leg: int
    machine: str
    pass_id: str
    reached: Window
    peak: int

    @classmethod
    def parse(cls, request):
        return cls(
            field(request, "order"), number(request, "leg", 0, 3999),
            field(request, "machine"), field(request, "pass_id"),
            Window.parse(request), number(request, "peak", 0, 10**10),
        )

    def document(self):
        return {
            "order": self.order,
            "leg": self.leg,
            "machine": self.machine,
            "pass_id": self.pass_id,
            **self.reached.document(),
            "peak": self.peak,
        }

    @property
    def checksum(self):
        return digest(self.document())
