"""Application-wide constants and configuration defaults."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = Path(__file__).resolve().parent / "assets"


def find_data_dir() -> Path:
    """Return the folder that holds the database, receipts, logs and backups.

    A packaged app must not write next to its code: a one-file build unpacks into a
    temporary folder that is deleted on exit, and an update replaces the program folder.
    """
    chosen = os.environ.get("BILLING_DATA_DIR")
    if chosen:
        return Path(chosen).expanduser().resolve()
    if not getattr(sys, "frozen", False):
        return APP_DIR
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path.home() / ".local" / "share"
    return base / "SalonBillingSystem"


DATA_DIR = find_data_dir()
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Paths
DATABASE_FILE = str(DATA_DIR / "billing.db")
DATABASE_URL = f"sqlite:///{DATABASE_FILE}"
RECEIPTS_DIR = str(DATA_DIR / "receipts")
LOGS_DIR = str(DATA_DIR / "logs")
BACKUP_DIR = DATA_DIR / "backups"

# Business rules
MAX_IMPORT_ERRORS = 10
MAX_DISCOUNT_PERCENT = 100.0

# UI limits
MAX_SERVICE_NAME_LEN = 100
MAX_CATEGORY_LEN = 50
MAX_NOTES_LEN = 500
