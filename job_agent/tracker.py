"""Local SQLite tracker with atomic, one-attempt submission protection."""
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl, urlencode

def identity_url(url):
    p = urlsplit(url)
    q = sorted((k,v) for k,v in parse_qsl(p.query) if not k.casefold().startswith("utm_"))
    return (p.hostname, p.path.rstrip("/"), urlencode(q))

def duplicate(a,b):
    return (identity_url(a["url"]) == identity_url(b["url"]) or
            (a["company"].casefold().strip() == b["company"].casefold().strip()
             and a["key"].rsplit(":",1)[-1] == b["key"].rsplit(":",1)[-1]))

class Tracker:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path,timeout=10)
        self.db.row_factory = sqlite3.Row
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

    def _check_duplicates(self, key):
        row = self.db.execute("SELECT * FROM jobs WHERE key=?", (key,)).fetchone()
        if row is None or row["decision"] == "excluded":
            raise ValueError("Unknown job or explicit exclusion")
        for other in self.db.execute("SELECT * FROM jobs WHERE key<>? AND status<>'discovered'",(key,)):
            if duplicate(row,other):
                raise ValueError("Possible duplicate requisition or posting already in progress/review/submitted")
        return row

    def claim(self, key):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row=self._check_duplicates(key)
            if row["status"] != "discovered":
                raise ValueError("Already prepared, in progress, submitted, or unknown job; inspect tracker first")
            self.db.execute("UPDATE jobs SET status='preparing', updated=CURRENT_TIMESTAMP WHERE key=?", (key,))

    def review(self, key):
        with self.db:
            self.db.execute("UPDATE jobs SET status='review required', updated=CURRENT_TIMESTAMP WHERE key=? AND status='preparing'", (key,))

    def begin_submission(self,key):
        """Commit an irreversible attempt lock before interacting with the submit button."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row=self._check_duplicates(key)
            if row["status"]!="preparing":
                raise ValueError("Submission already attempted or preparation not active; do not retry")
            self.db.execute("UPDATE jobs SET status='submission attempted: confirmation unknown', updated=CURRENT_TIMESTAMP WHERE key=?",(key,))

    def confirm_submission(self,key,confirmation):
        if not confirmation or len(confirmation)>120:
            raise ValueError("Invalid confirmation evidence")
        with self.db:
            n=self.db.execute("""UPDATE jobs SET status='submitted (portal confirmation observed)', confirmation=?, updated=CURRENT_TIMESTAMP
                WHERE key=? AND status='submission attempted: confirmation unknown'""",(confirmation,key)).rowcount
            if n!=1:
                raise ValueError("No pending submission attempt")

    def status(self,key):
        row=self.db.execute("SELECT status FROM jobs WHERE key=?",(key,)).fetchone()
        if row is None:
            raise ValueError("Unknown job")
        return row["status"]

    def mark_submitted(self, key, confirmation):
        if not confirmation.strip() or len(confirmation)>120:
            raise ValueError("Record a real confirmation reference (1–120 characters) after verifying submission")
        with self.db:
            n = self.db.execute("""UPDATE jobs SET status='submitted (user recorded)', confirmation=?, updated=CURRENT_TIMESTAMP WHERE key=?
                AND status IN ('review required','submission attempted: confirmation unknown')""", (confirmation, key)).rowcount
        if n != 1:
            raise ValueError("Only a prepared application or uncertain attempt can be marked submitted")

    def list(self):
        return [dict(row) for row in self.db.execute("SELECT * FROM jobs ORDER BY updated DESC, key")]
