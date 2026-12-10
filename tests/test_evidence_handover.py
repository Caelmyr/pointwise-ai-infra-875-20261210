import json
import tempfile
import unittest
from pathlib import Path

from sonicstrip.handover import (
    CONTINUE_PASS,
    FIRST_PASS,
    LEG1_PASS,
    pause_resume,
    pause_start,
    run_main_ledger,
)
from sonicstrip.http_api import dispatch
from sonicstrip.scan_station.service import Console

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"


class HandoverCase(unittest.TestCase):
    def setUp(self):
        store = tempfile.TemporaryDirectory()
        self.addCleanup(store.cleanup)
        self.path = Path(store.name) / "ledger.sqlite3"
        self.app = Console(self.path)
        self.shift = json.loads((FIXTURES / "shift.json").read_text(encoding="utf-8"))
        self.support = json.loads((FIXTURES / "support-panel.json").read_text(encoding="utf-8"))
        self.guard = json.loads((FIXTURES / "guard-panel.json").read_text(encoding="utf-8"))
        self.app.call("register", self.shift["track"])
        self.app.call("register", self.support)
        self.app.call("register", self.guard)
        for batch in self.shift["uploads"]:
            self.app.call("intake", batch)
            self.app.call("intake", {**batch, "panel": "support-8"})

    def call_http(self, route, body, client=None, status=200):
        code, result = dispatch(client or self.app, "POST", "/api/" + route, body)
        self.assertEqual(code, status, result)
        return result

    def test_evidence_distinguishes_alerts_gaps_exempt_and_blocked(self):
        cast = self.app.call("evidence", {"panel": "cast-8", "limit": 12})
        self.assertEqual(cast["denominators"], {
            "registered_cells": 8, "required_material": 8, "exempt_support": 0,
            "blocked": 0, "observed_positions": 6, "observed_required_material": 6,
            "alert_positions": [1, 6],
        })
        self.assertEqual(cast["ratios"]["alerts_over_observed"], "1/3")
        self.assertEqual(cast["ratios"]["observed_over_required"], "3/4")
        self.assertEqual(cast["ratios"]["alerts_over_required"], "1/4")
        self.assertEqual(cast["ranges"]["missing_required"],
                         [{"start": 2, "stop": 3}, {"start": 5, "stop": 6}])
        by_position = {cell["position"]: cell for cell in cast["cells"]}
        self.assertEqual(by_position[1]["classification"], "over-limit")
        self.assertEqual(by_position[1]["level"], "16")
        self.assertEqual(by_position[6]["classification"], "over-limit")
        self.assertEqual(by_position[6]["level"], "20")
        self.assertEqual(by_position[2]["classification"], "missed")
        self.assertEqual(by_position[2]["gap_reason"], "no-probe-record")
        self.assertEqual(by_position[5]["classification"], "missed")
        self.assertFalse(by_position[2]["observed"])

        support = self.app.call("evidence", {"panel": "support-8", "limit": 12})
        self.assertEqual(support["denominators"]["required_material"], 6)
        self.assertEqual(support["denominators"]["exempt_support"], 2)
        self.assertEqual(support["ratios"]["observed_over_required"], "1")
        self.assertEqual(support["ratios"]["alerts_over_observed"], "1/3")
        self.assertEqual(support["ranges"]["exempt_support"],
                         [{"start": 2, "stop": 3}, {"start": 5, "stop": 6}])
        support_cells = {cell["position"]: cell for cell in support["cells"]}
        self.assertEqual(support_cells[2]["classification"], "exempt-support")
        self.assertFalse(support_cells[2]["requires_echo"])
        self.assertTrue(support_cells[2]["movement_allowed"])
        self.assertEqual(support_cells[5]["classification"], "exempt-support")

        guard = self.app.call("evidence", {"panel": "guard-8", "limit": 12})
        self.assertEqual(guard["ranges"]["blocked"], [{"start": 3, "stop": 4}])
        blocked = {cell["position"]: cell for cell in guard["cells"]}[3]
        self.assertEqual(blocked["classification"], "blocked")
        self.assertFalse(blocked["movement_allowed"])

    def test_evidence_is_stable_under_rebatch_reorder_and_quality_flags(self):
        before = self.app.call("evidence", {"panel": "cast-8", "limit": 12})
        # Same transmissions re-delivered: archive keeps one copy.
        for batch in self.shift["uploads"]:
            self.assertFalse(self.app.call("intake", batch)["retained"])
        # Same event identities, shuffled rows under a new transmission.
        first = self.shift["uploads"][0]
        self.app.call("intake", {
            **first, "transmission": "scan-a-shuffled",
            "rows": list(reversed(first["rows"])),
        })
        # Quality-flagged echoes at the two gap cells must not cover them.
        self.app.call("intake", {
            "panel": "cast-8", "transmission": "quality-trap",
            "rows": [
                {"event": "q2", "position": 2, "amplitude": 900, "gain": 2, "useful": False},
                {"event": "q5", "position": 5, "amplitude": 900, "gain": 2, "useful": False},
            ],
        })
        after = self.app.call("evidence", {"panel": "cast-8", "limit": 12})
        core_before = {c["position"]: (c["classification"], c["level"], tuple(c["events"]))
                       for c in before["cells"]}
        core_after = {c["position"]: (c["classification"], c["level"], tuple(c["events"]))
                      for c in after["cells"]}
        for position, expected in core_before.items():
            self.assertEqual(core_after[position][0], expected[0])
            self.assertEqual(core_after[position][1], expected[1])
            self.assertEqual(core_after[position][2], expected[2])
        self.assertEqual(after["screen"]["positions"], 6)
        self.assertEqual(after["screen"]["alerts"], [1, 6])
        self.assertEqual(after["ranges"]["missing_required"],
                         [{"start": 2, "stop": 3}, {"start": 5, "stop": 6}])
        self.assertEqual(after["uncertainty"]["excluded_useful_false_rows"], 2)
        self.assertEqual(after["uncertainty"]["missing_quality_rejected"], 2)
        self.assertEqual(after["uncertainty"]["definite_missing_no_record"], 0)

    def test_retrace_plan_persists_chosen_strategy_with_cost(self):
        result = self.app.call("retrace-plan", {
            "panel": "cast-8", "limit": 12, "shift": "day",
            "machine": "gantry-A", "strategy": "precise-split",
        })
        strategy = result["strategy"]
        self.assertEqual(strategy["id"], "precise-split")
        self.assertEqual(strategy["windows"], [{"start": 1, "stop": 3}, {"start": 5, "stop": 7}])
        self.assertEqual(strategy["target_positions"], [1, 2, 5, 6])
        self.assertEqual(strategy["cost"], {
            "entries": 2, "cells": 4, "material_cells": 4, "support_cells": 0,
            "max_cells": 6, "max_entries": 2, "spare_cells": 2, "spare_entries": 0,
        })
        self.assertEqual(strategy["untouched_normal_neighbors"], [3, 4])
        self.assertEqual(strategy["alternative"]["id"], "single-span")
        self.assertEqual(strategy["alternative"]["windows"], [{"start": 1, "stop": 7}])
        order_id = result["order"]["order"]
        # Persistent identity query returns the annotated plan.
        stored = self.app.call("order", {"order": order_id})
        self.assertEqual(stored["plan"]["windows"],
                         [{"start": 1, "stop": 3}, {"start": 5, "stop": 7}])
        self.assertEqual(stored["plan"]["strategy"]["id"], "precise-split")
        # Identical request is idempotent and yields the same persistent id.
        again = self.app.call("retrace-plan", {
            "panel": "cast-8", "limit": 12, "shift": "day",
            "machine": "gantry-A", "strategy": "precise-split",
        })
        self.assertEqual(again["order"]["order"], order_id)
        self.assertEqual(self.app.call("orders", {"panel": "cast-8"})["total"], 1)

    def test_single_span_strategy_is_valid_but_costs_six_cells(self):
        result = self.app.call("retrace-plan", {
            "panel": "cast-8", "limit": 12, "shift": "day",
            "machine": "gantry-A", "strategy": "single-span",
        })
        self.assertEqual(result["strategy"]["windows"], [{"start": 1, "stop": 7}])
        self.assertEqual(result["strategy"]["cost"]["cells"], 6)
        self.assertEqual(result["strategy"]["cost"]["entries"], 1)
        self.assertEqual(result["strategy"]["untouched_normal_neighbors"], [])

    def test_blocked_cell_cannot_be_bridged_by_any_strategy(self):
        with self.assertRaisesRegex(ValueError, "blocked"):
            self.app.call("retrace-plan", {
                "panel": "guard-8", "limit": 12, "shift": "day",
                "machine": "gantry-A", "strategy": "single-span",
            })
        self.assertEqual(self.app.call("orders", {"panel": "guard-8"})["total"], 0)
        # Precise runs split around the blocked cell but exceed the 6-cell budget
        # on the un-probed guard map; either way no order may cross blockage.
        with self.assertRaises(ValueError):
            self.app.call("retrace-plan", {
                "panel": "guard-8", "limit": 12, "shift": "day",
                "machine": "gantry-A", "strategy": "precise-split",
            })
        self.assertEqual(self.app.call("orders", {"panel": "guard-8"})["total"], 0)

    def test_new_operations_are_exposed_over_http_dispatch(self):
        listing = dispatch(self.app, "GET", "/routes")[1]["operations"]
        for operation in ("POST /api/evidence", "POST /api/retrace-plan", "POST /api/remainder"):
            self.assertIn(operation, listing)
        via_http = self.call_http("evidence", {"panel": "support-8", "limit": 12},
                                  client=Console(self.path))
        self.assertEqual(via_http["ratios"]["observed_over_required"], "1")


