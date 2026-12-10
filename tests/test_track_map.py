import tempfile
import unittest
from pathlib import Path
from sonicstrip.track_map.contracts import Track
from sonicstrip.track_map.service import Geometry


def grid(**settings):
    return {"panel": "R", "origin": 0, "cells": ["material"] * 8, "max_cells": 6, "max_entries": 2, **settings}


class TrackCase:
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "plant"
        self.geometry = Geometry(self.path)

class TestTrackMap(TrackCase, unittest.TestCase):

    def test_absolute_ranges(self):
        track = Track.parse(grid(origin=200))
        self.assertEqual(track.stop, 208)
        self.assertEqual(track.region(203, 206), ("material",) * 3)
        with self.assertRaisesRegex(ValueError, "outside registered"):
            track.region(198, 200)

    def test_unknown_state(self):
        with self.assertRaisesRegex(ValueError, "unknown grid"):
            self.geometry.register(grid(cells=["sheet"]))
        self.assertEqual(self.geometry.inventory({})["tracks"], [])

    def test_overwrite_rejected(self):
        self.geometry.register(grid())
        with self.assertRaisesRegex(ValueError, "already has"):
            self.geometry.register(grid(origin=2))
        self.assertEqual(self.geometry.read("R").origin, 0)

    def test_persisted_track(self):
        original = self.geometry.register(grid(origin=300))
        self.assertEqual(Geometry(self.path).read("R").document(), original)

    def test_support_vs_blocked(self):
        self.geometry.register(grid(cells=["material", "support", "blocked"]))
        usable = self.geometry.outline({"panel": "R", "start": 0, "stop": 2})
        blocked = self.geometry.outline({"panel": "R", "start": 1, "stop": 3})
        self.assertTrue(usable["traversable"])
        self.assertFalse(blocked["traversable"])
        self.assertEqual(blocked["states"], {"support": 1, "blocked": 1})

    def test_inventory_units(self):
        self.geometry.register(grid(origin=-10))
        item = self.geometry.inventory({})["tracks"][0]
        self.assertEqual((item["origin"], item["stop"]), (-10, -2))
        self.assertEqual(item["max_entries"], 2)
