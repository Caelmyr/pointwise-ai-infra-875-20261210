import unittest
from sonicstrip.travel_receipt.service import Motion
from test_retrace_work import WorkCase, BODY, PLAN, REPORT


class MovementCase(WorkCase):
    def setUp(self):
        super().setUp()
        self.order = self.queue.submit(BODY, PLAN, REPORT)
        self.motion = Motion(self.path)
        self.move = {"order": self.order["order"], "leg": 0, "machine": "scanner", "pass_id": "pass-1", "start": 1, "stop": 3, "peak": 19}

class TestTravelReceipt(MovementCase, unittest.TestCase):

    def test_move(self):
        receipt = self.motion.traverse(self.move)
        self.assertEqual(receipt["actual_cells"], 2)
        self.assertEqual(self.motion.receipt(self.move), receipt)
        self.assertEqual(self.queue.outstanding(self.order)["ready"], 1)

    def test_replay_after_restart(self):
        receipt = self.motion.traverse(self.move)
        self.assertEqual(Motion(self.path).traverse(self.move), receipt)
        self.assertEqual(self.motion.integrity(self.order, self.queue)["passes"], [receipt])

    def test_conflicting_motion(self):
        self.motion.traverse(self.move)
        with self.assertRaisesRegex(ValueError, "different motion"):
            self.motion.traverse({**self.move, "peak": 20})
        self.assertEqual(self.motion.receipt(self.move)["peak"], 19)

    def test_wrong_machine(self):
        with self.assertRaisesRegex(ValueError, "does not hold"):
            self.motion.traverse({**self.move, "machine": "other"})
        self.assertEqual(self.queue.outstanding(self.order)["ready"], 2)

    def test_outside(self):
        with self.assertRaisesRegex(ValueError, "outside leg"):
            self.motion.traverse({**self.move, "stop": 4})
        self.assertEqual(self.motion.integrity(self.order, self.queue)["passes"], [])

    def test_difference_keeps_actual_counts(self):
        result = self.motion.traverse({**self.move, "stop": 2})
        self.assertEqual(result["actual_cells"], 1)
        check = self.motion.integrity(self.order, self.queue)
        self.assertEqual(check["actual"]["remaining"], [{"start": 2, "stop": 3}, {"start": 5, "stop": 7}])
        self.assertEqual(check["reported_pending"], [{"leg": 1, "start": 5, "stop": 7}])
