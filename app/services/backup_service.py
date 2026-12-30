"""Backup service for local database backups."""

from __future__ import annotations

import re
import shutil
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

from ..constants import BACKUP_DIR, DATABASE_FILE
from ..dto.backup_dto import BackupInfo
from ..infrastructure.cloud_drive import CloudDriveAdapter
from ..infrastructure.crypto import encrypt_file
from ..infrastructure.logging import logger
from ..infrastructure.sqlite_files import copy_database


class BackupService:
    """Service for creating database backups."""

    def __init__(self, cloud_adapter: Optional[CloudDriveAdapter] = None) -> None:
        self._cloud_adapter = cloud_adapter

    def create_backup(
        self,
        reason: str = "manual",
        encrypt: bool = False,
        password: str | None = None,
        upload: bool = False,
    ) -> BackupInfo:
        if encrypt:
            if not password:
                raise ValueError("Password required for encrypted backups")
            if not self._is_strong_password(password):
                raise ValueError(
                    "Password must be at least 8 characters and include uppercase, "
                    "lowercase, number, and special character"
                )

        db_path = Path(DATABASE_FILE)
        if not db_path.exists():
            raise FileNotFoundError("Database file not found")

        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        now = datetime.now()
        backup_file = BACKUP_DIR / f"backup_{now:%Y%m%d_%H%M%S}_{reason}.db"
        while backup_file.exists() or backup_file.with_suffix(".db.enc").exists():
            now += timedelta(seconds=1)
            backup_file = BACKUP_DIR / f"backup_{now:%Y%m%d_%H%M%S}_{reason}.db"

        try:
            copy_database(db_path, backup_file)
        except sqlite3.DatabaseError:
            # A damaged database still gets a byte copy: it may be the only one left.
            shutil.copy2(db_path, backup_file)

        if encrypt:
            encrypted_path = backup_file.with_suffix(backup_file.suffix + ".enc")
            try:
                if not encrypt_file(str(backup_file), str(encrypted_path), password):
                    raise RuntimeError("Backup encryption failed")
            finally:
                backup_file.unlink(missing_ok=True)
            backup_file = encrypted_path

        if upload:
            if not self._cloud_adapter:
                raise RuntimeError("Cloud adapter not configured")
            remote_name = backup_file.name
            file_id = self._cloud_adapter.upload_file(str(backup_file), remote_name)
            if not file_id:
                raise RuntimeError("Cloud upload failed")

        logger.info("Database backup created: %s", backup_file)
        self.cleanup_old_backups(keep=10)
        return BackupInfo(path=str(backup_file), created_at=datetime.now(), reason=reason)

    def list_backups(self) -> List[BackupInfo]:
        backups: List[BackupInfo] = []
        for backup_file in sorted(BACKUP_DIR.glob("backup_*.db*"), key=lambda p: p.stat().st_mtime, reverse=True):
            created_at = datetime.fromtimestamp(backup_file.stat().st_mtime)
            backups.append(
                BackupInfo(path=str(backup_file), created_at=created_at, reason=self._reason(backup_file))
            )
        return backups

    def delete_old_backups(self, keep: int = 10) -> None:
        self.cleanup_old_backups(keep=keep)

    def cleanup_old_backups(self, keep: int = 10) -> None:
        """Keep the newest backups of each kind, so daily ones never push out the user's own."""
        by_reason: dict[str, list[Path]] = {}
        for backup_file in sorted(
            BACKUP_DIR.glob("backup_*.db*"), key=lambda p: (p.stat().st_mtime, p.name), reverse=True
        ):
            by_reason.setdefault(self._reason(backup_file), []).append(backup_file)
        for backups in by_reason.values():
            for old_backup in backups[keep:]:
                old_backup.unlink(missing_ok=True)
                logger.info("Deleted old backup: %s", old_backup)

    @staticmethod
    def _reason(backup_file: Path) -> str:
        parts = backup_file.name.split(".db")[0].split("_")
        if len(parts) >= 4:
            return "_".join(parts[3:])
        return parts[2] if len(parts) == 3 and not parts[2].isdigit() else "manual"

    @staticmethod
    def _is_strong_password(password: str) -> bool:
        return bool(
            len(password) >= 8
            and re.search(r"[A-Z]", password)
            and re.search(r"[a-z]", password)
            and re.search(r"[0-9]", password)
            and re.search(r"[^A-Za-z0-9]", password)
        )
