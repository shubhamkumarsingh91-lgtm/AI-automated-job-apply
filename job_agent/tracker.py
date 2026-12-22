"""Local SQLite tracker; does not persist resume or application field values."""
import sqlite3
from pathlib import Path

class Tracker:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS jobs (
            key TEXT PRIMARY KEY, company TEXT NOT NULL, title TEXT NOT NULL,
            url TEXT NOT NULL, score INTEGER, decision TEXT NOT NULL, status TEXT NOT NULL,
            updated TEXT DEFAULT CURRENT_TIMESTAMP, confirmation TEXT
        )""")
        self.db.commit()

    def add(self, job, score, decision):
        with self.db:
            self.db.execute("""INSERT INTO jobs (key, company, title, url, score, decision, status)
            VALUES (?, ?, ?, ?, ?, ?, 'discovered')
            ON CONFLICT(key) DO UPDATE SET score=excluded.score, decision=excluded.decision, updated=CURRENT_TIMESTAMP""",
            (job.key, job.company, job.title, job.url, score, decision))

    def claim(self, key):
        with self.db:
            count = self.db.execute(
                "UPDATE jobs SET status='preparing', updated=CURRENT_TIMESTAMP WHERE key=? AND status='discovered'",
                (key,)).rowcount
        if count != 1:
            raise ValueError("Already prepared, in progress, submitted, or unknown job; inspect tracker first")

    def review(self, key):
        with self.db:
            self.db.execute("UPDATE jobs SET status='review required', updated=CURRENT_TIMESTAMP WHERE key=? AND status='preparing'", (key,))

    def mark_submitted(self, key, confirmation):
        if not confirmation.strip():
            raise ValueError("Record a real confirmation reference after your manual submission")
        with self.db:
            n = self.db.execute("UPDATE jobs SET status='submitted (user recorded)', confirmation=?, updated=CURRENT_TIMESTAMP WHERE key=? AND status='review required'", (confirmation, key)).rowcount
        if n != 1:
            raise ValueError("Only a prepared application can be marked submitted")

    def list(self):
        self.db.row_factory = sqlite3.Row
        return [dict(row) for row in self.db.execute("SELECT * FROM jobs ORDER BY updated DESC, key")]
