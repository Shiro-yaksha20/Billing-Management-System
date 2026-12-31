"""UPI code, prepaid visits, reports, day closing and call-backs on screen."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from PyQt6.QtWidgets import QApplication, QMessageBox

from app.infrastructure import database as infra_db
from app.models import Bill, Customer, Service, Staff
from app.ui import billing_view, reports_view, settings_view
from app.ui.dialogs.service_dialog import ServiceDialog
from app.ui.dialogs.staff_dialog import StaffDialog
from app.ui.theme import STYLESHEET


@pytest.fixture
def prepaid(window):
    """The till, for a customer with five prepaid haircuts."""
    with infra_db.db_session() as db:
        db.add(Customer(name="Other", phone="5550001111"))
        db.add(
            Service(
                name="5 Haircuts", display_name="5 Haircuts", price=Decimal("200"), active=True,
                package_visits=5, package_service_id=1,
            )
        )
    view = window._billing_view
    view.load_services()
    _find(view, "Test")
    _add(view, "5 Haircuts")
    view.save_bill()
    return view


def _add(view, name) -> None:
    view.service_combo.setCurrentIndex(view.service_combo.findText(name, billing_view.Qt.MatchFlag.MatchStartsWith))
    view.add_service_to_bill()


def _find(view, text) -> None:
    view.customer_search_input.setText(text)
    view.search_customer()


def _line(view, row=0) -> tuple[str, str]:
    return view.services_table.item(row, 0).text(), view.services_table.item(row, 3).text()


def test_upi_code_follows_the_total(window) -> None:
    view = window._billing_view
    window._settings_service.set_setting("upi_id", "salon@okbank")
    window.open_customers_window()
    window.open_billing_window()
    _add(view, "Wax (Rica)")
    assert not view.upi_code.isVisibleTo(view)  # cash

    view.payment_method_combo.setCurrentText("UPI")
    assert view.upi_code.isVisibleTo(view) and "am=80.00" in view.upi_code.link
    view.discount_input.setText("30")
    assert "am=50.00" in view.upi_code.link
    view.discount_input.setText("80")
    assert not view.upi_code.isVisibleTo(view)  # nothing to pay


def test_no_upi_code_without_an_upi_id(window) -> None:
    view = window._billing_view
    _add(view, "Wax (Rica)")
    view.payment_method_combo.setCurrentText("UPI")
    assert not view.upi_code.isVisibleTo(view)


def test_prepaid_visit_is_offered_and_used(window, prepaid) -> None:
    _find(prepaid, "Test")
    assert "5 Haircuts: 5 visits left" in prepaid.packages_label.text()
    _add(prepaid, "Haircut")

    assert _line(prepaid) == ("Haircut (prepaid visit)", "0.00")
    prepaid.save_bill()
    assert window._billing_service.open_packages(1)[0].visits_left == 4


def test_saying_no_keeps_the_normal_price(prepaid, monkeypatch) -> None:
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    _find(prepaid, "Test")
    _add(prepaid, "Haircut")
    assert _line(prepaid) == ("Haircut", "50.00")


def test_prepaid_visit_is_offered_when_the_customer_comes_last(prepaid) -> None:
    _add(prepaid, "Haircut")
    assert _line(prepaid)[1] == "50.00"
    _find(prepaid, "Test")
    assert _line(prepaid) == ("Haircut (prepaid visit)", "0.00")


def test_another_customer_does_not_get_the_prepaid_price(prepaid) -> None:
    _find(prepaid, "Test")
    _add(prepaid, "Haircut")
    _find(prepaid, "Other")

    assert _line(prepaid) == ("Haircut", "50.00")
    assert "50.00" in prepaid.total_label.text()
    assert not prepaid.packages_label.isVisibleTo(prepaid)


def test_more_visits_than_left_are_refused(window, prepaid, shown) -> None:
    _find(prepaid, "Test")
    _add(prepaid, "Haircut")
    prepaid.services_table.item(0, 1).setText("6")
    before = len(window._billing_service.get_bills())
    prepaid.save_bill()

    assert len(window._billing_service.get_bills()) == before
    assert "only 5 visits left" in shown[-1]


def test_preview_marks_the_prepaid_visit(prepaid, monkeypatch) -> None:
    previews = []
    monkeypatch.setattr(
        billing_view, "generate_receipt_pdf", lambda receipt, **k: previews.append(receipt) or "x.pdf"
    )
    _find(prepaid, "Test")
    _add(prepaid, "Haircut")
    prepaid.preview_bill()
    item = previews[0].items[0]
    assert (item.display_name, item.prepaid, item.line_total) == ("Haircut", True, 0)


def test_package_in_use_cannot_be_cancelled_from_history(window, prepaid, shown) -> None:
    _find(prepaid, "Test")
    _add(prepaid, "Haircut")
    prepaid.save_bill()
    window.open_bill_history_window()
    history = window._bill_history_view
    for row in range(history._bills_table.rowCount()):
        if "200" in history._bills_table.item(row, 3).text():
            history._bills_table.selectRow(row)
    history._cancel_button.click()

    assert "Cancel those bills first" in shown[-1]


def test_leaving_the_payment_question_changes_nothing(window, monkeypatch) -> None:
    from app.ui import bill_history_view

    monkeypatch.setattr(bill_history_view.QInputDialog, "getItem", lambda *a, **k: ("Cash", False))
    window._billing_service._bill_repo.update_payment_status(1, "Pending")
    window.open_bill_history_window()
    window._bill_history_view._bills_table.selectRow(0)
    window._bill_history_view._mark_paid_button.click()
    assert window._billing_service.get_bills()[0].payment_status == "Pending"


def test_staff_dialog_keeps_the_commission(window, qtbot, shown) -> None:
    dialog = StaffDialog(window._staff_service, staff_id=1)
    qtbot.addWidget(dialog)
    dialog.commission_input.setText("12.5")
    dialog.save_staff()
    again = StaffDialog(window._staff_service, staff_id=1)
    qtbot.addWidget(again)
    assert again.commission_input.text() == "12.5"

    again.commission_input.setValidator(None)
    again.commission_input.setText("150")
    again.save_staff()
    assert "0 to 100" in shown[-1]


def test_service_dialog_makes_a_package(window, qtbot) -> None:
    dialog = ServiceDialog(window._service_catalog)
    qtbot.addWidget(dialog)
    dialog.name_input.setText("10 Haircuts")
    dialog.price_input.setText("400")
    dialog.sac_code_input.setText("999721")
    dialog.package_visits_input.setText("10")
    dialog.package_service_combo.setCurrentIndex(dialog.package_service_combo.findText("Haircut"))
    dialog.package_days_input.setText("180")
    dialog.save_service()

    made = window._service_catalog.list_all()[-1]
    assert (made.package_visits, made.package_service_id, made.package_days) == (10, 1, 180)
    again = ServiceDialog(window._service_catalog, service_id=made.id)
    qtbot.addWidget(again)
    again.save_service()
    assert window._service_catalog.list_all()[-1] == made


@pytest.mark.parametrize(
    "field,wrong,right,key",
    [
        ("upi_id_input", "salon", "salon@okbank", "upi_id"),
        ("default_sac_code_input", "12", "999721", "default_sac_code"),
    ],
)
def test_settings_check_the_new_fields(window, shown, field, wrong, right, key) -> None:
    settings = window._settings_view
    settings.business_name_input.setText("Salon")
    getattr(settings, field).setText(wrong)
    assert not settings.save_general_settings()
    getattr(settings, field).setText(right)
    assert settings.save_general_settings()
    assert window._settings_service.get_setting(key) == right


def test_reports_show_the_chosen_period(window) -> None:
    with infra_db.db_session() as db:
        db.get(Staff, 1).commission_percent = Decimal("10")
    window.open_reports_window()
    reports = window._reports_view
    reports.period_combo.setCurrentText("Today")

    assert "50.00" in reports.cards["sales"].text()
    assert reports.sales_chart.values() == [50.0]
    assert reports.services_table.item(0, 0).text() == "Haircut"
    assert reports.staff_table.item(0, 3).text().endswith("5.00")

    reports.period_combo.setCurrentText("Last month")
    assert "0.00" in reports.cards["sales"].text()
    assert reports.services_table.rowCount() == 0


def test_every_period_starts_and_ends_right() -> None:
    day = date(2026, 3, 31)
    assert reports_view.period_dates("This week", day) == (date(2026, 3, 30), day)
    assert reports_view.period_dates("This month", day) == (date(2026, 3, 1), day)
    assert reports_view.period_dates("Last month", day) == (date(2026, 2, 1), date(2026, 2, 28))
    assert reports_view.period_dates("This year", day) == (date(2026, 1, 1), day)
    assert reports_view.period_dates("Last month", date(2026, 1, 5)) == (date(2025, 12, 1), date(2025, 12, 31))


def test_chosen_dates_can_be_typed(window) -> None:
    window.open_reports_window()
    reports = window._reports_view
    reports.period_combo.setCurrentText("Chosen dates")
    reports.start_date.setDate(date.today() - timedelta(days=40))
    assert len(reports.sales_chart.values()) in (2, 3)
    reports.start_date.setDate(date.today() + timedelta(days=5))  # after the last day: read as a range
    assert reports.sales_chart.values() == [50.0] + [0.0] * 5


def test_day_closing_on_screen(window, shown) -> None:
    window.open_reports_window()
    reports = window._reports_view
    reports.opening_input.setText("100")
    reports.counted_input.setText("130")
    assert "150.00" in reports.expected_label.text()
    assert "Short by" in reports.difference_label.text() and "20.00" in reports.difference_label.text()
    reports.save_closing_button.click()

    assert reports.closings_table.rowCount() == 1
    reports.closing_date.setDate(date.today() - timedelta(days=1))
    assert reports.counted_input.text() == ""
    reports.closing_date.setDate(date.today())
    assert reports.counted_input.text() == "130.00"


def test_empty_count_is_not_saved(window, shown) -> None:
    window.open_reports_window()
    window._reports_view.save_closing_button.click()
    assert window._reports_view.closings_table.rowCount() == 0
    assert "count" in shown[-1].lower()


def test_call_back_opens_whatsapp(window, shown, monkeypatch) -> None:
    with infra_db.db_session() as db:
        db.get(Customer, 1).last_visit_at = datetime.now() - timedelta(days=70)
    opened = []
    monkeypatch.setattr(
        reports_view.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True
    )
    window.open_reports_window()
    reports = window._reports_view
    reports.message_button.click()
    assert "select" in shown[-1].lower()
    reports.away_table.selectRow(0)
    assert reports.away_table.item(0, 3).text() == "70"
    reports.message_button.click()
    assert opened[0].startswith("https://wa.me/911234567890?text=")

    reports.away_days.setValue(90)
    assert reports.away_table.rowCount() == 0


def test_report_is_saved_as_excel(window, shown, monkeypatch, tmp_path) -> None:
    path = tmp_path / "r.xlsx"
    monkeypatch.setattr(reports_view.QFileDialog, "getSaveFileName", lambda *a, **k: (str(path), ""))
    window.open_reports_window()
    window._reports_view.export_button.click()
    assert path.exists() and str(path) in shown[-1]


def test_an_older_backup_works_right_after_import(window, shown, monkeypatch) -> None:
    """Bringing in a 3.1.0 backup must not leave the app without the new columns."""

    class _Restored:
        success, message = True, ""

    def restore(_path):
        with infra_db.engine.begin() as connection:
            connection.exec_driver_sql("ALTER TABLE bill DROP COLUMN paid_at")
            connection.exec_driver_sql("DROP TABLE day_closing")
        return _Restored()

    monkeypatch.setattr(settings_view.QFileDialog, "getOpenFileName", lambda *a, **k: ("old.db", ""))
    monkeypatch.setattr(window._restore_service, "restore_from_file", restore)
    window._settings_view._on_restore_clicked()

    assert len(window._billing_service.get_bills()) == 1
    assert window._report_service.get_closing(date.today()) is None


def test_bills_of_old_versions_still_count(window) -> None:
    with infra_db.db_session() as db:
        assert db.get(Bill, 1).paid_at is None
    assert window._report_service.day_takings(date.today()) == {"Cash": Decimal("50.00")}


def test_best_services_start_with_the_most_money(window) -> None:
    with infra_db.db_session() as db:
        db.get(Service, 2).display_name = "A cheap one"
    window._billing_view.load_services()
    _find(window._billing_view, "Test")
    _add(window._billing_view, "Wax (Honey)")
    _add(window._billing_view, "A cheap one")
    window._billing_view.save_bill()
    window.open_reports_window()
    table = window._reports_view.services_table
    assert [table.item(row, 0).text() for row in range(3)] == ["A cheap one", "Haircut", "Wax (Honey)"]
    table.sortItems(0, billing_view.Qt.SortOrder.DescendingOrder)
    window._reports_view.refresh()
    assert table.item(0, 0).text() == "Wax (Honey)"  # a column the user sorted by stays sorted


def test_sales_never_scroll_sideways(window, qtbot) -> None:
    with infra_db.db_session() as db:
        db.get(Bill, 1).total = Decimal("1234567.89")
    window.setStyleSheet(STYLESHEET)
    window.resize(800, 600)
    window.show()
    window.open_reports_window()
    qtbot.waitExposed(window)
    QApplication.processEvents()
    assert window._reports_view.tabs.widget(0).horizontalScrollBar().maximum() == 0


def test_money_below_zero_has_the_minus_in_front() -> None:
    from app.ui.helpers import format_money

    assert format_money(Decimal("-50")) == "-\u20b950.00"
