"""Bills must survive closing the app, bad backups and bad import files."""

from __future__ import annotations

import sqlite3
import sys
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

import app.services.backup_service as backup_service
from app import constants
from app.infrastructure import database as infra_db
from app.models import Bill, Customer
from app.repositories.service_repository import ServiceRepository
from app.services.backup_service import BackupService
from app.services.restore_service import RestoreService
from app.services.service_catalog import ServiceCatalog


def _count(path, table="customer") -> int:
    connection = sqlite3.connect(path)
    try:
        return connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        connection.close()


def test_packaged_app_keeps_data_outside_its_temporary_folder(monkeypatch, tmp_path) -> None:
    """A one-file build runs from a folder that Windows deletes on exit."""
    monkeypatch.delenv("BILLING_DATA_DIR", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    assert constants.find_data_dir() == tmp_path / "SalonBillingSystem"


def test_running_from_source_keeps_using_the_project_folder(monkeypatch) -> None:
    monkeypatch.delenv("BILLING_DATA_DIR", raising=False)
    monkeypatch.delattr(sys, "frozen", raising=False)

    assert constants.find_data_dir() == constants.APP_DIR


def test_data_folder_can_be_set(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("BILLING_DATA_DIR", str(tmp_path / "data"))

    assert constants.find_data_dir() == tmp_path / "data"


def test_restore_refuses_a_file_that_is_not_a_backup(backup_paths, temp_db, sample_bill, tmp_path) -> None:
    junk = tmp_path / "holiday.db"
    junk.write_bytes(b"not a database at all")
    other = tmp_path / "other.db"
    connection = sqlite3.connect(other)
    connection.execute("CREATE TABLE songs (id INTEGER)")
    connection.commit()
    connection.close()

    for path in (junk, other):
        assert RestoreService().restore_from_file(str(path)).success is False
    assert _count(temp_db) == 1


def test_restore_keeps_a_copy_and_the_open_app_sees_the_old_data(backup_paths, temp_db, sample_bill) -> None:
    info = BackupService().create_backup(reason="manual")
    with infra_db.db_session() as db:
        db.add(Customer(name="Later", phone="9999999999"))

    result = RestoreService().restore_from_file(info.path)

    assert result.success
    with infra_db.db_session() as db:
        assert db.query(Customer).count() == 1
    kept = [b for b in BackupService().list_backups() if b.reason == "before_restore"]
    assert len(kept) == 1
    assert _count(kept[0].path) == 2


def test_startup_backups_do_not_push_out_manual_ones(backup_paths, sample_bill) -> None:
    service = BackupService()
    manual = service.create_backup(reason="manual")
    for _ in range(12):
        service.create_backup(reason="startup")

    backups = service.list_backups()
    assert Path(manual.path).exists()
    assert len([b for b in backups if b.reason == "startup"]) == 10


def test_backup_with_a_weak_password_leaves_no_plain_copy(backup_paths, sample_bill) -> None:
    with pytest.raises(ValueError):
        BackupService().create_backup(encrypt=True, password="weak")

    assert not list(backup_paths.glob("*"))


def test_failed_encryption_leaves_no_plain_copy(backup_paths, sample_bill, monkeypatch) -> None:
    monkeypatch.setattr(backup_service, "encrypt_file", lambda *a: False)
    with pytest.raises(RuntimeError):
        BackupService().create_backup(encrypt=True, password="Secret123!")

    assert not list(backup_paths.glob("*"))


def test_list_backups_before_the_first_backup(backup_paths) -> None:
    assert BackupService().list_backups() == []


def _catalog() -> ServiceCatalog:
    return ServiceCatalog(ServiceRepository(infra_db.db_session))


@pytest.mark.parametrize(
    "content",
    [
        b"name,cost\nHaircut,50\n",
        b"category,service_name,display_name,price\nHair,Haircut,Haircut,abc\n",
        b"category,service_name,display_name,price\n",
        b"",
    ],
)
def test_bad_import_file_changes_nothing(sample_bill, tmp_path, content) -> None:
    path = tmp_path / "services.csv"
    path.write_bytes(content)

    result = _catalog().import_from_csv(str(path), deactivate_existing=True)

    assert result["success"] is False
    assert result["errors"]
    assert [s.name for s in _catalog().list_active()] == ["Haircut"]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252"])
def test_import_reads_files_saved_by_excel(temp_db, tmp_path, encoding) -> None:
    path = tmp_path / "services.csv"
    path.write_text(
        'category,service_name,display_name,price\nHair,Coupé,Coupé,"1,200.50"\n', encoding=encoding
    )

    result = _catalog().import_from_csv(str(path), deactivate_existing=False)

    assert result["success"], result["errors"]
    service = _catalog().list_active()[0]
    assert (service.name, service.price) == ("Coupé", Decimal("1200.50"))


def test_free_service_survives_export(temp_db, tmp_path) -> None:
    catalog = _catalog()
    catalog.create_service("Consultation", None, Decimal("0"), None)
    path = tmp_path / "out.csv"
    assert catalog.export_to_csv(str(path), active_only=False)
    catalog.import_from_csv(str(path), deactivate_existing=False)

    assert catalog.list_all()[0].price == Decimal("0")


def test_very_old_database_gets_every_missing_column(temp_db) -> None:
    """Databases made before payment status existed must still open."""
    from app.repositories.bill_repository import BillRepository

    with infra_db.engine.begin() as connection:
        connection.exec_driver_sql("DROP INDEX ix_bill_payment_status")
        connection.exec_driver_sql("ALTER TABLE bill DROP COLUMN payment_status")
        connection.exec_driver_sql("ALTER TABLE bill DROP COLUMN transaction_id")

    infra_db.upgrade_db()

    assert list(BillRepository(infra_db.db_session).search()) == []


def test_unpaid_bills_from_earlier_days_stay_on_the_dashboard(sample_bill) -> None:
    from app.repositories.bill_repository import BillRepository

    with infra_db.db_session() as db:
        bill = db.query(Bill).one()
        bill.bill_datetime = datetime.now() - timedelta(days=3)
        bill.payment_status = bill.status = "Pending"
        total = bill.total

    stats = BillRepository(infra_db.db_session).get_daily_stats(datetime.now().date())

    assert (stats["pending_count"], stats["pending_total"]) == (1, total)
    assert stats["total_bills"] == 0


def test_cancelled_bill_is_not_counted(sample_bill) -> None:
    from app.repositories.bill_repository import BillRepository

    repo = BillRepository(infra_db.db_session)
    repo.update_payment_status(sample_bill, "Cancelled")
    stats = repo.get_daily_stats(datetime.now().date())

    assert (stats["total_bills"], stats["unique_customers"], stats["paid_total"]) == (0, 0, 0)


def test_changed_status_makes_a_new_receipt(sample_bill) -> None:
    from app.repositories.bill_repository import BillRepository

    repo = BillRepository(infra_db.db_session)
    repo.update_pdf_path(sample_bill, "old.pdf")
    repo.update_payment_status(sample_bill, "Paid")

    assert repo.get_by_id(sample_bill).pdf_path is None


def test_customer_found_however_the_number_is_typed(sample_bill) -> None:
    from app.repositories.customer_repository import CustomerRepository

    repo = CustomerRepository(infra_db.db_session)
    assert [c.name for c in repo.search("12345 67890")] == ["Test Customer"]
    assert [c.name for c in repo.search("123-456")] == ["Test Customer"]
    assert list(repo.search("---")) == []


