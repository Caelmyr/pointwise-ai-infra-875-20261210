import json

from ..storage import canonical, transaction


class Queue:
    def __init__(self, path):
        self.path = path
        with transaction(path, writing=True) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS retraces (
                    order_key TEXT PRIMARY KEY,
                    panel TEXT NOT NULL,
                    shift TEXT NOT NULL,
                    machine TEXT NOT NULL,
                    plan TEXT NOT NULL,
                    legs TEXT NOT NULL
                )
            """)

    @staticmethod
    def view(row):
        if row is None:
            raise LookupError("rescan order missing")
        return {"order": row["order_key"], "status": json.loads(row["legs"]), **json.loads(row["plan"])}

    @classmethod
    def read(cls, db, name):
        return cls.view(db.execute("SELECT * FROM retraces WHERE order_key=?", (name,)).fetchone())

    def create(self, order):
        values = order.document()
        legs = ["ready"] * len(order.plan["windows"])
        with transaction(self.path, writing=True) as db:
            db.execute("INSERT OR IGNORE INTO retraces VALUES (?,?,?,?,?,?)",
                       (order.order, order.panel, order.shift, order.machine, canonical(values), canonical(legs)))
            return self.read(db, order.order)

    @classmethod
    def complete(cls, db, order, index):
        current = cls.read(db, order)
        status = current["status"]
        if not 0 <= index < len(status) or status[index] != "ready":
            raise ValueError("leg is not pending")
        status[index] = "complete"
        db.execute("UPDATE retraces SET legs=? WHERE order_key=?", (canonical(status), order))
        return cls.read(db, order)

    @classmethod
    def mark_reported(cls, db, order, index):
        """Record that a movement receipt exists for a leg.

        A leg may be walked in several partial passes (a shift handover can
        stop mid-leg and resume later).  The queue state only tracks whether
        the leg has been reported at least once; physical completeness is
        always derived from the receipt intervals by the coverage windows
        layer, so a partial pass never closes the un-walked cells.
        """
        current = cls.read(db, order)
        status = current["status"]
        if not 0 <= index < len(status):
            raise ValueError("leg is not pending")
        if status[index] == "ready":
            status[index] = "complete"
            db.execute("UPDATE retraces SET legs=? WHERE order_key=?", (canonical(status), order))
        return cls.read(db, order)

    def list(self, panel):
        with transaction(self.path) as db:
            rows = db.execute("SELECT * FROM retraces WHERE panel=? ORDER BY rowid", (panel,))
            return [self.view(row) for row in rows]
