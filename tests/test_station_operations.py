import json
import tempfile
import unittest
from pathlib import Path

from sonicstrip.http_api import dispatch
from sonicstrip.scan_station.service import Console


class TestStationOperations(unittest.TestCase):
    def setUp(self):
        store = tempfile.TemporaryDirectory()
        self.addCleanup(store.cleanup)
        self.path = Path(store.name) / "motion.sqlite"
        self.station = Console(self.path)
        fixture_path = Path(__file__).resolve().parents[1] / "fixtures" / "shift.json"
        self.fixture = json.loads(fixture_path.read_text())
        self.panel = {"panel": self.fixture["track"]["panel"]}

    def post(self, route, body, status=200, client=None):
        result_status, result = dispatch(client or self.station, "POST", "/api/" + route, body)
        self.assertEqual(result_status, status, result)
        return result

    def open_track(self, **fields):
        return self.post("register", {**self.fixture["track"], **fields})

    def feed_echoes(self):
        for upload in self.fixture["uploads"]:
            self.post("intake", upload)

    def plan(self, **fields):
        return self.post("plan", {**self.fixture["plan"], **fields})

    def motion(self, order, **fields):
        return self.post("traverse", {**self.fixture["movement"], "order": order["order"], **fields})

    def test_encoder_stencil_order(self):
        self.open_track(cells=["blocked", "support", "material"])
        request = {**self.panel, "positions": [2, 0, 1]}
        cells = self.post("stencil", request)["cells"]
        self.assertEqual([item["position"] for item in cells], [2, 0, 1])
        self.assertEqual([item["requires_echo"] for item in cells], [True, False, False])
        self.assertEqual([item["movement_allowed"] for item in cells], [True, False, True])
        self.assertEqual(self.post("stencil", {**self.panel, "positions": [0, 0]}, 400),
                         {"error": "positions must be unique"})
        out = self.post("stencil", {**self.panel, "positions": [3]}, 400)
        self.assertEqual(out["error"], "position outside supported range")

    def test_capacity_all_blocked_and_split(self):
        self.open_track(cells=["support", "material", "blocked", "material"], max_cells=1)
        actual = self.post("capacity", self.panel)
        expected = {
            **self.panel,
            "required_positions": 2,
            "support_positions": 1,
            "blocked_positions": 1,
            "largest_corridor": 2,
            "largest_single_entry": 1,
            "max_entries": 2,
        }
        self.assertEqual(actual, expected)
        self.open_track(panel="blocked", cells=["blocked"])
        closed = self.post("capacity", {"panel": "blocked"})
        self.assertEqual(closed["largest_corridor"], 0)
        self.assertEqual(closed["largest_single_entry"], 0)
        self.assertEqual(closed["required_positions"], 0)

    def test_intake_quality_observes_mixed_flags(self):
        self.open_track()
        drive = self.fixture["uploads"][0]
        row = drive["rows"][0]
        drive["rows"].extend([
            {**row, "useful": False},
            {**row, "event": "clipped", "position": 2, "useful": False},
        ])
        self.post("intake", drive)
        result = self.post("echo-quality", {**self.panel, "transmission": drive["transmission"]})
        self.assertEqual(result["event_ids"], 4)
        self.assertEqual(result["raw_rows"], 5)
        self.assertEqual(result["usable_positions"], [0, 1, 3])
        self.assertEqual(result["discarded_only"], [2])
        self.assertEqual(result["discarded_rows"], 2)
        error = self.post("echo-quality", {"panel": "other", "transmission": "scan-a"}, 404)
        self.assertEqual(error["error"], "echo drive not found for panel")

    def test_raw_range_is_half_open_and_preserves_duplicates(self):
        self.feed_echoes()
        reading = self.fixture["uploads"][0]["rows"][1]
        self.post("intake", {**self.panel, "transmission": "repeat", "rows": [reading]})
        region = self.post("echo-range", {**self.panel, "start": 1, "stop": 4})
        self.assertEqual((region["start"], region["stop"]), (1, 4))
        self.assertEqual([row["event"] for row in region["raw_rows"]], ["e1", "e1", "e3"])
        self.assertEqual(region["usable_rows"], 3)
        empty = self.post("echo-range", {**self.panel, "start": 2, "stop": 3})
        self.assertEqual(empty["raw_rows"], [])
        self.assertEqual(empty["usable_rows"], 0)

    def test_limits_share_one_reduced_source(self):
        self.open_track()
        self.feed_echoes()
        outcome = self.post("thresholds", {**self.panel, "limits": [20, 12, 16]})
        self.assertEqual(outcome["retained_positions"], 6)
        low, medium, high = outcome["reports"]
        self.assertEqual([row["limit"] for row in outcome["reports"]], [12, 16, 20])
        self.assertEqual((low["alerts"], medium["alerts"], high["alerts"]), ([1, 6], [6], []))
        self.assertEqual([row["alert_fraction"] for row in outcome["reports"]], ["1/3", "1/6", "0"])
        self.assertEqual(low["max_level"], high["max_level"])
        error = self.post("thresholds", {**self.panel, "limits": [12, 12]}, 400)
        self.assertIn("unique", error["error"])

    def test_reading_distinguishes_supported_boundary(self):
        self.open_track(origin=10**8, cells=["material", "support", "material"])
        start = 10**8 + 2
        entry = {"event": "at-upper-edge", "position": start, "amplitude": 21, "gain": 3, "useful": True}
        self.post("intake", {**self.panel, "transmission": "shift", "rows": [entry]})
        reading = self.post("reading", {**self.panel, "position": start})
        self.assertTrue(reading["observed"])
        self.assertEqual(reading["level"], "7")
        self.assertEqual(reading["events"], ["at-upper-edge"])
        no_echo = self.post("reading", {**self.panel, "position": start - 1})
        self.assertIsNone(no_echo["level"])
        self.assertEqual(no_echo["encoder_state"], "support")
        window = self.post("preview", {**self.panel, "windows": [{"start": start, "stop": start + 1}]})
        self.assertEqual(window["material_cells"], 1)

    def test_route_inputs_charge_cells_and_entries(self):
        self.open_track()
        draft = {"name": "split", "windows": [{"start": 5, "stop": 7}, {"start": 1, "stop": 3}]}
        single = {"name": "single", "windows": [{"start": 1, "stop": 7}]}
        rows = self.post("compare-routes", {**self.panel, "routes": [draft, single]})["routes"]
        self.assertEqual([row["name"] for row in rows], ["split", "single"])
        self.assertEqual([row["spare_entries"] for row in rows], [0, 1])
        self.assertEqual([row["spare_moves"] for row in rows], [2, 0])
        self.assertEqual([row["windows"][0]["start"] for row in rows], [1, 1])
        error = self.post("compare-routes", {**self.panel, "routes": [draft, draft]}, 400)
        self.assertIn("unique", error["error"])
        self.assertEqual(self.post("orders", self.panel)["total"], 0)

    def test_machine_lineup_observes_active_work(self):
        self.open_track()
        early = self.plan(shift="early")
        late = self.plan(shift="late")
        outsourced = self.plan(shift="early", machine="gantry-B")
        overview = self.post("machine-lineup", {**self.panel, "machine": "gantry-A"})
        self.assertEqual([row["order"] for row in overview["orders"]], [early["order"], late["order"]])
        self.assertEqual(overview["ready_legs"], 2)
        self.motion(early)
        updated = self.post("machine-lineup", {**self.panel, "machine": "gantry-A"}, client=Console(self.path))
        self.assertEqual(updated["total"], 1)
        self.assertEqual(updated["orders"][0]["order"], late["order"])
        other = self.post("machine-lineup", {**self.panel, "machine": "gantry-B"})
        self.assertEqual(other["total"], 1)
        self.assertEqual(other["orders"][0]["order"], outsourced["order"])

    def test_plan_lengths_survive_movement(self):
        self.open_track()
        order = self.plan(windows=[{"start": 5, "stop": 7}, {"start": 1, "stop": 4}])
        request = {"order": order["order"]}
        before = self.post("plan-lengths", request)
        self.assertEqual(before["planned_cells"], 5)
        self.motion(order, stop=2)
        after = self.post("plan-lengths", request, client=Console(self.path))
        self.assertEqual(after["planned_cells"], 5)
        self.assertEqual([(row["start"], row["stop"], row["planned_cells"]) for row in after["legs"]],
                         [(1, 4, 3), (5, 7, 2)])
        self.assertEqual(after["legs"][1]["state"], "ready")
        self.assertEqual(self.post("passes", request)["motion_cells_in_receipts"], 1)

    def test_receipt_book_filters_machine_and_keeps_original(self):
        self.open_track()
        order = self.plan()
        movement = self.motion(order, start=2, stop=4)
        self.assertEqual(self.motion(order, start=2, stop=4), movement)
        request = {"order": order["order"]}
        visible = self.post("passes", {**request, "machine": "gantry-A"})
        hidden = self.post("passes", {**request, "machine": "gantry-B"})
        self.assertEqual(visible["passes"], 1)
        self.assertEqual(visible["receipts"], [movement])
        self.assertEqual(visible["motion_cells_in_receipts"], 2)
        self.assertEqual(hidden["passes"], 0)
        self.assertEqual(hidden["receipts"], [])

    def test_region_reports_plan_and_physical_evidence(self):
        self.open_track()
        order = self.plan()
        self.motion(order, start=2, stop=5)
        result = self.post("region-passes", {"order": order["order"], "start": 0, "stop": 3})
        self.assertEqual(result["outside_plan"], [{"start": 0, "stop": 1}])
        self.assertEqual(result["physical_span_uncovered"], [{"start": 0, "stop": 2}])
        self.assertEqual(result["physical_span_covered"], 1)
        result = self.post("region-passes", {"order": order["order"], "start": 5, "stop": 8})
        self.assertEqual(result["outside_plan"], [{"start": 7, "stop": 8}])
        self.assertEqual(result["physical_span_covered"], 0)
        self.assertEqual(result["physical_span_uncovered"], [{"start": 5, "stop": 8}])

    def test_leg_max_peak_limited_to_relevant_passes(self):
        self.open_track()
        order = self.plan(windows=[{"start": 1, "stop": 3}, {"start": 5, "stop": 7}])
        self.motion(order, start=1, stop=2, peak=18)
        request = {"order": order["order"]}
        first = self.post("leg-report", {**request, "leg": 0})
        second = self.post("leg-report", {**request, "leg": 1})
        self.assertEqual(first["max_peak"], 18)
        self.assertEqual(first["remaining"], [{"start": 2, "stop": 3}])
        self.assertEqual(first["pass_ids"], ["full-pass"])
        self.assertIsNone(second["max_peak"])
        self.assertEqual(second["remaining_cells"], 2)
        self.assertEqual(second["state"], "ready")
        error = self.post("leg-report", {**request, "leg": 2}, 400)
        self.assertEqual(error["error"], "leg outside supported range")

    def test_shift_recap_keeps_independent_orders(self):
        self.open_track()
        first = self.plan()
        second = self.plan(machine="gantry-B")
        other = self.plan(shift="night")
        self.motion(first, stop=4)
        items = self.post("shift-recap", {**self.panel, "shift": "day"})["order_totals"]
        self.assertEqual([item["order"] for item in items], [first["order"], second["order"]])
        self.assertEqual([(item["covered_cells"], item["remaining_cells"]) for item in items], [(3, 3), (0, 6)])
        empty = self.post("shift-recap", {**self.panel, "shift": "missing"})["order_totals"]
        self.assertEqual(empty, [])
        self.assertEqual(self.post("shift-recap", {**self.panel, "shift": "night"})["order_totals"][0]["order"], other["order"])

    def test_station_aggregate_is_scoped_to_panel(self):
        self.open_track()
        self.feed_echoes()
        job = self.plan()
        other = self.open_track(panel="digital-twin", cells=["material", "support", "blocked"])
        self.post("intake", {**self.fixture["uploads"][0], "panel": other["panel"]})
        self.motion(job)
        totals = self.post("station-totals", self.panel, client=Console(self.path))
        self.assertEqual(totals["echo_uploads"], 2)
        self.assertEqual(totals["echo_rows"], 6)
        self.assertEqual((totals["orders"], totals["pending_legs"]), (1, 0))
        comparison = self.post("station-totals", {"panel": other["panel"]})
        self.assertEqual(comparison["echo_rows"], 3)
        self.assertEqual(comparison["orders"], 0)
        self.assertEqual(comparison["physical_capacity"]["blocked_positions"], 1)

    def test_missing_and_support_can_share_marginal_ratio(self):
        self.open_track()
        self.feed_echoes()
        retained = self.fixture["track"]["cells"][:]
        retained[2] = retained[5] = "support"
        self.open_track(panel="insert", cells=retained)
        for original in self.fixture["uploads"]:
            self.post("intake", {**original, "panel": "insert"})
        contrast = self.post("contrast", {"first": self.panel["panel"], "second": "insert", "limit": 12})
        self.assertTrue(contrast["equal_fraction"])
        self.assertEqual((contrast["first_ratio"], contrast["second_ratio"]), ("1/3", "1/3"))
        locations = {"positions": [2, 5]}
        source = self.post("stencil", {**locations, **self.panel})["cells"]
        peer = self.post("stencil", {**locations, "panel": "insert"})["cells"]
        self.assertTrue(all(cell["requires_echo"] for cell in source))
        self.assertFalse(any(cell["requires_echo"] for cell in peer))

    def test_probe_retransmissions_across_drives_are_order_independent(self):
        self.open_track()
        first = self.fixture["uploads"][0]
        replay = {**first, "transmission": "early-copy", "rows": first["rows"][::-1]}
        self.post("intake", replay)
        self.feed_echoes()
        reading = self.post("reading", {**self.panel, "position": 1})
        self.assertEqual(reading["count"], 1)
        self.assertEqual(reading["level"], "16")
        self.assertEqual(reading["events"], ["e1"])
        result = self.post("screen", {**self.panel, "limit": 12})
        self.assertEqual(result["positions"], 6)
        self.assertEqual(result["alerts"], [1, 6])
        self.assertEqual(result["evidence"]["duplicates"], 3)

    def test_failed_traverse_does_not_consume_work(self):
        self.open_track()
        task = self.plan()
        move = {**self.fixture["movement"], "order": task["order"]}
        outside = self.post("traverse", {**move, "stop": 8}, status=400)
        self.assertEqual(outside["error"], "actual movement outside leg")
        foreign = self.post("traverse", {**move, "machine": "gantry-B"}, status=400)
        self.assertEqual(foreign["error"], "machine does not hold this rescan order")
        before = self.post("passes", task, client=Console(self.path))
        self.assertEqual(before["passes"], 0)
        self.assertEqual(self.post("outstanding", task)["ready"], 1)
        actual = self.post("traverse", move)
        self.assertEqual(actual["actual_cells"], 6)
        self.assertEqual(self.post("passes", task)["passes"], 1)

    def test_empty_screen_remains_empty_beside_normal_threshold(self):
        self.open_track()
        initial = self.post("thresholds", {**self.panel, "limits": [12, 0]})
        self.assertEqual(initial["retained_positions"], 0)
        self.assertEqual([item["positions"] for item in initial["reports"]], [0, 0])
        self.assertEqual([item["alert_fraction"] for item in initial["reports"]], [None, None])
        row = {"event": "clipped", "position": 2, "amplitude": 800, "gain": 2, "useful": False}
        self.post("intake", {**self.panel, "transmission": "no-good", "rows": [row]})
        revised = self.post("thresholds", {**self.panel, "limits": [0, 12]})
        self.assertEqual(revised["reports"], initial["reports"])
        self.assertEqual(revised["excluded_events"], 1)
        position = self.post("reading", {**self.panel, "position": 2})
        self.assertEqual(position["encoder_state"], "material")
        self.assertFalse(position["observed"])

    def test_blocked_crossing_rejected_without_creating_an_order(self):
        cells = self.fixture["track"]["cells"][:]
        cells[3] = "blocked"
        self.open_track(cells=cells)
        self.feed_echoes()
        refused = self.post("plan", self.fixture["plan"], status=400)
        self.assertIn("blocked", refused["error"])
        self.assertEqual(self.post("orders", self.panel)["total"], 0)
        self.assertEqual(self.post("machine-lineup", {**self.panel, "machine": "gantry-A"})["ready_legs"], 0)
        permitted = self.plan(windows=[{"start": 1, "stop": 3}, {"start": 5, "stop": 7}])
        self.assertEqual(permitted["plan"]["total_cells"], 4)
        preview = self.post("plan-lengths", permitted)
        self.assertEqual([item["state"] for item in preview["legs"]], ["ready", "ready"])

    def test_clock_stop_keeps_original_motion_receipt_addressable(self):
        self.open_track()
        self.feed_echoes()
        order = self.plan()
        movement = self.motion(order, stop=2)
        reopened = Console(self.path)
        query = {"order": order["order"], "pass_id": movement["pass_id"]}
        self.assertEqual(self.post("receipt", query, client=reopened), movement)
        reconciliation = self.post("integrity", query, client=reopened)
        self.assertEqual(reconciliation["actual"]["remaining_cells"], 5)
        self.assertEqual(reconciliation["actual"]["remaining"], [{"start": 2, "stop": 7}])
        self.assertEqual(reconciliation["actual"]["covered"], 1)
        self.assertEqual(self.post("closeout", {**query, **self.panel}, client=reopened)["covered_cells"], 1)
