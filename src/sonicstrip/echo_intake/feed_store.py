import json

from ..storage import canonical, digest, transaction


class EchoArchive:
    def __init__(self, path):
        self.path = path
        with transaction(path, writing=True) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS echo_uploads(
                    panel TEXT NOT NULL, transmission TEXT NOT NULL,
                    payload TEXT NOT NULL, checksum TEXT NOT NULL,
                    PRIMARY KEY(panel,transmission)
                )
            """)

    def store(self, upload):
        document = upload.document()
        fingerprint = digest(document)
        with transaction(self.path, writing=True) as db:
            row = db.execute("SELECT checksum FROM echo_uploads WHERE panel=? AND transmission=?",
                             (upload.panel, upload.transmission)).fetchone()
            if row:
                if row["checksum"] != fingerprint:
                    raise ValueError("different payload under existing transmission")
                return False
            db.execute("INSERT INTO echo_uploads VALUES (?,?,?,?)",
                       (upload.panel, upload.transmission, canonical(document), fingerprint))
            return True

    def drives(self, panel):
        with transaction(self.path) as db:
            rows = db.execute("SELECT payload, checksum FROM echo_uploads WHERE panel=? ORDER BY transmission", (panel,))
            result = []
            for row in rows:
                upload = json.loads(row["payload"])
                if digest(upload) != row["checksum"]:
                    raise ValueError("echo upload checksum mismatch")
                result.append(upload)
            return result
