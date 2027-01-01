"""Waiting reminders, saved in SQLite so restarts keep them."""
import sqlite3
import time
from contextlib import closing

from .config import REMINDERS_DATABASE


class ReminderStore:
    def __init__(self, path=REMINDERS_DATABASE):
        self.path = path
        self._run("CREATE TABLE IF NOT EXISTS reminders (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                  "user_id INTEGER, channel_id INTEGER, text TEXT, due REAL)")
        if "created" not in [column[1] for column in self._run("PRAGMA table_info(reminders)")]:
            self._run("ALTER TABLE reminders ADD COLUMN created REAL")  # older reminders have none
        if "dm" not in [column[1] for column in self._run("PRAGMA table_info(reminders)")]:
            self._run("ALTER TABLE reminders ADD COLUMN dm INTEGER NOT NULL DEFAULT 0")

    def _run(self, query, *parameters):
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                return db.execute(query, parameters).fetchall()

    def add(self, user_id, channel_id, text, due):
        return self._run("INSERT INTO reminders (user_id, channel_id, text, due, created) VALUES (?, ?, ?, ?, ?) "
                         "RETURNING id", user_id, channel_id, text, due, time.time())[0][0]

    def of(self, user_id):
        """(id, text, due, dm), soonest first."""
        return self._run("SELECT id, text, due, dm FROM reminders WHERE user_id = ? ORDER BY due", user_id)

    def due(self, now):
        return self._run("SELECT id, user_id, channel_id, text, dm, created FROM reminders WHERE due <= ?", now)

    def set_dm(self, reminder_id, user_id, dm):
        """Returns False if that reminder is no longer waiting."""
        return bool(self._run("UPDATE reminders SET dm = ? WHERE id = ? AND user_id = ? RETURNING id",
                              int(dm), reminder_id, user_id))

    def remove(self, reminder_id, user_id=None):
        """Returns False if there was nothing to remove."""
        if user_id is None:
            return bool(self._run("DELETE FROM reminders WHERE id = ? RETURNING id", reminder_id))
        return bool(self._run("DELETE FROM reminders WHERE id = ? AND user_id = ? RETURNING id",
                              reminder_id, user_id))
