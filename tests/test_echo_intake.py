import tempfile
import unittest
from pathlib import Path
from sonicstrip.echo_intake.service import Signals


def echo(position=0, **changes):
    return {"event": f"e-{position}", "position": position, "amplitude": 20, "gain": 2, "useful": True, **changes}


def upload(*rows, name="drive"):
    return {"panel": "R", "transmission": name, "rows": list(rows)}


class SignalCase:
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "plant"
        self.bank = Signals(self.path)

class TestEchoIntake(SignalCase, unittest.TestCase):

    def test_gain_must_be_positive(self):
        with self.assertRaisesRegex(ValueError, "gain outside"):
            self.bank.ingest(upload(echo(gain=0)))
        self.assertEqual(list(self.bank.rows("R")), [])

    def test_invalid_amplitude_is_typed(self):
        with self.assertRaisesRegex(ValueError, "invalid amplitude"):
            self.bank.ingest(upload(echo(amplitude=True)))

    def test_replay(self):
        sample = upload(echo(1), echo(2))
        self.assertTrue(self.bank.ingest(sample)["retained"])
        self.assertFalse(Signals(self.path).ingest(sample)["retained"])
        self.assertEqual(list(self.bank.rows("R")), sample["rows"])

    def test_conflict(self):
        self.bank.ingest(upload(echo(1)))
        with self.assertRaisesRegex(ValueError, "different payload"):
            self.bank.ingest(upload(echo(2)))
        self.assertEqual(list(self.bank.rows("R"))[0]["position"], 1)

    def test_gain_inventory(self):
        self.bank.ingest(upload(echo(1), echo(1, gain=3), echo(2)))
        result = self.bank.inventory({"panel": "R"})
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["by_gain"], [{"gain": 2, "rows": 2}, {"gain": 3, "rows": 1}])
        self.assertEqual(result["by_position"][0], {"position": 1, "rows": 2})

    def test_quality_observed(self):
        summary = self.bank.ingest(upload(echo(1), echo(2, useful=False)))
        self.assertEqual(summary["received"], 2)
        self.assertEqual(summary["useful"], 1)
        result = self.bank.positions({"panel": "R", "event": "e-2"})
        self.assertFalse(result["observations"][0]["useful"])
