from dataclasses import dataclass

from ..storage import digest, field


@dataclass(frozen=True)
class Retrace:
    panel: str
    shift: str
    machine: str
    plan: dict
    alert_summary: dict

    @classmethod
    def create(cls, request, plan, report):
        return cls(plan.panel, field(request, "shift"), field(request, "machine"), plan.document(), report)

    def document(self):
        return {
            "panel": self.panel,
            "shift": self.shift,
            "machine": self.machine,
            "plan": self.plan,
            "alert_summary": self.alert_summary,
        }

    @property
    def order(self):
        return digest(self.document())


def summarize(record):
    states = record["status"]
    return {
        "order": record["order"],
        "machine": record["machine"],
        "version_at_creation": record["alert_summary"]["limit"],
        "planned_legs": len(states),
        "remaining_legs": states.count("ready"),
        "completed_legs": states.count("complete"),
    }
