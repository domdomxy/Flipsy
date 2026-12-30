"""Slowmode for one role in one channel. Discord has none, so the bot enforces it."""
import os
import sqlite3
from contextlib import closing

from core.config import REMINDERS_DATABASE

PATH = os.path.join(os.path.dirname(str(REMINDERS_DATABASE)), "rolecooldowns.db")


def run(query, *values):
    with closing(sqlite3.connect(PATH)) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS cooldowns (channel INTEGER, role INTEGER, seconds INTEGER, "
                       "PRIMARY KEY (channel, role))")
            return db.execute(query, values).fetchall()


def of(channel_id):
    """{role id: seconds}"""
    return dict(run("SELECT role, seconds FROM cooldowns WHERE channel = ?", channel_id))


def put(channel_id, role_id, seconds):
    run("INSERT OR REPLACE INTO cooldowns VALUES (?, ?, ?)", channel_id, role_id, seconds)


def remove(channel_id, role_id):
    """Returns False if there was none."""
    return bool(run("DELETE FROM cooldowns WHERE channel = ? AND role = ? RETURNING role", channel_id, role_id))
