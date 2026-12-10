from dataclasses import replace

from ..coverage_windows.service import compare_routes, schedule, travel
from ..echo_intake.service import Signals
from ..echo_stats.service import compare, level_at, screen, thresholds
from ..evidence_view import build_evidence, build_strategy
from ..retrace_work.service import WorkOrders
from ..storage import field
from ..track_map.contracts import number
from ..track_map.service import Geometry
from ..travel_receipt.service import Motion
from .contracts import PanelOrder


class Station:
    def __init__(self, db):
        self.geometry = Geometry(db)
        self.echo = Signals(db)
        self.orders = WorkOrders(db)
        self.motion = Motion(db)

    def grid(self, request):
        return self.geometry.read(field(request, "panel")).document()

    def safe_travel(self, request):
        return travel(request, self.geometry)

    def screen(self, request):
        return screen(request, self.echo)

    def compare(self, request):
        return compare(request, self.echo)

    def preview(self, request):
        return schedule(request, self.geometry).document()

    def plan(self, request):
        plan = schedule(request, self.geometry)
        result = screen(request, self.echo)
        return self.orders.submit(request, plan, result)

    def evidence(self, request):
        return build_evidence(request, self.geometry, self.echo)

    def retrace_plan(self, request):
        """Issue an evidence-backed strategy plan with coverage and cost."""
        panel = field(request, "panel")
        limit = number(request, "limit", 0, 10**10)
        choice = request.get("strategy", "precise-split")
        evidence = build_evidence({"panel": panel, "limit": limit}, self.geometry, self.echo)
        track = self.geometry.read(panel)
        validated, meta = build_strategy(track, evidence, choice)
        plan = replace(validated, strategy=meta)
        result = screen({"panel": panel, "limit": limit}, self.echo)
        order = self.orders.submit(request, plan, result)
        return {
            "panel": panel,
            "limit": limit,
            "strategy": meta,
            "evidence": evidence,
            "order": order,
        }

    def remainder(self, request):
        return self.motion.remainder(request, self.orders)

    def check_integrity(self, request):
        return self.motion.integrity(request, self.orders)

    def closeout(self, request):
        entry = PanelOrder.parse(request)
        order = self.orders.order(entry.scope())
        if order["panel"] != entry.panel:
            raise ValueError("order belongs to a different panel")
        actual = self.check_integrity(request)["actual"]
        return {
            **entry.scope(),
            "movement_verified": not actual["remaining_cells"],
            "covered_cells": actual["covered"],
            "remaining_cells": actual["remaining_cells"],
        }

    def threshold_report(self, request):
        self.grid(request)
        return thresholds(request, self.echo)

    def reading(self, request):
        position = request.get("position")
        local = self.geometry.stencil({**request, "positions": [position]})["cells"][0]
        return {**level_at(request, self.echo), "encoder_state": local["state"]}

    def routes_report(self, request):
        return compare_routes(request, self.geometry)

    def receipt_book(self, request):
        return self.motion.passes(request, self.orders)

    def region_passes(self, request):
        return self.motion.verify_region(request, self.orders)

    def station_totals(self, request):
        capacity = self.geometry.capacity(request)
        recordings = self.echo.inventory(request)
        history = self.orders.history(request)
        return {
            "panel": capacity["panel"],
            "physical_capacity": capacity,
            "echo_uploads": len(recordings["batches"]),
            "echo_rows": recordings["count"],
            "orders": history["total"],
            "pending_legs": sum(item["remaining_legs"] for item in history["orders"]),
        }

    def leg_report(self, request):
        return self.motion.leg_report(request, self.orders)

    def shift_recap(self, request):
        panel = field(request, "panel")
        shift = field(request, "shift")
        history = self.orders.history({"panel": panel, "shift": shift})
        details = []
        for row in history["orders"]:
            detail = self.closeout({"panel": panel, "order": row["order"]})
            details.append({
                "order": row["order"],
                "machine": row["machine"],
                "covered_cells": detail["covered_cells"],
                "remaining_cells": detail["remaining_cells"],
            })
        return {"panel": panel, "shift": shift, "order_totals": details}
