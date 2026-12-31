"""The main window on a small test shop."""

from __future__ import annotations

from decimal import Decimal

import pytest
from PyQt6.QtWidgets import QMessageBox

from app.infrastructure import database as infra_db
from app.models import Service, Staff
from app.repositories import (
    BillRepository,
    CustomerRepository,
    DayClosingRepository,
    PackageRepository,
    ServiceRepository,
    SettingsRepository,
    StaffRepository,
)
from app.services import (
    BackupService,
    BillingService,
    CustomerService,
    NotificationService,
    ReportService,
    ServiceCatalog,
    SettingsService,
    StaffService,
)
from app.services.restore_service import RestoreService
from app.ui.main_window import MainWindow


@pytest.fixture
def shown(monkeypatch) -> list[str]:
    messages: list[str] = []
    for kind in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, kind, lambda *a, **k: messages.append(a[2]))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    return messages


@pytest.fixture
def window(qtbot, sample_bill, receipts_dir, shown) -> MainWindow:
    with infra_db.db_session() as db:
        db.add_all(
            [
                Staff(name="Second", active=True),
                Service(name="Wax", variant="Rica", display_name="Wax (Rica)", price=Decimal("80"), active=True),
                Service(name="Wax", variant="Honey", display_name="Wax (Honey)", price=Decimal("9"), active=True),
            ]
        )
    factory = infra_db.db_session
    bills, customers = BillRepository(factory), CustomerRepository(factory)
    staff, settings = StaffRepository(factory), SettingsService(SettingsRepository(factory))
    main = MainWindow(
        billing_service=BillingService(
            bills, customers, staff, settings, PackageRepository(factory)
        ),
        customer_service=CustomerService(customers, bills),
        staff_service=StaffService(staff),
        service_catalog=ServiceCatalog(ServiceRepository(factory)),
        report_service=ReportService(bills, settings, DayClosingRepository(factory)),
        settings_service=settings,
        notification_service=NotificationService(settings),
        backup_service=BackupService(),
        restore_service=RestoreService(),
    )
    qtbot.addWidget(main)
    main.open_billing_window()
    return main
