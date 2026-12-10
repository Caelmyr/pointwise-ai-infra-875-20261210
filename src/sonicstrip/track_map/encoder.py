import json

from ..storage import canonical, transaction
from .contracts import Track


class Encoder:
    def __init__(self, path):
        self.path = path
        with transaction(path, writing=True) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS registered_tracks(
                    panel TEXT PRIMARY KEY,
                    content TEXT NOT NULL
                )
            """)

    def save(self, track):
        value = canonical(track.document())
        with transaction(self.path, writing=True) as db:
            db.execute("INSERT OR IGNORE INTO registered_tracks VALUES (?,?)", (track.panel, value))
            prior = db.execute("SELECT content FROM registered_tracks WHERE panel=?", (track.panel,)).fetchone()
            if prior["content"] != value:
                raise ValueError("panel already has a registered track")
        return track.document()

    def load(self, panel):
        with transaction(self.path) as db:
            row = db.execute("SELECT content FROM registered_tracks WHERE panel=?", (panel,)).fetchone()
        if row is None:
            raise LookupError("no encoder track for panel")
        return Track.parse(json.loads(row["content"]))

    def list(self):
        with transaction(self.path) as db:
            rows = db.execute("SELECT content FROM registered_tracks ORDER BY panel")
            return [Track.parse(json.loads(row["content"])) for row in rows]
