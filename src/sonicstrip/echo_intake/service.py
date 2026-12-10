from collections import Counter

from ..storage import field
from .contracts import Upload
from .feed_store import EchoArchive


class Signals:
    def __init__(self, db):
        self.archive = EchoArchive(db)

    def ingest(self, body):
        upload = Upload.parse(body)
        return {
            "retained": self.archive.store(upload),
            "transmission": upload.transmission,
            "received": len(upload.rows),
            "useful": sum(row.useful for row in upload.rows),
        }

    def rows(self, panel):
        for upload in self.archive.drives(panel):
            yield from upload["rows"]

    def inventory(self, request):
        panel = field(request, "panel")
        batches = self.archive.drives(panel)
        position = Counter()
        gains = Counter()
        for upload in batches:
            for observation in upload["rows"]:
                position[observation["position"]] += 1
                gains[observation["gain"]] += 1
        return {
            "panel": panel,
            "batches": [upload["transmission"] for upload in batches],
            "count": sum(position.values()),
            "by_position": [{"position": spot, "rows": qty} for spot, qty in sorted(position.items())],
            "by_gain": [{"gain": gain, "rows": qty} for gain, qty in sorted(gains.items())],
        }

    def positions(self, request):
        panel = field(request, "panel")
        event = field(request, "event")
        rows = [row for row in self.rows(panel) if row["event"] == event]
        return {"panel": panel, "event": event, "observations": rows}

    def drive_quality(self, request):
        panel = field(request, "panel")
        identity = field(request, "transmission")
        for drive in self.archive.drives(panel):
            if drive["transmission"] == identity:
                return self._describe_drive(drive)
        raise LookupError("echo drive not found for panel")

    @staticmethod
    def _describe_drive(drive):
        usable = Counter()
        discarded = Counter()
        event_ids = set()
        for row in drive["rows"]:
            target = usable if row["useful"] else discarded
            target[row["position"]] += 1
            event_ids.add(row["event"])
        return {
            "panel": drive["panel"],
            "transmission": drive["transmission"],
            "raw_rows": len(drive["rows"]),
            "event_ids": len(event_ids),
            "usable_positions": sorted(usable),
            "discarded_only": sorted(discarded.keys() - usable.keys()),
            "discarded_rows": sum(discarded.values()),
        }

    def range_rows(self, request):
        from ..coverage_windows.contracts import Window

        window = Window.parse(request)
        panel = field(request, "panel")
        events = [row for row in self.rows(panel) if window.start <= row["position"] < window.stop]
        return {
            "panel": panel,
            **window.document(),
            "raw_rows": events,
            "usable_rows": sum(row["useful"] for row in events),
        }
