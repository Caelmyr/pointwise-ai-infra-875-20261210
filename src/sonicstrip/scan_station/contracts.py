from dataclasses import dataclass

from ..storage import field


@dataclass(frozen=True)
class PanelOrder:
    panel: str
    order: str

    @classmethod
    def parse(cls, request):
        return cls(panel=field(request, "panel"), order=field(request, "order"))

    def scope(self):
        return {"panel": self.panel, "order": self.order}

