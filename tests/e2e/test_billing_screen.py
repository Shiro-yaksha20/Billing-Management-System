"""The screens, driven the way a person at the till would."""

from __future__ import annotations

from decimal import Decimal

import pytest
from PyQt6.QtWidgets import QMessageBox

from app.infrastructure import database as infra_db
from app.models import Service, Staff
from app.repositories import (
    BillRepository,
    CustomerRepository,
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
from app.ui import billing_view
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
        billing_service=BillingService(bills, customers, staff, settings),
        customer_service=CustomerService(customers, bills),
        staff_service=StaffService(staff),
        service_catalog=ServiceCatalog(ServiceRepository(factory)),
        report_service=ReportService(bills, settings),
        settings_service=settings,
        notification_service=NotificationService(settings),
        backup_service=BackupService(),
        restore_service=RestoreService(),
    )
    qtbot.addWidget(main)
    main.open_billing_window()
    return main


def _add(view, name) -> None:
    view.service_combo.setCurrentIndex(view.service_combo.findText(name, billing_view.Qt.MatchFlag.MatchContains))
    view.add_service_to_bill()


def _find(view, text) -> None:
    view.customer_search_input.setText(text)
    view.search_customer()


def test_going_to_another_page_keeps_the_open_bill(window) -> None:
    view = window._billing_view
    _add(view, "Rica")
    view.staff_combo.setCurrentText("Second")
    view.tax_input.setText("5")
    window.open_customers_window()
    window.open_billing_window()

    assert view.staff_combo.currentText() == "Second"
    assert view.tax_input.text() == "5"


def test_variants_can_be_told_apart_on_the_bill(window) -> None:
    view = window._billing_view
    _add(view, "Rica")
    _add(view, "Honey")

    assert {view.services_table.item(r, 0).text() for r in range(2)} == {"Wax (Rica)", "Wax (Honey)"}


def test_changing_discount_type_updates_the_total(window) -> None:
    view = window._billing_view
    _add(view, "Rica")
    view.discount_input.setText("50")
    view.discount_type_combo.setCurrentIndex(1)

    assert "40.00" in view.total_label.text()


def test_failed_search_clears_the_previous_customer(window) -> None:
    view = window._billing_view
    _find(view, "Test")
    assert "Test Customer" in view.customer_name_label.text()
    _find(view, "nobody")

    assert view.selected_customer is None
    assert "Test Customer" not in view.customer_name_label.text()


@pytest.mark.parametrize("typed", [".", "-", "1e400", "1,5", "NaN"])
def test_unreadable_discount_is_reported(window, shown, typed) -> None:
    view = window._billing_view
    _find(view, "Test")
    _add(view, "Rica")
    view.discount_input.setValidator(None)
    view.discount_input.setText(typed)
    view.save_bill()

    assert len(window._billing_service.get_bills()) == 1
    assert any("discount" in message.lower() for message in shown)


def test_editing_quantity_in_a_sorted_table(window) -> None:
    view = window._billing_view
    _add(view, "Rica")
    _add(view, "Honey")
    view.services_table.sortItems(1)
    row = next(r for r in range(2) if "Rica" in view.services_table.item(r, 0).text())
    view.services_table.item(row, 1).setText("3")

    lines = {
        view.services_table.item(r, 0).text(): view.services_table.item(r, 3).text() for r in range(2)
    }
    assert lines == {"Wax (Rica)": "240.00", "Wax (Honey)": "9.00"}
    assert "249.00" in view.total_label.text()


def test_sending_error_does_not_break_the_app(window, monkeypatch, shown) -> None:
    view = window._billing_view
    _find(view, "Test")
    _add(view, "Rica")
    monkeypatch.setattr(view._billing_service, "generate_receipt", lambda bill_id: 1 / 0)
    view.save_bill_and_send()

    newest = window._billing_service.get_bills()[0]
    assert newest.whatsapp_status == "Failed"
    assert view.selected_customer is None


