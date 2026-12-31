"""Small things that make the screens easy to read: labels, columns, dates and what is still missing."""

from __future__ import annotations

from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QFont, QFontDatabase
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDateEdit,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from app.ui.helpers import DateItem
from app.ui.theme import STYLESHEET

RIGHT = Qt.AlignmentFlag.AlignRight


@pytest.fixture
def styled(window, qtbot):
    # Test machines may have no fonts, and would measure empty boxes. This one is wider than Segoe UI.
    fonts = Path(__file__).resolve().parents[2] / "app" / "assets"
    for name in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"):
        assert QFontDatabase.addApplicationFont(str(fonts / name)) != -1
    window.setFont(QFont("DejaVu Sans", 10))
    window.setStyleSheet(STYLESHEET)
    window.resize(1024, 768)
    window.show()
    QApplication.processEvents()
    return window


def _middle(widget) -> int:
    return widget.mapToGlobal(QPoint(0, widget.height() // 2)).y()


@pytest.mark.parametrize("page", [1, 5, 6])
def test_labels_stand_level_with_their_fields(styled, page) -> None:
    styled._nav_list.setCurrentRow(page)
    QApplication.processEvents()
    pairs = [
        (label, label.buddy())
        for label in styled.findChildren(QLabel)
        if label.isVisible() and isinstance(label.buddy(), (QLineEdit, QComboBox, QDateEdit))
    ]
    assert pairs
    for label, field in pairs:
        assert abs(_middle(label) - _middle(field)) <= 1, label.text()


def test_numbers_and_their_headings_are_on_the_same_side(styled) -> None:
    numbers = {
        "Qty", "Price", "Total", "Commission", "Duration (min)", "Sales", "Bills", "Amount",
        "Expected", "Counted", "Difference", "Days ago", "Times sold", "Before discount and tax",
        "Paid bills", "Sales before tax",
    }
    for table in styled.findChildren(QTableWidget):
        for column in range(table.columnCount()):
            heading = table.horizontalHeaderItem(column)
            side = Qt.AlignmentFlag(heading.textAlignment()) or table.horizontalHeader().defaultAlignment()
            assert bool(side & RIGHT) == (heading.text() in numbers), heading.text()
            for row in range(table.rowCount()):
                item = table.item(row, column)
                if item and item.text():
                    assert bool(Qt.AlignmentFlag(item.textAlignment()) & RIGHT) == bool(side & RIGHT)


def test_prices_on_a_new_bill_line_up_on_the_right(styled) -> None:
    view = styled._billing_view
    view.add_service_to_bill()
    for column in (1, 2, 3):
        assert Qt.AlignmentFlag(view.services_table.item(0, column).textAlignment()) & RIGHT


def test_a_large_discount_can_be_read(styled) -> None:
    field: QLineEdit = styled._billing_view.discount_input
    assert field.width() - 24 >= field.fontMetrics().horizontalAdvance("12500.00")


def test_new_bill_says_what_is_missing(styled) -> None:
    view = styled._billing_view
    assert view.missing_label.text() == "Still needed: customer, service"
    view.add_service_to_bill()
    assert view.missing_label.text() == "Still needed: customer"
    view.customer_search_input.setText("Test")
    view.search_customer()
    assert view.missing_label.text() == "Ready to save"


def test_dates_are_written_out_and_sort_by_day(styled) -> None:
    from datetime import datetime

    styled._nav_list.setCurrentRow(0)
    shown = styled._recent_table.item(0, 2)
    assert isinstance(shown, DateItem)
    assert datetime.strptime(shown.text(), "%d %b %Y")
    assert DateItem(datetime(2026, 1, 31)) < DateItem(datetime(2026, 2, 1))
    assert DateItem(None).text() == "" and DateItem(None) < DateItem(datetime(2026, 2, 1))
    assert not DateItem(datetime(2026, 2, 1)) < QTableWidgetItem("")


def test_salon_name_is_on_the_window_and_follows_the_settings(styled) -> None:
    styled._settings_service.set_setting("business_name", "Example & Sons")
    styled._nav_list.setCurrentRow(0)
    label = styled.findChild(QLabel, "nav_name")
    assert label.text() == "Example & Sons"
    assert label.textFormat() == Qt.TextFormat.PlainText


def test_service_prices_in_settings_sort_as_numbers(styled) -> None:
    table = styled._settings_view.services_table
    table.sortItems(2, Qt.SortOrder.AscendingOrder)
    prices = [float(table.item(row, 2).text().lstrip("\u20b9").replace(",", "")) for row in range(table.rowCount())]
    assert len(prices) >= 3 and prices == sorted(prices)


def test_service_search_keeps_room_for_words_in_a_small_window(styled) -> None:
    field = styled._billing_view.service_search_input
    assert field.width() - 24 >= field.fontMetrics().horizontalAdvance("Search")


@pytest.mark.parametrize("page", range(7))
def test_no_button_is_cut_off_in_a_small_window(styled, page) -> None:
    styled._nav_list.setCurrentRow(page)
    QApplication.processEvents()
    for button in styled.findChildren(QPushButton):
        if button.isVisible():
            assert button.width() >= button.sizeHint().width(), button.text()
