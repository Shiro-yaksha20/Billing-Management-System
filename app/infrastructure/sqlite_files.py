"""Copy and check SQLite files without disturbing a database that is in use."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

REQUIRED_TABLES = {"bill", "bill_item", "customer", "service", "setting", "staff"}


def copy_database(source: str | Path, target: str | Path) -> None:
    """Copy a database with SQLite's own backup, which waits for open transactions."""
    with closing(sqlite3.connect(source)) as from_db, closing(sqlite3.connect(target)) as to_db:
        from_db.backup(to_db)


def find_problem(path: str | Path) -> str | None:
    """Return why a file cannot be used as a billing database, or None."""
    try:
        with closing(sqlite3.connect(path)) as connection:
            if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                return "This backup file is damaged."
            names = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    except sqlite3.DatabaseError:
        return "This file is not a billing backup, or it is damaged or encrypted."
    if not REQUIRED_TABLES <= names:
        return "This file is a database, but not one from this app."
    return None
