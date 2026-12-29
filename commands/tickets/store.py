"""Ticket settings and tickets, saved in SQLite so restarts keep them."""
import json
import sqlite3
from contextlib import closing

from core.config import TICKETS_DATABASE

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (guild_id INTEGER PRIMARY KEY, category_id INTEGER,
    staff_role_id INTEGER, transcript_channel_id INTEGER, counter INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS tickets (channel_id INTEGER PRIMARY KEY, guild_id INTEGER, number INTEGER,
    opener_id INTEGER, claimer_id INTEGER, subject TEXT, closed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS messages (guild_id INTEGER PRIMARY KEY, look TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS panels (guild_id INTEGER PRIMARY KEY, channel_id INTEGER, message_id INTEGER,
    look TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS extra_panels (guild_id INTEGER NOT NULL, slot INTEGER NOT NULL, channel_id INTEGER,
    message_id INTEGER, look TEXT NOT NULL DEFAULT '{}', PRIMARY KEY (guild_id, slot));
CREATE TABLE IF NOT EXISTS topics (id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL,
    name TEXT NOT NULL, summary TEXT NOT NULL, answer TEXT NOT NULL, tickets INTEGER NOT NULL);
"""


class TicketStore:
    def __init__(self, path=TICKETS_DATABASE):
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            db.executescript(SCHEMA)
            if "look" not in [column[1] for column in db.execute("PRAGMA table_info(topics)")]:
                db.execute("ALTER TABLE topics ADD COLUMN look TEXT NOT NULL DEFAULT '{}'")

    def _run(self, query, *parameters):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            with db:
                return db.execute(query, parameters).fetchall()

    # ---- Categories members pick from before opening a ticket

    def topics(self, guild_id):
        return self._run("SELECT * FROM topics WHERE guild_id = ? ORDER BY id", guild_id)

    def topic(self, guild_id, topic_id):
        rows = self._run("SELECT * FROM topics WHERE guild_id = ? AND id = ?", guild_id, topic_id)
        return rows[0] if rows else None

    def save_topic(self, guild_id, name, summary, answer, tickets, topic_id=None):
        values = (name, summary, answer, int(tickets))
        if topic_id is None:
            with closing(sqlite3.connect(self.path)) as db, db:
                return db.execute("INSERT INTO topics (name, summary, answer, tickets, guild_id) "
                                  "VALUES (?, ?, ?, ?, ?)", (*values, guild_id)).lastrowid
        self._run("UPDATE topics SET name = ?, summary = ?, answer = ?, tickets = ? "
                  "WHERE id = ? AND guild_id = ?", *values, topic_id, guild_id)
        return topic_id

    def save_topic_look(self, guild_id, topic_id, look):
        self._run("UPDATE topics SET look = ? WHERE id = ? AND guild_id = ?",
                  json.dumps(look), topic_id, guild_id)

    def remove_topic(self, guild_id, topic_id):
        self._run("DELETE FROM topics WHERE id = ? AND guild_id = ?", topic_id, guild_id)

    def settings(self, guild_id):
        rows = self._run("SELECT * FROM settings WHERE guild_id = ?", guild_id)
        return rows[0] if rows else None

    def configure(self, guild_id, category_id, staff_role_id):
        self._run(
            "INSERT INTO settings (guild_id, category_id, staff_role_id) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id) DO UPDATE SET category_id = excluded.category_id, "
            "staff_role_id = excluded.staff_role_id", guild_id, category_id, staff_role_id)

    def set_transcripts(self, guild_id, channel_id):
        self._run("UPDATE settings SET transcript_channel_id = ? WHERE guild_id = ?", channel_id, guild_id)

    def disable(self, guild_id):
        """Stop new tickets. The counter and existing tickets are kept."""
        self._run("UPDATE settings SET category_id = NULL WHERE guild_id = ?", guild_id)

    # Panel 1 is the one the Discord commands manage; the website can add two more.
    @staticmethod
    def _panel(guild_id, slot):
        if slot == 1:
            return "panels", "guild_id = ?", (guild_id,)
        return "extra_panels", "guild_id = ? AND slot = ?", (guild_id, slot)

    def _panel_row(self, guild_id, slot):
        table, where, keys = self._panel(guild_id, slot)
        rows = self._run(f"SELECT * FROM {table} WHERE {where}", *keys)
        return rows[0] if rows else None

    def _save_panel(self, guild_id, slot, **columns):
        table, where, keys = self._panel(guild_id, slot)
        if not self._panel_row(guild_id, slot):
            names = "guild_id" if slot == 1 else "guild_id, slot"
            self._run(f"INSERT INTO {table} ({names}) VALUES ({', '.join('?' * len(keys))})", *keys)
        changes = ", ".join(f"{name} = ?" for name in columns)
        self._run(f"UPDATE {table} SET {changes} WHERE {where}", *columns.values(), *keys)

    def panel_values(self, guild_id, slot=1):
        """Only what staff changed; anything missing uses the default."""
        row = self._panel_row(guild_id, slot)
        return json.loads(row["look"]) if row else {}

    def save_panel_values(self, guild_id, values, slot=1):
        self._save_panel(guild_id, slot, look=json.dumps(values))

    def panel_location(self, guild_id, slot=1):
        row = self._panel_row(guild_id, slot)
        return (row["channel_id"], row["message_id"]) if row and row["message_id"] else None

    def save_panel_location(self, guild_id, channel_id, message_id, slot=1):
        self._save_panel(guild_id, slot, channel_id=channel_id, message_id=message_id)

    def panel_slots(self, guild_id):
        """The panels that exist: customised, posted or both."""
        return [slot for slot in (1, 2, 3)
                if self.panel_values(guild_id, slot) or self.panel_location(guild_id, slot)]

    def delete_panel(self, guild_id, slot):
        table, where, keys = self._panel(guild_id, slot)
        self._run(f"DELETE FROM {table} WHERE {where}", *keys)

    def message_values(self, guild_id):
        rows = self._run("SELECT look FROM messages WHERE guild_id = ?", guild_id)
        return json.loads(rows[0]["look"]) if rows else {}

    def save_message_values(self, guild_id, values):
        self._run("INSERT OR REPLACE INTO messages VALUES (?, ?)", guild_id, json.dumps(values))

    def next_number(self, guild_id):
        self._run("UPDATE settings SET counter = counter + 1 WHERE guild_id = ?", guild_id)
        return self.settings(guild_id)["counter"]

    def add(self, channel_id, guild_id, number, opener_id, subject):
        self._run("INSERT INTO tickets (channel_id, guild_id, number, opener_id, subject) VALUES (?, ?, ?, ?, ?)",
                  channel_id, guild_id, number, opener_id, subject)

    def get(self, channel_id):
        rows = self._run("SELECT * FROM tickets WHERE channel_id = ?", channel_id)
        return rows[0] if rows else None

    def open_ticket(self, guild_id, opener_id):
        rows = self._run("SELECT * FROM tickets WHERE guild_id = ? AND opener_id = ? AND closed = 0",
                         guild_id, opener_id)
        return rows[0] if rows else None

    def open_tickets_of(self, guild_id):
        return self._run("SELECT * FROM tickets WHERE guild_id = ? AND closed = 0 ORDER BY number", guild_id)

    def closed_channels_of(self, guild_id, opener_id):
        rows = self._run("SELECT channel_id FROM tickets WHERE guild_id = ? AND opener_id = ? AND closed = 1",
                         guild_id, opener_id)
        return [row["channel_id"] for row in rows]

    def set_closed(self, channel_id, closed):
        self._run("UPDATE tickets SET closed = ? WHERE channel_id = ?", int(closed), channel_id)

    def claim(self, channel_id, user_id):
        self._run("UPDATE tickets SET claimer_id = ? WHERE channel_id = ?", user_id, channel_id)

    def remove(self, channel_id):
        self._run("DELETE FROM tickets WHERE channel_id = ?", channel_id)
