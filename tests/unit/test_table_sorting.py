"""Sortable tables must keep each row's cells together when refilled."""

import os
from decimal import Decimal

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

QtWidgets = pytest.importorskip("PyQt6.QtWidgets")

from PyQt6.QtCore import Qt  # noqa: E402

from app.ui.helpers import MoneyItem, sorting_paused  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _rows(table):
    return {tuple(table.item(r, c).text() for c in range(2)) for r in range(table.rowCount())}


def test_refilling_a_sorted_table_keeps_rows_together(qapp):
    table = QtWidgets.QTableWidget(0, 2)
    table.setSortingEnabled(True)
    table.sortItems(0, Qt.SortOrder.AscendingOrder)
    bills = [("INV-3", "Asha"), ("INV-1", "Ravi"), ("INV-2", "Meena")]
    for _ in range(2):
        with sorting_paused(table):
            table.setRowCount(len(bills))
            for row, bill in enumerate(bills):
                for column, text in enumerate(bill):
                    table.setItem(row, column, QtWidgets.QTableWidgetItem(text))
    assert _rows(table) == set(bills)
    assert table.isSortingEnabled()


def test_money_sorts_by_value(qapp):
    assert MoneyItem(Decimal("900")) < MoneyItem(Decimal("15163"))
