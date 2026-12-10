from ..http_api import UnknownOperation
from .station import Station


class Console:
    def __init__(self, path):
        self.station = Station(path)
        self.operations = {
            "register": self.station.geometry.register,
            "track": self.station.grid,
            "track-window": self.station.geometry.outline,
            "tracks": self.station.geometry.inventory,
            "travel": self.station.safe_travel,
            "intake": self.station.echo.ingest,
            "echo-inventory": self.station.echo.inventory,
            "echo-event": self.station.echo.positions,
            "screen": self.station.screen,
            "contrast": self.station.compare,
            "evidence": self.station.evidence,
            "retrace-plan": self.station.retrace_plan,
            "remainder": self.station.remainder,
            "preview": self.station.preview,
            "plan": self.station.plan,
            "order": self.station.orders.order,
            "orders": self.station.orders.history,
            "outstanding": self.station.orders.outstanding,
            "traverse": self.station.motion.traverse,
            "receipt": self.station.motion.receipt,
            "integrity": self.station.check_integrity,
            "closeout": self.station.closeout,
            "stencil": self.station.geometry.stencil,
            "capacity": self.station.geometry.capacity,
            "echo-quality": self.station.echo.drive_quality,
            "echo-range": self.station.echo.range_rows,
            "thresholds": self.station.threshold_report,
            "reading": self.station.reading,
            "compare-routes": self.station.routes_report,
            "machine-lineup": self.station.orders.machine_lineup,
            "plan-lengths": self.station.orders.plan_lengths,
            "passes": self.station.receipt_book,
            "region-passes": self.station.region_passes,
            "station-totals": self.station.station_totals,
            "leg-report": self.station.leg_report,
            "shift-recap": self.station.shift_recap,
        }

    def call(self, operation, payload):
        if not isinstance(payload, dict):
            raise ValueError("scan request must be an object")
        handler = self.operations.get(operation)
        if handler is None:
            raise UnknownOperation(operation)
        return handler(payload)
