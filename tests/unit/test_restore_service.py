"""Unit tests for RestoreService."""

from __future__ import annotations

from sqlalchemy import create_engine

from app.models import Base
from app.services.restore_service import RestoreService
import app.services.restore_service as restore_service


def make_backup(path) -> None:
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    engine.dispose()


def test_restore_backup_requires_password(tmp_path, monkeypatch) -> None:
    backup_path = tmp_path / "backup.db"
    make_backup(backup_path)
    monkeypatch.setattr(restore_service, "DATABASE_FILE", str(tmp_path / "db.sqlite"))

    service = RestoreService()
    result = service.restore_backup(str(backup_path), decrypt=True, password=None)

    assert result.success is False
    assert result.message == "Password required for decryption"


def test_restore_backup_decrypt_failure(tmp_path, monkeypatch) -> None:
    backup_path = tmp_path / "backup.db"
    make_backup(backup_path)
    monkeypatch.setattr(restore_service, "DATABASE_FILE", str(tmp_path / "db.sqlite"))

    def _decrypt_file(source, dest, password):
        return False

    monkeypatch.setattr(restore_service, "decrypt_file", _decrypt_file)

    service = RestoreService()
    result = service.restore_backup(str(backup_path), decrypt=True, password="secret")

    assert result.success is False
    assert result.message == "Decryption failed"


def test_restore_backup_decrypt_success_cleans_temp(tmp_path, monkeypatch) -> None:
    backup_path = tmp_path / "backup.db"
    make_backup(backup_path)
    db_path = tmp_path / "db.sqlite"
    monkeypatch.setattr(restore_service, "DATABASE_FILE", str(db_path))

    def _decrypt_file(source, dest, password):
        make_backup(dest)
        return True

    monkeypatch.setattr(restore_service, "decrypt_file", _decrypt_file)

    service = RestoreService()
    result = service.restore_backup(str(backup_path), decrypt=True, password="secret")

    assert result.success is True
    assert db_path.exists()


def test_restore_backup_copy_failure(tmp_path, monkeypatch) -> None:
    backup_path = tmp_path / "backup.db"
    make_backup(backup_path)
    monkeypatch.setattr(restore_service, "DATABASE_FILE", str(tmp_path / "db.sqlite"))

    def _copy(source, dest):
        raise OSError("fail")

    monkeypatch.setattr(restore_service, "copy_database", _copy)

    service = RestoreService()
    result = service.restore_backup(str(backup_path))

    assert result.success is False


def test_restore_from_cloud_without_adapter() -> None:
    service = RestoreService()
    result = service.restore_from_cloud("file", "dest.db")

    assert result.success is False
    assert result.message == "Cloud adapter not configured"


def test_restore_from_cloud_download_failure(tmp_path) -> None:
    class _StubAdapter:
        def download_file(self, file_id, local_path):
            return False

    service = RestoreService(_StubAdapter())
    result = service.restore_from_cloud("file", str(tmp_path / "dest.db"))

    assert result.success is False
    assert result.message == "Cloud download failed"


def test_restore_from_cloud_download_success(tmp_path, monkeypatch) -> None:
    backup_path = tmp_path / "downloaded.db"
    db_path = tmp_path / "db.sqlite"
    monkeypatch.setattr(restore_service, "DATABASE_FILE", str(db_path))

    class _StubAdapter:
        def download_file(self, file_id, local_path):
            make_backup(local_path)
            return True

    service = RestoreService(_StubAdapter())
    result = service.restore_from_cloud("file", str(backup_path))

    assert result.success is True
    assert db_path.exists()


def test_restore_from_file_delegates(tmp_path, monkeypatch) -> None:
    backup_path = tmp_path / "backup.db"
    make_backup(backup_path)
    monkeypatch.setattr(restore_service, "DATABASE_FILE", str(tmp_path / "db.sqlite"))

    service = RestoreService()
    result = service.restore_from_file(str(backup_path))

    assert result.success is True
