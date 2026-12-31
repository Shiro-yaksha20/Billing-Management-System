from __future__ import annotations

import sys

from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication, QMessageBox

from app.infrastructure.database import db_session, init_db, upgrade_db
from app.infrastructure.logging import logger
from app.migrate_bill_status_sync import migrate as migrate_bill_status_sync
from app.migrate_service_schema import migrate_service_table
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
from app.ui.theme import apply_theme


def show_unexpected_error(kind, error, trace) -> None:
    """Log and show an error. Without this, PyQt closes the app without a word."""
    logger.critical("Unexpected error", exc_info=(kind, error, trace))
    QMessageBox.critical(
        None,
        "Something Went Wrong",
        f"{kind.__name__}: {error}\n\nYour saved bills are safe. "
        "Settings > Advanced > View Logs has the details.",
    )


def build_window() -> MainWindow:
    """Open the database and build the main window."""
    backup_service = BackupService()
    try:
        backup_service.create_backup(reason="startup")
    except FileNotFoundError:
        logger.info("First start: no database to back up yet.")
    except Exception as error:
        logger.warning("Startup backup not created: %s", error)

    init_db()
    upgrade_db()
    migrate_service_table()
    migrate_bill_status_sync()

    bill_repo = BillRepository(db_session)
    customer_repo = CustomerRepository(db_session)
    staff_repo = StaffRepository(db_session)
    settings_service = SettingsService(SettingsRepository(db_session))
    return MainWindow(
        billing_service=BillingService(
            bill_repo, customer_repo, staff_repo, settings_service, PackageRepository(db_session)
        ),
        customer_service=CustomerService(customer_repo, bill_repo),
        staff_service=StaffService(staff_repo),
        service_catalog=ServiceCatalog(ServiceRepository(db_session)),
        report_service=ReportService(
            bill_repo, settings_service, DayClosingRepository(db_session)
        ),
        settings_service=settings_service,
        notification_service=NotificationService(settings_service),
        backup_service=backup_service,
        restore_service=RestoreService(),
    )


def main() -> None:
    """Run the application."""
    logger.info("Application starting...")
    app = QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 10))
    apply_theme(app)
    sys.excepthook = show_unexpected_error

    try:
        window = build_window()
    except Exception as error:
        show_unexpected_error(type(error), error, error.__traceback__)
        sys.exit(1)
    window.show()
    logger.info("Window open.")
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
