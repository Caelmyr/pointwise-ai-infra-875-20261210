from ..coverage_windows.contracts import Window
from ..coverage_windows.service import compare_windows
from ..storage import field
from .contracts import Traversal
from .passes import Footage


class Motion:
    def __init__(self, database):
        self.footage = Footage(database)

    def traverse(self, request):
        return self.footage.commit(Traversal.parse(request))

    def receipt(self, request):
        return self.footage.read(field(request, "order"), field(request, "pass_id"))

    def remainder(self, request, tracker):
        """True un-walked remainder of an order, derived from receipts.

        Queue leg status is only a report flag; this view subtracts every
        stored pass interval from each planned leg so a partial trip (for
        example a handover short run stopped mid-leg) never closes cells.
        """
        order = tracker.order(request)
        receipts = self.footage.list(order["order"])
        legs = []
        next_segments = []
        totals = {"planned_cells": 0, "covered_cells": 0, "remaining_cells": 0}
        for index, window_doc in enumerate(order["plan"]["windows"]):
            planned = Window.parse(window_doc)
            leg_receipts = [item for item in receipts if item.get("leg") == index]
            comparison = compare_windows([planned.document()], leg_receipts)
            if comparison["remaining_cells"] == 0:
                physical_state = "complete"
            elif comparison["covered"]:
                physical_state = "partial"
            else:
                physical_state = "open"
            passes = [{
                "pass_id": item["pass_id"],
                "machine": item["machine"],
                "start": item["start"],
                "stop": item["stop"],
                "actual_cells": item["actual_cells"],
                "peak": item["peak"],
                "receipt": item.get("receipt"),
            } for item in leg_receipts]
            legs.append({
                "leg": index,
                "queue_state": order["status"][index],
                "physical_state": physical_state,
                "passes": passes,
                **comparison,
            })
            totals["planned_cells"] += comparison["planned_cells"]
            totals["covered_cells"] += comparison["covered"]
            totals["remaining_cells"] += comparison["remaining_cells"]
            for segment in comparison["remaining"]:
                next_segments.append({"leg": index, **segment})
        return {
            "order": order["order"],
            "panel": order["panel"],
            "machine": order["machine"],
            "legs": legs,
            "remaining": next_segments,
            "resumable": totals["remaining_cells"] > 0,
            **totals,
        }

    def integrity(self, request, tracker):
        order = tracker.order(request)
        receipts = self.footage.list(order["order"])
        nominal = order["plan"]["windows"]
        actual = compare_windows(nominal, receipts)
        status = tracker.outstanding(request)
        return {
            "order": order["order"],
            "reported_complete_legs": order["status"].count("complete"),
            "reported_pending": status["pending"],
            "actual": actual,
            "passes": receipts,
        }

    def passes(self, request, tracker):
        order = tracker.order(request)
        matches = self.footage.list(order["order"])
        machine = request.get("machine")
        if machine is not None:
            machine = field(request, "machine")
            matches = [item for item in matches if item["machine"] == machine]
        return {
            "order": order["order"],
            "machine": machine,
            "passes": len(matches),
            "motion_cells_in_receipts": sum(item["actual_cells"] for item in matches),
            "receipts": matches,
        }

    def verify_region(self, request, tracker):
        from ..coverage_windows.contracts import Window
        from ..coverage_windows.service import covered_in_region

        order = tracker.order(request)
        region = Window.parse(request)
        receipts = self.footage.list(order["order"])
        outside = compare_windows([region.document()], order["plan"]["windows"])
        actual = covered_in_region(region, receipts)
        return {
            "order": order["order"],
            "region": region.document(),
            "outside_plan": outside["remaining"],
            "physical_span_covered": actual["covered"],
            "physical_span_uncovered": actual["remaining"],
        }

    def leg_report(self, request, tracker):
        from ..track_map.contracts import number

        order = tracker.order(request)
        index = number(request, "leg", 0, len(order["status"]) - 1)
        relevant = [item for item in self.footage.list(order["order"]) if item["leg"] == index]
        actual = compare_windows([order["plan"]["windows"][index]], relevant)
        return {
            "order": order["order"],
            "leg": index,
            "state": order["status"][index],
            "pass_ids": [item["pass_id"] for item in relevant],
            "max_peak": max((item["peak"] for item in relevant), default=None),
            **actual,
        }
