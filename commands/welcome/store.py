"""One welcome, farewell and welcome DM message per server."""
import json
import sqlite3
from contextlib import closing

from core.config import GREETINGS_DATABASE

KINDS = {"join": "welcome", "leave": "farewell", "dm": "dm"}  # kind -> subcommand of !greeting


class GreetingStore:
    def __init__(self, path=GREETINGS_DATABASE):
        self.path = path
        self.run("CREATE TABLE IF NOT EXISTS greetings (guild_id INTEGER, kind TEXT, data TEXT NOT NULL, "
                 "PRIMARY KEY (guild_id, kind))")

    def run(self, query, *parameters):
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                return db.execute(query, parameters).fetchall()

    def all(self, guild_id):
        rows = self.run("SELECT kind, data FROM greetings WHERE guild_id = ?", guild_id)
        return {kind: json.loads(data) for kind, data in rows}

    def save(self, guild_id, kind, data):
        self.run("INSERT OR REPLACE INTO greetings VALUES (?, ?, ?)", guild_id, kind, json.dumps(data))

    def delete(self, guild_id, kind):
        self.run("DELETE FROM greetings WHERE guild_id = ? AND kind = ?", guild_id, kind)
