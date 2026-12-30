"""Check that a packaged build starts and keeps its data after it closes.

Usage: python scripts/check_packaged_app.py dist/SalonBillingSystem/SalonBillingSystem.exe
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path


def run_once(program: Path, home: Path) -> None:
    """Start the app, let it settle, and close it."""
    env = {**os.environ, "LOCALAPPDATA": str(home), "HOME": str(home), "QT_QPA_PLATFORM": "offscreen"}
    env.pop("BILLING_DATA_DIR", None)
    process = subprocess.Popen([str(program)], env=env)
    log = None
    for _ in range(60):
        time.sleep(1)
        if process.poll() is not None:
            sys.exit(f"The app closed by itself with code {process.returncode}.")
        log = next(home.rglob("app.log"), None)
        if log and "Window open" in log.read_text(encoding="utf-8"):
            break
    process.terminate()
    process.wait(30)
    text = log.read_text(encoding="utf-8") if log else "no log file"
    if "Window open" not in text or "CRITICAL" in text:
        sys.exit(f"The app did not start properly:\n{text}")
    log.unlink()


def main() -> None:
    program = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder)
        run_once(program, home)
        database = next(home.rglob("billing.db"), None)
        if not database:
            sys.exit("No database outside the program folder: bills would be lost.")
        with closing(sqlite3.connect(database)) as connection:
            connection.execute("INSERT INTO customer (name, phone) VALUES ('Check', '1')")
            connection.commit()
        run_once(program, home)
        with closing(sqlite3.connect(database)) as connection:
            count = connection.execute("SELECT COUNT(*) FROM customer").fetchone()[0]
        if count != 1 or not list(home.rglob("*_startup.db")):
            sys.exit("Data or startup backup missing after a restart.")
    print("The packaged app starts, and its data is still there after a restart.")


if __name__ == "__main__":
    main()
