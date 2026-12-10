import unittest
from fractions import Fraction
from sonicstrip.echo_stats.service import displacement, moments, summarize
from test_echo_intake import echo

class TestEchoStats(unittest.TestCase):

    def test_gain_normalized(self):
        first = summarize([echo(1, amplitude=12, gain=3)])
        second = summarize([echo(1, amplitude=60, gain=15)])
        self.assertEqual(first, second)
        self.assertEqual(first.points[0].exact, Fraction(4))

    def test_unobserved_has_no_denominator(self):
        result = moments(summarize([]), 10)
        self.assertEqual(result["positions"], 0)
        self.assertIsNone(result["alert_fraction"])
        self.assertIsNone(result["min_level"])

    def test_interval_relocation_preserves_levels(self):
        data = [echo(1), echo(3, amplitude=80)]
        original = summarize(data)
        translated = summarize([{**item, "position": item["position"] + 100} for item in data])
        self.assertEqual(translated, displacement(original, 100))
        self.assertEqual(moments(translated, 20)["alerts"], [103])

    def test_duplicate_identity(self):
        raw = [echo(2, amplitude=21)] * 4
        report = summarize(raw)
        self.assertEqual(report.points[0].count, 1)
        self.assertEqual(report.duplicates, 3)
        self.assertEqual(report.points[0].exact, Fraction(21, 2))

    def test_conflicted_identity(self):
        report = summarize([echo(1), echo(1, amplitude=50), echo(2)])
        self.assertEqual(report.conflicts, ("e-1",))
        self.assertEqual([point.position for point in report.points], [2])

    def test_excluded_signal(self):
        result = summarize([echo(1, useful=False, amplitude=200), echo(1, amplitude=30)])
        self.assertEqual(result.ignored, 1)
        self.assertEqual(result.conflicts, ())
        self.assertEqual(result.points[0].exact, 15)
