import json

from ..coverage_windows.contracts import Window
from ..retrace_work.service import WorkOrders
from ..storage import canonical, transaction


class Footage:
    def __init__(self, database):
        self.database = database
        with transaction(database, writing=True) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS actual_passes(
                    work_order TEXT NOT NULL, pass_id TEXT NOT NULL,
                    checksum TEXT NOT NULL, result TEXT NOT NULL,
                    PRIMARY KEY(work_order, pass_id)
                )
            """)

    def commit(self, traversal):
        document = traversal.document()
        with transaction(self.database, writing=True) as db:
            prior = db.execute("SELECT * FROM actual_passes WHERE work_order=? AND pass_id=?",
                               (traversal.order, traversal.pass_id)).fetchone()
            if prior:
                if prior["checksum"] != traversal.checksum:
                    raise ValueError("pass identity already has different motion")
                return json.loads(prior["result"])
            order = WorkOrders.at_traverse(db, traversal.order)
            if traversal.machine != order["machine"]:
                raise ValueError("machine does not hold this rescan order")
            windows = order["plan"]["windows"]
            if traversal.leg >= len(windows):
                raise ValueError("unknown rescan leg")
            requested = Window.parse(windows[traversal.leg])
            if not requested.contains(traversal.reached):
                raise ValueError("actual movement outside leg")
            # A leg can receive several pass receipts (partial trip, restart,
            # continuation).  Mark the leg reported when its first receipt is
            # committed; coverage completeness is recomputed from receipts.
            WorkOrders.at_report(db, traversal.order, traversal.leg)
            receipt = {**document, "receipt": traversal.checksum, "actual_cells": traversal.reached.length, "panel": order["panel"]}
            db.execute("INSERT INTO actual_passes VALUES (?,?,?,?)", (traversal.order, traversal.pass_id, traversal.checksum, canonical(receipt)))
        return receipt

    def read(self, order, identity):
        with transaction(self.database) as db:
            row = db.execute("SELECT result FROM actual_passes WHERE work_order=? AND pass_id=?", (order, identity)).fetchone()
        if row is None:
            raise LookupError("no receipt for movement")
        return json.loads(row["result"])

    def list(self, order):
        with transaction(self.database) as db:
            rows = db.execute("SELECT result FROM actual_passes WHERE work_order=? ORDER BY rowid", (order,))
            return [json.loads(row["result"]) for row in rows]
