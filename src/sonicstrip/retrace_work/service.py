from ..storage import field, transaction
from .contracts import Retrace, summarize
from .queue import Queue


class WorkOrders:
    def __init__(self, path):
        self.path = path
        self.queue = Queue(path)

    def submit(self, body, plan, report):
        order = Retrace.create(body, plan, report)
        return self.queue.create(order)

    def order(self, body):
        with transaction(self.path) as db:
            return self.queue.read(db, field(body, "order"))

    @staticmethod
    def at_traverse(db, name):
        return Queue.read(db, name)

    @staticmethod
    def at_complete(db, name, index):
        return Queue.complete(db, name, index)

    @staticmethod
    def at_report(db, name, index):
        return Queue.mark_reported(db, name, index)

    def history(self, body):
        panel = field(body, "panel")
        entries = self.queue.list(panel)
        shift = body.get("shift")
        if shift is not None:
            entries = [record for record in entries if record["shift"] == shift]
        return {
            "panel": panel,
            "shift": shift,
            "orders": [summarize(record) for record in entries],
            "total": len(entries),
        }

    def outstanding(self, body):
        order = self.order(body)
        remaining = []
        for index, state in enumerate(order["status"]):
            if state == "ready":
                remaining.append({"leg": index, **order["plan"]["windows"][index]})
        return {
            "order": order["order"],
            "machine": order["machine"],
            "pending": remaining,
            "ready": len(remaining),
        }

    def machine_lineup(self, body):
        panel = field(body, "panel")
        machine = field(body, "machine")
        orders = []
        for record in self.queue.list(panel):
            if record["machine"] != machine:
                continue
            pending_count = record["status"].count("ready")
            if pending_count:
                orders.append({"shift": record["shift"], **summarize(record)})
        return {
            "panel": panel,
            "machine": machine,
            "total": len(orders),
            "ready_legs": sum(item["remaining_legs"] for item in orders),
            "orders": orders,
        }

    def plan_lengths(self, body):
        order = self.order(body)
        rows = []
        for index, (window, state) in enumerate(zip(order["plan"]["windows"], order["status"], strict=True)):
            rows.append({
                "leg": index,
                "state": state,
                "planned_cells": window["stop"] - window["start"],
                **window,
            })
        return {
            "order": order["order"],
            "shift": order["shift"],
            "legs": rows,
            "planned_cells": sum(row["planned_cells"] for row in rows),
        }
