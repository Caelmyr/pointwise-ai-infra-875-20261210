import unittest
from sonicstrip.coverage_windows.contracts import Window
from sonicstrip.coverage_windows.service import compare_windows, paths_for_states, validate
from sonicstrip.track_map.contracts import Track
from test_track_map import grid

class TestCoverageWindows(unittest.TestCase):

    def test_canonical_order_and_gap(self):
        track = Track.parse(grid())
        result = validate(track, [Window(5, 7), Window(1, 3)])
        self.assertEqual(result.windows, (Window(1, 3), Window(5, 7)))
        self.assertEqual(result.document()["material_cells"], 4)

    def test_touching_legal_overlap_rejected(self):
        track = Track.parse(grid())
        self.assertEqual(validate(track, [Window(1, 3), Window(3, 5)]).material, 4)
        with self.assertRaisesRegex(ValueError, "overlapping"):
            validate(track, [Window(1, 4), Window(3, 5)])

    def test_blocked_bridge_never_allowed(self):
        track = Track.parse(grid(cells=["material", "blocked", "material"]))
        with self.assertRaisesRegex(ValueError, "blocked"):
            validate(track, [Window(0, 3)])
        self.assertEqual(paths_for_states(track, {"material"}), [Window(0, 1), Window(2, 3)])

    def test_route_budget(self):
        track = Track.parse(grid(max_entries=1, max_cells=3))
        with self.assertRaisesRegex(ValueError, "entry count"):
            validate(track, [Window(1, 2), Window(5, 6)])
        with self.assertRaisesRegex(ValueError, "travel exceeds"):
            validate(track, [Window(1, 5)])

    def test_subtract_middle(self):
        result = compare_windows([{"start": 1, "stop": 6}], [{"start": 3, "stop": 4}])
        self.assertEqual(result["remaining"], [{"start": 1, "stop": 3}, {"start": 4, "stop": 6}])
        self.assertEqual(result["covered"], 1)
        self.assertEqual(result["planned_cells"], 5)

    def test_subtract_duplicate(self):
        window = {"start": 1, "stop": 5}
        step = {"start": 1, "stop": 2}
        result = compare_windows([window], [step, step])
        self.assertEqual(result["remaining_cells"], 3)
        self.assertEqual(result["covered"], 1)
