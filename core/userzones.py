"""The time zone a member's browser reported on the website. Private: only used for their own replies."""
import sqlite3
from contextlib import closing
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from core.config import TIMEZONE_DATABASE


def run(query, *parameters, path=None):
    with closing(sqlite3.connect(path or TIMEZONE_DATABASE)) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS user_zones (user_id INTEGER PRIMARY KEY, zone TEXT NOT NULL)")
            return db.execute(query, parameters).fetchall()


def save(user_id, zone, path=None):
    """Keeps a known zone, unless the member removed theirs."""
    try:
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        return
    run("INSERT INTO user_zones VALUES (?, ?) ON CONFLICT (user_id) DO UPDATE SET zone = excluded.zone "
        "WHERE user_zones.zone != ''", user_id, zone, path=path)


def get(user_id, path=None):
    rows = run("SELECT zone FROM user_zones WHERE user_id = ?", user_id, path=path)
    return (rows[0][0] or None) if rows else None


def forget(user_id, path=None):
    """An empty zone remembers the choice, so the website can't add it back."""
    run("INSERT OR REPLACE INTO user_zones VALUES (?, '')", user_id, path=path)
