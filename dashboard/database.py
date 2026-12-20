"""SQLite storage for telemetry samples, events and sent commands."""
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime

SCHEMA = """
CREATE TABLE IF NOT EXISTS telemetry(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  timestamp TEXT NOT NULL,
  payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  timestamp TEXT NOT NULL,
  level TEXT NOT NULL,
  title TEXT NOT NULL,
  details TEXT);
CREATE TABLE IF NOT EXISTS commands(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  timestamp TEXT NOT NULL,
  command TEXT NOT NULL,
  result TEXT NOT NULL);
"""


def _now():
    return datetime.now().isoformat(timespec="seconds")


class Database:
    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with closing(self._connect()) as c, c:
            c.executescript(SCHEMA)

    def _connect(self):
        return sqlite3.connect(self.path, timeout=5)

    def _write(self, sql, params):
        with closing(self._connect()) as c, c:
            c.execute(sql, params)

    def _read(self, sql, params):
        with closing(self._connect()) as c:
            return c.execute(sql, params).fetchall()

    # ---- writes -------------------------------------------------------
    def telemetry(self, payload):
        self._write("INSERT INTO telemetry(timestamp, payload) VALUES(?, ?)", (_now(), json.dumps(payload)))

    def event(self, level, title, details=""):
        self._write("INSERT INTO events(timestamp, level, title, details) VALUES(?, ?, ?, ?)",
                    (_now(), level, title, details))

    def command(self, cmd, result):
        self._write("INSERT INTO commands(timestamp, command, result) VALUES(?, ?, ?)", (_now(), cmd, result))

    # ---- reads --------------------------------------------------------
    def history(self, limit=100):
        rows = self._read("SELECT timestamp, payload FROM telemetry ORDER BY id DESC LIMIT ?", (limit,))
        return [{"timestamp": t, **json.loads(p)} for t, p in reversed(rows)]

    def events(self, limit=100):
        rows = self._read("SELECT timestamp, level, title, details FROM events ORDER BY id DESC LIMIT ?", (limit,))
        return [{"timestamp": r[0], "level": r[1], "title": r[2], "details": r[3]} for r in rows]

    def commands(self, limit=100):
        rows = self._read("SELECT timestamp, command, result FROM commands ORDER BY id DESC LIMIT ?", (limit,))
        return [{"timestamp": r[0], "command": r[1], "result": r[2]} for r in rows]