def test_new_customer_is_selected_right_away(window, monkeypatch) -> None:
    view = window._billing_view

    class _Dialog:
        def __init__(self, service, parent=None, **kwargs):
            self.saved_customer = service.create_customer("Test Second", "9000000001", None)

        def exec(self):
            return True

    monkeypatch.setattr(billing_view, "CustomerDialog", _Dialog)
    view.create_new_customer()

    assert view.selected_customer.name == "Test Second"


def test_history_never_acts_on_a_bill_that_left_the_list(window) -> None:
    history = window._bill_history_view
    window.open_bill_history_window()
    history._bills_table.selectRow(0)
    assert history._selected_bill
    history._bill_number_input.setText("no such bill")
    history._load_bills()

    assert history._selected_bill is None


def test_mark_paid_and_cancel_from_history(window) -> None:
    history = window._bill_history_view
    window._billing_service._bill_repo.update_payment_status(1, "Pending")
    window.open_bill_history_window()
    history._bills_table.selectRow(0)
    history._mark_paid_button.click()
    assert window._billing_service.get_bills()[0].payment_status == "Paid"

    history._bills_table.selectRow(0)
    history._cancel_button.click()
    assert window._billing_service.get_bills()[0].payment_status == "Cancelled"


def test_unexpected_error_is_shown_instead_of_closing_the_app(shown) -> None:
    import main as main_module

    try:
        raise RuntimeError("boom")
    except RuntimeError as exc:
        main_module.show_unexpected_error(type(exc), exc, exc.__traceback__)

    assert any("boom" in message for message in shown)


def test_screen_preview_and_saved_bill_show_the_same_total(window, monkeypatch) -> None:
    view = window._billing_view
    previews = []
    monkeypatch.setattr(
        billing_view, "generate_receipt_pdf", lambda receipt, **k: previews.append(receipt) or "x.pdf"
    )
    _find(view, "Test")
    _add(view, "Honey")
    view.discount_type_combo.setCurrentIndex(1)
    view.discount_input.setText("12.5")
    view.tax_input.setText("18")
    view.preview_bill()
    on_screen = view.total_label.text()
    view.save_bill()

    saved = window._billing_service.get_bills()[0].total
    assert saved == previews[0].total == Decimal("9.29")
    assert "9.29" in on_screen


def test_every_page_and_settings_save(window, shown) -> None:
    for row in range(window._nav_list.count()):
        window._nav_list.setCurrentRow(row)
    settings = window._settings_view
    settings.business_name_input.setText("Salon")
    settings.business_phone_input.setText("(044) 2345-6789")
    settings.currency_symbol_input.setText("$")
    settings.save_settings()
    window.open_billing_window()

    assert shown[-1].startswith("Your settings have been saved")
    assert window._billing_view.total_label.text().startswith("$")


def test_bills_are_still_there_after_a_restart(tmp_path) -> None:
    """Start the real program twice against one data folder."""
    import os
    import sqlite3
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    script = (
        "import main; from PyQt6.QtWidgets import QApplication; app = QApplication([]);"
        "w = main.build_window(); c = w._customer_service;"
        "print(len(c.search_customers(''))); c.create_customer('Asha', '9876543210', None)"
    )
    env = {**os.environ, "BILLING_DATA_DIR": str(tmp_path), "QT_QPA_PLATFORM": "offscreen"}
    counts = [
        subprocess.run([sys.executable, "-c", script], cwd=root, env=env, capture_output=True, text=True, check=True)
        .stdout.strip()
        for _ in range(2)
    ]

    assert counts == ["0", "1"]
    connection = sqlite3.connect(tmp_path / "billing.db")
    assert connection.execute("SELECT COUNT(*) FROM customer").fetchone()[0] == 2
    connection.close()
    assert len(list((tmp_path / "backups").glob("*_startup.db"))) == 1
