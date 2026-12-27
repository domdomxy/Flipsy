"""Coins and items are shared by every server.

They are stored under one placeholder server ID. Data saved per server by earlier
versions is merged into it once, after a backup copy of the database is made.
"""
import logging
import sqlite3
from contextlib import closing
from pathlib import Path

logger = logging.getLogger(__name__)

GLOBAL = 0


def back_up(db, path):
    """Copy an open database beside itself, without overwriting an earlier backup."""
    path = Path(path)
    target = path.with_name(f"{path.stem}.per-server-backup.db")
    if not target.exists():
        with closing(sqlite3.connect(target)) as copy:
            db.backup(copy)
        logger.info(f"Backed up {path.name} to {target.name} before merging servers.")