class PauseResumeCase(unittest.TestCase):
    def setUp(self):
        store = tempfile.TemporaryDirectory()
        self.addCleanup(store.cleanup)
        self.path = Path(store.name) / "pause.sqlite3"

    def test_pause_restart_resume_same_order_with_immutable_old_receipt(self):
        state = pause_start(self.path)
        order_id = state["order"]
        self.assertEqual(state["first_receipt"]["actual_cells"], 1)
        self.assertEqual(state["closeout_after_first"]["movement_verified"], False)
        self.assertEqual(
            [(s["leg"], s["start"], s["stop"]) for s in state["remainder_after_first"]["remaining"]],
            [(0, 2, 3), (1, 5, 7)],
        )

        # A brand-new Console on the same file is the restarted workstation.
        report = pause_resume(self.path, order_id)
        self.assertTrue(report["all_ok"])
        self.assertEqual(report["before_resume"]["covered_cells"], 1)
        self.assertEqual(report["final_closeout"]["movement_verified"], True)
        self.assertEqual(report["final_closeout"]["covered_cells"], 4)
        self.assertEqual(
            [(item["pass_id"], item["actual_cells"]) for item in report["pass_book"]["receipts"]],
            [(FIRST_PASS, 1), (CONTINUE_PASS, 1), (LEG1_PASS, 2)],
        )
        self.assertEqual(report["old_receipt_after"]["start"], 1)
        self.assertEqual(report["old_receipt_after"]["stop"], 2)
        self.assertEqual(report["old_receipt_after"]["actual_cells"], 1)
        self.assertTrue(report["replay_identical"])

        # HTTP dispatch through another Console instance sees the same ledger.
        http_app = Console(self.path)
        remainder = dispatch(http_app, "POST", "/api/remainder", {"order": order_id})[1]
        self.assertEqual(remainder["remaining_cells"], 0)
        receipt = dispatch(http_app, "POST", "/api/receipt",
                           {"order": order_id, "pass_id": FIRST_PASS})[1]
        self.assertEqual(receipt["actual_cells"], 1)

    def test_identical_receipt_resend_keeps_remainder(self):
        state = pause_start(self.path)
        app = Console(self.path)
        before = app.call("remainder", {"order": state["order"]})
        replay = app.call("traverse", {
            "order": state["order"], "leg": 0, "machine": "gantry-A",
            "pass_id": FIRST_PASS, "start": 1, "stop": 2, "peak": 18,
        })
        self.assertEqual(replay, state["first_receipt"])
        after = app.call("remainder", {"order": state["order"]})
        self.assertEqual(after["remaining"], before["remaining"])
        with self.assertRaisesRegex(ValueError, "different motion"):
            app.call("traverse", {
                "order": state["order"], "leg": 0, "machine": "gantry-A",
                "pass_id": FIRST_PASS, "start": 1, "stop": 2, "peak": 19,
            })


class FullScenarioCase(unittest.TestCase):
    def test_run_main_ledger_acceptance_narrative(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "main.sqlite3"
            report = run_main_ledger(db)
            self.assertTrue(report["all_ok"], [c for c in report["checks"] if not c["ok"]])
            self.assertEqual(report["original_manual_round"]["receipt"]["actual_cells"], 6)
            self.assertEqual(
                report["chosen_strategy"]["strategy"]["windows"],
                [{"start": 1, "stop": 3}, {"start": 5, "stop": 7}],
            )
            self.assertTrue(report["complete_round"]["closeout"]["movement_verified"])
            self.assertEqual(
                report["post_retrace"]["evidence"]["denominators"]["observed_required_material"], 8,
            )


if __name__ == "__main__":
    unittest.main()
