"""SQLite storage. One small file, no server to run."""

import os
import sqlite3
import threading

_lock = threading.Lock()
_path = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS journeys (
    id              TEXT PRIMARY KEY,
    owner_key       TEXT NOT NULL,
    contact_token   TEXT NOT NULL UNIQUE,
    base_url        TEXT NOT NULL,
    traveller_name  TEXT NOT NULL,
    contact_name    TEXT NOT NULL,
    contact_phone   TEXT NOT NULL,
    mode            TEXT NOT NULL,
    dest_label      TEXT NOT NULL,
    dest_lat        REAL NOT NULL,
    dest_lng        REAL NOT NULL,
    origin_lat      REAL NOT NULL,
    origin_lng      REAL NOT NULL,
    distance_m      REAL NOT NULL,
    expected_s      INTEGER NOT NULL,
    buffer_s        INTEGER NOT NULL,
    stall_s         INTEGER,
    checkin_s       INTEGER NOT NULL,
    offline_s       INTEGER NOT NULL,
    quiet_s         INTEGER NOT NULL,
    demo            INTEGER NOT NULL DEFAULT 0,
    status          TEXT NOT NULL,
    started_at      REAL NOT NULL,
    last_seen       REAL NOT NULL,
    last_lat        REAL,
    last_lng        REAL,
    last_acc        REAL,
    last_fix_at     REAL,
    anchor_lat      REAL,
    anchor_lng      REAL,
    anchor_at       REAL,
    min_remaining   REAL,
    quiet_until     REAL,
    overdue_after   REAL,
    checkin_deadline REAL,
    checkin_reason  TEXT,
    alert_at        REAL,
    alert_reason    TEXT,
    ended_at        REAL
);
CREATE INDEX IF NOT EXISTS idx_journeys_status ON journeys(status);

CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    journey_id  TEXT NOT NULL REFERENCES journeys(id) ON DELETE CASCADE,
    ts          REAL NOT NULL,
    kind        TEXT NOT NULL,
    text        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_journey ON events(journey_id);

CREATE TABLE IF NOT EXISTS positions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    journey_id  TEXT NOT NULL REFERENCES journeys(id) ON DELETE CASCADE,
    ts          REAL NOT NULL,
    lat         REAL NOT NULL,
    lng         REAL NOT NULL,
    acc         REAL
);
CREATE INDEX IF NOT EXISTS idx_positions_journey ON positions(journey_id);

CREATE TABLE IF NOT EXISTS sms (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    journey_id  TEXT NOT NULL REFERENCES journeys(id) ON DELETE CASCADE,
    ts          REAL NOT NULL,
    kind        TEXT NOT NULL,
    to_number   TEXT NOT NULL,
    body        TEXT NOT NULL,
    provider    TEXT NOT NULL,
    status      TEXT NOT NULL,
    error       TEXT
);
CREATE INDEX IF NOT EXISTS idx_sms_journey ON sms(journey_id);
"""


def init(path):
    global _path
    _path = path
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    with connect() as con:
        con.executescript(SCHEMA)


def connect():
    if _path is None:
        raise RuntimeError("Database not initialised")
    con = sqlite3.connect(_path, timeout=15, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    return con


class transaction:
    """Serialises writes inside this process and wraps them in BEGIN/COMMIT."""

    def __enter__(self):
        _lock.acquire()
        self.con = connect()
        self.con.execute("BEGIN IMMEDIATE")
        return self.con

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None:
                self.con.execute("COMMIT")
            else:
                self.con.execute("ROLLBACK")
        finally:
            self.con.close()
            _lock.release()
        return False


def query(sql, params=()):
    con = connect()
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def query_one(sql, params=()):
    rows = query(sql, params)
    return rows[0] if rows else None
