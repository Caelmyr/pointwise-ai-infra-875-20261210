import json
import tempfile
import unittest
from pathlib import Path
from sonicstrip.diagnostics import demo
from sonicstrip.http_api import dispatch
from sonicstrip.scan_station.service import Console


class StationCase:
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "scan.db"
        self.app = Console(self.path)
        source = Path(__file__).resolve().parents[1] / "fixtures/shift.json"
        self.fixture = json.loads(source.read_text())

class TestScanStation(StationCase, unittest.TestCase):

    def test_demo(self):
        result = demo(self.app, self.fixture)
        self.assertEqual(result["screen"]["alerts"], [1, 6])
        self.assertEqual(result["receipt"]["actual_cells"], 6)
        self.assertTrue(result["closeout"]["movement_verified"])

    def test_persisted_closeout(self):
        first = demo(self.app, self.fixture)
        peer = Console(self.path)
        receipt = peer.call("receipt", first["receipt"])
        self.assertEqual(receipt, first["receipt"])
        self.assertEqual(peer.call("closeout", first["plan"]), first["closeout"])

    def test_foreign_panel(self):
        first = demo(self.app, self.fixture)
        status, output = dispatch(self.app, "POST", "/api/closeout", {**first["plan"], "panel": "foreign"})
        self.assertEqual(status, 400)
        self.assertEqual(output["error"], "order belongs to a different panel")

    def test_before_movement(self):
        self.app.call("register", self.fixture["track"])
        job = self.app.call("plan", self.fixture["plan"])
        view = self.app.call("closeout", job)
        self.assertFalse(view["movement_verified"])
        self.assertEqual(view["remaining_cells"], 6)

    def test_unknown_op(self):
        self.assertEqual(dispatch(self.app, "POST", "/api/other", {})[0], 404)
        status, listing = dispatch(self.app, "GET", "/routes")
        self.assertEqual(status, 200)
        self.assertIn("POST /api/traverse", listing["operations"])

    def test_preview_does_not_write(self):
        self.app.call("register", self.fixture["track"])
        plan = self.app.call("preview", self.fixture["plan"])
        self.assertEqual(plan["material_cells"], 6)
        self.assertEqual(self.app.call("orders", plan)["total"], 0)
