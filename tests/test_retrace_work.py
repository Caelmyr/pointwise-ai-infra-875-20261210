import tempfile
import unittest
from pathlib import Path
from sonicstrip.coverage_windows.contracts import ValidatedPlan, Window
from sonicstrip.retrace_work.service import WorkOrders
from sonicstrip.storage import transaction


PLAN = ValidatedPlan("R", (Window(1, 3), Window(5, 7)), 4, 0)
BODY = {"shift": "day", "machine": "scanner"}
REPORT = {"alerts": [1, 6], "limit": 12}


class WorkCase:
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "db"
        self.queue = WorkOrders(self.path)

class TestRetraceWork(WorkCase, unittest.TestCase):

    def test_queue_contains_plan(self):
        order = self.queue.submit(BODY, PLAN, REPORT)
        self.assertEqual(order["plan"]["windows"], [{"start": 1, "stop": 3}, {"start": 5, "stop": 7}])
        self.assertEqual(order["alert_summary"], REPORT)
        self.assertEqual(order["status"], ["ready", "ready"])

    def test_idempotent_submission(self):
        original = self.queue.submit(BODY, PLAN, REPORT)
        self.assertEqual(self.queue.submit(BODY, PLAN, REPORT), original)
        self.assertEqual(self.queue.history({"panel": "R"})["total"], 1)

    def test_complete_one_leg(self):
        original = self.queue.submit(BODY, PLAN, REPORT)
        with transaction(self.path, writing=True) as db:
            updated = self.queue.at_complete(db, original["order"], 0)
        self.assertEqual(updated["status"], ["complete", "ready"])
        self.assertEqual(self.queue.outstanding(original)["pending"], [{"leg": 1, "start": 5, "stop": 7}])

    def test_invalid_transition(self):
        original = self.queue.submit(BODY, PLAN, REPORT)
        with transaction(self.path, writing=True) as db, self.assertRaisesRegex(ValueError, "leg is not pending"):
            self.queue.at_complete(db, original["order"], 9)
        self.assertEqual(self.queue.order(original)["status"], ["ready", "ready"])

    def test_shift_filter(self):
        first = self.queue.submit(BODY, PLAN, REPORT)
        self.queue.submit({**BODY, "shift": "late"}, PLAN, REPORT)
        report = self.queue.history({"panel": "R", "shift": "day"})
        self.assertEqual(report["total"], 1)
        self.assertEqual(report["orders"][0]["order"], first["order"])

    def test_reopen(self):
        original = self.queue.submit(BODY, PLAN, REPORT)
        self.assertEqual(WorkOrders(self.path).order(original), original)
