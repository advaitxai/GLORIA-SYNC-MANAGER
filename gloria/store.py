import os
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS connections (
    id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, target TEXT NOT NULL,
    member TEXT NOT NULL, smart INTEGER NOT NULL, date_mode TEXT NOT NULL,
    exclusions TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0,
    previewed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY, connection_id INTEGER NOT NULL, started TEXT NOT NULL,
    finished TEXT, copied INTEGER DEFAULT 0, skipped INTEGER DEFAULT 0,
    errors INTEGER DEFAULT 0, detail TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS files (
    connection_id INTEGER, source TEXT, hash TEXT, target TEXT NOT NULL,
    size INTEGER NOT NULL, created REAL NOT NULL, modified REAL NOT NULL,
    metadata TEXT NOT NULL, PRIMARY KEY(connection_id, source, hash)
);
CREATE INDEX IF NOT EXISTS files_by_hash ON files(connection_id, hash);
CREATE INDEX IF NOT EXISTS files_by_target_hash ON files(hash);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, run_id INTEGER, connection_id INTEGER, at TEXT NOT NULL,
    source TEXT NOT NULL, target TEXT, size INTEGER DEFAULT 0, status TEXT NOT NULL, detail TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS events_by_time ON events(id DESC);
"""


class Store:
    def __init__(self, root=None):
        if root is None:
            if os.getenv("LOCALAPPDATA"):
                base = Path(os.environ["LOCALAPPDATA"])
            elif sys.platform == "darwin":
                base = Path.home() / "Library" / "Application Support"
            else:
                base = Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local" / "share"))
            root = base / "Gloria Sync Manager"
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        with self.open() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def open(self):
        db = sqlite3.connect(self.root / "gloria.sqlite3", timeout=20)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def setting(self, key, default):
        with self.open() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set(self, key, value):
        with self.open() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, str(value)))

    def connections(self):
        with self.open() as db:
            return db.execute("SELECT * FROM connections ORDER BY id").fetchall()
