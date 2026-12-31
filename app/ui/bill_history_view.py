"""Bill history view for past bills."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime
from decimal import Decimal
from typing import Optional

from PyQt6.QtCore import QDate, Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QGridLayout,
    QGroupBox,
    QHeaderView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..dto.bill_dto import BillData
from ..exceptions.validation_errors import ValidationError
from ..services.billing_service import BillingService
from ..services.notification_service import NotificationService
from ..services.settings_service import SettingsService
from .helpers import (
    DateItem,
    MoneyItem,
    confirm_action,
    numbers_right,
    open_pdf,
    send_whatsapp_receipt,
    sorting_paused,
    status_item,
)


class BillHistoryView(QWidget):
    """View for displaying and managing bill history."""

    def __init__(
        self,
        billing_service: BillingService,
        notification_service: NotificationService,
        settings_service: SettingsService,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._billing_service = billing_service
        self._notification_service = notification_service
        self._settings_service = settings_service
        self._currency_symbol = self._settings_service.get_setting(
            "currency_symbol",
            "\u20B9",
        ) or "\u20B9"
        self._selected_bill: Optional[BillData] = None

        self.setWindowTitle("Bill History")
        self.setMinimumWidth(600)
        self.setMinimumHeight(600)

        self._setup_ui()
        self._connect_signals()
        self._load_bills()

    def refresh(self) -> None:
        self._load_bills()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)

        filter_group = QGroupBox("Find a bill")
        filter_layout = QGridLayout()

        self._bill_number_input = QLineEdit()
        self._customer_input = QLineEdit()

        date_layout = QHBoxLayout()
        self._date_filter_checkbox = QCheckBox("Use date range")
        self._from_date = QDateEdit()
        self._from_date.setCalendarPopup(True)
        self._to_date = QDateEdit()
        self._to_date.setCalendarPopup(True)
        self._from_date.setDisplayFormat("dd MMM yyyy")
        self._to_date.setDisplayFormat("dd MMM yyyy")
        today = QDate.currentDate()
        self._from_date.setDate(today.addDays(-30))
        self._to_date.setDate(today)
        date_layout.addWidget(self._date_filter_checkbox)
        date_layout.addWidget(QLabel("From"))
        date_layout.addWidget(self._from_date)
        date_layout.addWidget(QLabel("To"))
        date_layout.addWidget(self._to_date)
        date_layout.addStretch(1)

        self._payment_status_combo = QComboBox()
        self._payment_status_combo.addItem("All", None)
        self._payment_status_combo.addItem("Paid", "Paid")
        self._payment_status_combo.addItem("Pending", "Pending")
        self._payment_status_combo.addItem("Cancelled", "Cancelled")

        self._payment_method_combo = QComboBox()
        self._payment_method_combo.addItem("All", None)
        self._payment_method_combo.addItems(["Cash", "UPI", "Card", "Other"])

        fields = (
            ("Bill #", self._bill_number_input),
            ("Customer", self._customer_input),
            ("Payment status", self._payment_status_combo),
            ("Payment method", self._payment_method_combo),
        )
        for column, (label, field) in enumerate(fields):
            filter_layout.addWidget(QLabel(label), 0, column)
            filter_layout.addWidget(field, 1, column)
            filter_layout.setColumnStretch(column, 1)

        search_button = QPushButton("Search")
        search_button.setObjectName("btn_primary")
        filter_layout.addLayout(date_layout, 2, 0, 1, 3)
        filter_layout.addWidget(search_button, 2, 3)
        filter_group.setLayout(filter_layout)
        layout.addWidget(filter_group)

        self._search_button = search_button

        self._bills_table = QTableWidget()
        self._bills_table.setColumnCount(7)
        self._bills_table.setHorizontalHeaderLabels(
            ["Bill #", "Date", "Customer", "Total", "Payment", "Status", "WhatsApp"]
        )
        self._bills_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._bills_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._bills_table.setSortingEnabled(True)
        self._bills_table.horizontalHeader().setStretchLastSection(True)
        self._bills_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for column in (0, 1, 4, 5, 6):
            self._bills_table.horizontalHeader().setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        self._bills_table.setAlternatingRowColors(True)
        self._bills_table.verticalHeader().setVisible(False)
        numbers_right(self._bills_table, 3)
        layout.addWidget(self._bills_table)

        action_layout = QHBoxLayout()
        self._view_pdf_button = QPushButton("View PDF")
        self._resend_button = QPushButton("Resend WhatsApp")
        self._resend_button.setObjectName("btn_primary")
        self._print_button = QPushButton("Print")
        self._mark_paid_button = QPushButton("Mark as Paid")
        self._cancel_button = QPushButton("Cancel Bill")
        self._cancel_button.setObjectName("btn_danger")
        action_layout.addWidget(self._view_pdf_button)
        action_layout.addWidget(self._resend_button)
        action_layout.addWidget(self._print_button)
        action_layout.addWidget(self._mark_paid_button)
        action_layout.addWidget(self._cancel_button)
        layout.addLayout(action_layout)

    def _connect_signals(self) -> None:
        self._search_button.clicked.connect(self._load_bills)
        self._bills_table.itemSelectionChanged.connect(self._on_selection_changed)
        self._view_pdf_button.clicked.connect(self._view_pdf)
        self._resend_button.clicked.connect(self._resend_whatsapp)
        self._print_button.clicked.connect(self._print_pdf)
        self._mark_paid_button.clicked.connect(self._mark_paid)
        self._cancel_button.clicked.connect(self._cancel_bill)

    def _load_bills(self) -> None:
        bill_number = self._bill_number_input.text().strip() or None
        customer = self._customer_input.text().strip() or None
        start_date = None
        end_date = None
        if self._date_filter_checkbox.isChecked():
            start_date = datetime.combine(self._from_date.date().toPyDate(), datetime.min.time())
            end_date = datetime.combine(self._to_date.date().toPyDate(), datetime.max.time())
        payment_status = self._payment_status_combo.currentData()
        payment_method = self._payment_method_combo.currentText()
        if self._payment_method_combo.currentIndex() == 0:
            payment_method = None

        bills = self._billing_service.get_bills(
            bill_number=bill_number,
            customer_name=customer,
            start_date=start_date,
            end_date=end_date,
            payment_status=payment_status,
            payment_method=payment_method,
        )
        self._populate_table(bills)

    def _populate_table(self, bills: list[BillData]) -> None:
        self._bills_table.setCurrentItem(None)
        self._selected_bill = None
        self._update_buttons()
        with sorting_paused(self._bills_table):
            self._bills_table.setRowCount(len(bills))
            for row, bill in enumerate(bills):
                bill_number = bill.bill_number or str(bill.id)
                customer_name = bill.customer_name or f"#{bill.customer_id}"
                total = MoneyItem(Decimal(bill.total or 0), self._currency_symbol)
                payment = bill.payment_method or ""
                status = bill.payment_status or bill.status or ""
                whatsapp = bill.whatsapp_status or ""

                self._bills_table.setItem(row, 0, QTableWidgetItem(bill_number))
                self._bills_table.setItem(row, 1, DateItem(bill.bill_datetime))
                self._bills_table.setItem(row, 2, QTableWidgetItem(customer_name))
                self._bills_table.setItem(row, 3, total)
                self._bills_table.setItem(row, 4, QTableWidgetItem(payment))
                self._bills_table.setItem(row, 5, status_item(status))
                self._bills_table.setItem(row, 6, QTableWidgetItem(whatsapp))
                self._bills_table.item(row, 0).setData(Qt.ItemDataRole.UserRole, bill)

    def _on_selection_changed(self) -> None:
        selected_row = self._bills_table.currentRow()
        if selected_row < 0:
            self._selected_bill = None
            return
        item = self._bills_table.item(selected_row, 0)
        if not item:
            self._selected_bill = None
            return
        self._selected_bill = item.data(Qt.ItemDataRole.UserRole)
        self._update_buttons()

    def _update_buttons(self) -> None:
        status = self._selected_bill.payment_status if self._selected_bill else None
        self._mark_paid_button.setEnabled(status == "Pending")
        self._cancel_button.setEnabled(status in ("Paid", "Pending"))

    def _mark_paid(self) -> None:
        bill = self._selected_bill
        if not bill:
            return
        methods = ["Cash", "UPI", "Card", "Other"]
        current = methods.index(bill.payment_method) if bill.payment_method in methods else 0
        method, ok = QInputDialog.getItem(
            self, "Mark as Paid", f"How was bill {bill.bill_number} paid?", methods, current, False
        )
        if ok:
            self._billing_service.mark_paid(bill.id, method)
            self._load_bills()

    def _cancel_bill(self) -> None:
        bill = self._selected_bill
        if bill and confirm_action(
            self,
            "Cancel Bill",
            f"Cancel bill {bill.bill_number}? It stays in the list but no longer counts as a sale. "
            "This cannot be undone.",
        ):
            try:
                self._billing_service.cancel_bill(bill.id)
            except ValidationError as exc:
                QMessageBox.warning(self, "Not Cancelled", str(exc))
            self._load_bills()

    def _view_pdf(self) -> None:
        bill = self._selected_bill
        if not bill:
            QMessageBox.warning(self, "No Bill Selected", "Please select a bill.")
            return
        pdf_path = bill.pdf_path
        if not pdf_path or not os.path.exists(pdf_path):
            pdf_path = self._billing_service.generate_receipt(bill.id)
        open_pdf(pdf_path, self)

    def _resend_whatsapp(self) -> None:
        bill = self._selected_bill
        if not bill:
            QMessageBox.warning(self, "No Bill Selected", "Please select a bill.")
            return
        send_whatsapp_receipt(
            bill=bill,
            billing_service=self._billing_service,
            notification_service=self._notification_service,
            parent=self,
        )
        self._load_bills()

    def _print_pdf(self) -> None:
        bill = self._selected_bill
        if not bill:
            QMessageBox.warning(self, "No Bill Selected", "Please select a bill.")
            return

        pdf_path = bill.pdf_path
        if not pdf_path or not os.path.exists(pdf_path):
            pdf_path = self._billing_service.generate_receipt(bill.id)

        if not pdf_path or not os.path.exists(pdf_path):
            QMessageBox.warning(self, "Receipt Not Found", "PDF receipt file not found.")
            return

        try:
            if sys.platform.startswith("win"):
                os.startfile(pdf_path, "print")
            elif sys.platform == "darwin":
                subprocess.run(["open", pdf_path], check=True)
            else:
                subprocess.run(["xdg-open", pdf_path], check=True)
        except (OSError, subprocess.SubprocessError):
            QMessageBox.information(self, "Print Receipt", f"Receipt saved at:\n{pdf_path}")
