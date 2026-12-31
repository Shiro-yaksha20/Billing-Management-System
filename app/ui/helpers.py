"""Shared UI helper functions for common interactions."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from PyQt6.QtCore import QLocale, Qt
from PyQt6.QtGui import QColor, QDoubleValidator
from PyQt6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .theme import COLORS

if TYPE_CHECKING:
    from ..dto.bill_dto import BillData
    from ..services.billing_service import BillingService
    from ..services.notification_service import NotificationService


def format_money(amount: Decimal, currency: str = "\u20B9") -> str:
    """Format a monetary value with a currency symbol."""
    return f"{'-' if amount < 0 else ''}{currency}{abs(amount):,.2f}"


def add_stat_card(row: QHBoxLayout, title: str, value: str) -> QLabel:
    """Add a card with one figure to a row, and return the figure's label."""
    card = QFrame()
    card.setObjectName("stat_card")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(16, 12, 16, 12)
    label = QLabel(title)
    label.setObjectName("stat_label")
    value_label = QLabel(value)
    value_label.setObjectName("stat_value")
    layout.addWidget(label)
    layout.addWidget(value_label)
    row.addWidget(card, 1)
    return value_label


def plain_number_validator(top: float, parent: QWidget) -> QDoubleValidator:
    """Accept 12.50 on every computer, whatever its decimal sign, and refuse 1e5."""
    validator = QDoubleValidator(0.0, top, 2, parent)
    validator.setNotation(QDoubleValidator.Notation.StandardNotation)
    validator.setLocale(QLocale.c())
    return validator


@contextmanager
def sorting_paused(table: QTableWidget) -> Iterator[None]:
    """Fill a sortable table safely: Qt moves rows mid-fill if sorting stays on."""
    was_enabled = table.isSortingEnabled()
    table.setSortingEnabled(False)
    try:
        yield
    finally:
        table.setSortingEnabled(was_enabled)


class MoneyItem(QTableWidgetItem):
    """Right-aligned amount that sorts by value, not by its text."""

    def __init__(self, amount: Decimal, currency: str = "\u20B9") -> None:
        super().__init__(format_money(amount, currency))
        self.amount = amount
        self.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def __lt__(self, other: QTableWidgetItem) -> bool:
        return self.amount < other.amount if isinstance(other, MoneyItem) else super().__lt__(other)


def number_item(value: int) -> QTableWidgetItem:
    """A right-aligned whole number."""
    item = QTableWidgetItem()
    item.setData(Qt.ItemDataRole.DisplayRole, value)  # sorts as a number
    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return item


class DateItem(QTableWidgetItem):
    """A day such as 31 Dec 2026 that sorts by date, not by its text."""

    def __init__(self, moment: datetime | None) -> None:
        super().__init__(f"{moment:%d %b %Y}" if moment else "")
        self.day = f"{moment:%Y-%m-%d}" if moment else ""

    def __lt__(self, other: QTableWidgetItem) -> bool:
        return self.day < other.day if isinstance(other, DateItem) else super().__lt__(other)


def status_item(status: str) -> QTableWidgetItem:
    """A payment status; one that still needs attention, or no longer counts, stands out."""
    item = QTableWidgetItem(status)
    color = {"Pending": "accent", "Cancelled": "danger"}.get(status)
    if color:
        item.setForeground(QColor(COLORS[color]))
        font = item.font()
        font.setBold(True)
        item.setFont(font)
    return item


def numbers_right(table: QTableWidget, *columns: int) -> None:
    """Put the headings of number columns above their numbers."""
    for column in columns:
        table.horizontalHeaderItem(column).setTextAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )


def level_labels(root: QWidget) -> None:
    """Center each form label on its one-line field; Qt leaves it a few pixels high."""
    for label in root.findChildren(QLabel):
        field = label.buddy()
        if isinstance(field, (QLineEdit, QComboBox, QDateEdit)) or (field and field.objectName() == "bill_total"):
            label.setMinimumHeight(34)


def open_pdf(pdf_path: str | None, parent: QWidget, title: str = "Receipt") -> None:
    """Open a PDF path if present, otherwise show a warning message."""
    if not pdf_path or not os.path.exists(pdf_path):
        QMessageBox.warning(parent, "Not Found", "PDF receipt file not found.")
        return

    try:
        if sys.platform.startswith("win"):
            os.startfile(pdf_path)
        elif sys.platform == "darwin":
            subprocess.run(["open", pdf_path], check=True)
        else:
            subprocess.run(["xdg-open", pdf_path], check=True)
    except (OSError, subprocess.SubprocessError):
        QMessageBox.information(parent, title, f"Receipt saved at:\n{pdf_path}")


def confirm_action(parent: QWidget, title: str, message: str) -> bool:
    """Show a Yes/No confirmation dialog."""
    result = QMessageBox.question(
        parent,
        title,
        message,
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    return result == QMessageBox.StandardButton.Yes


def send_whatsapp_receipt(
    bill: BillData,
    billing_service: BillingService,
    notification_service: NotificationService,
    parent: QWidget,
    customer_phone: str | None = None,
    customer_name: str | None = None,
) -> bool:
    """Send receipt to WhatsApp after optional PDF generation and confirmation."""
    target_phone = customer_phone or bill.customer_phone
    target_name = customer_name or bill.customer_name or "Customer"

    if not target_phone:
        QMessageBox.warning(parent, "Missing Phone", "Customer phone number is missing.")
        return False

    if not confirm_action(parent, "Send WhatsApp", f"Send receipt to {target_phone}?"):
        return False

    pdf_path = bill.pdf_path
    if not pdf_path or not os.path.exists(pdf_path):
        pdf_path = billing_service.generate_receipt(bill.id)

    result = notification_service.send_whatsapp_receipt(
        phone_number=target_phone,
        customer_name=target_name,
        total=f"{bill.total:.2f}",
        attachment_path=pdf_path,
    )

    if result.success:
        billing_service.update_whatsapp_status(bill.id, "Sent")
        QMessageBox.information(parent, "Sent", "Receipt sent successfully.")
        return True

    billing_service.update_whatsapp_status(bill.id, "Failed", result.error_message)
    QMessageBox.warning(parent, "Failed", result.error_message or "Send failed.")
    return False
