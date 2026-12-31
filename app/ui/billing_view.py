"""Billing view for creating new bills."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIntValidator, QKeySequence, QShortcut, QValidator
from PyQt6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..dto.bill_dto import BillItemInput, BillOptions
from ..dto.customer_dto import CustomerData
from ..dto.package_dto import PackageData
from ..dto.receipt_dto import ReceiptData, ReceiptItemData
from ..dto.service_dto import ServiceData
from ..exceptions.business_errors import BusinessError
from ..exceptions.validation_errors import ValidationError
from ..infrastructure.pdf_generator import generate_receipt_pdf
from ..infrastructure.upi import upi_link
from ..services.billing_service import BillingService, round_money
from ..services.customer_service import CustomerService
from ..services.notification_service import NotificationService
from ..services.service_catalog import ServiceCatalog
from ..services.settings_service import SettingsService
from ..services.staff_service import StaffService
from .charts import UpiCode
from .helpers import (
    confirm_action,
    format_money,
    open_pdf,
    plain_number_validator,
    send_whatsapp_receipt,
)
from .dialogs.customer_dialog import CustomerDialog
from .dialogs.customer_selection_dialog import CustomerSelectionDialog


# Kept on the first cell of a line: its prepaid package, plain name and normal price.
PACKAGE_ROLE = Qt.ItemDataRole.UserRole
NAME_ROLE = Qt.ItemDataRole.UserRole + 1
PRICE_ROLE = Qt.ItemDataRole.UserRole + 2


class BillingView(QWidget):
    """Page for creating a new bill."""

    def __init__(
        self,
        billing_service: BillingService,
        customer_service: CustomerService,
        staff_service: StaffService,
        service_catalog: ServiceCatalog,
        notification_service: NotificationService,
        settings_service: SettingsService,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._billing_service = billing_service
        self._customer_service = customer_service
        self._staff_service = staff_service
        self._service_catalog = service_catalog
        self._notification_service = notification_service
        self._settings_service = settings_service
        self._currency_symbol = self._settings_service.get_setting(
            "currency_symbol",
            "\u20B9",
        ) or "\u20B9"

        self.setWindowTitle("New Bill")
        self.setMinimumWidth(600)

        self.selected_customer: CustomerData | None = None
        self._packages: list[PackageData] = []
        self.all_services: list[ServiceData] = []
        self._last_load_time = datetime.min

        self._main_layout = QVBoxLayout(self)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        left_widget = QWidget()
        right_widget = QWidget()
        left_widget.setMinimumWidth(420)
        right_widget.setMinimumWidth(320)
        left_panel = QVBoxLayout(left_widget)
        right_panel = QVBoxLayout(right_widget)
        left_panel.setContentsMargins(0, 0, 8, 0)
        right_panel.setContentsMargins(8, 0, 12, 0)
        splitter.addWidget(left_widget)
        splitter.addWidget(right_widget)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 0, 0)
        scroll_layout.addWidget(splitter)
        scroll.setWidget(scroll_content)
        self._main_layout.addWidget(scroll)

        progress_group = QGroupBox("Progress")
        progress_layout = QVBoxLayout()
        self._customer_status_label = QLabel("Customer: Pending")
        self._services_status_label = QLabel("Services: Pending")
        self._payment_status_label = QLabel("Payment: Pending")
        self._ready_status_label = QLabel("")
        progress_layout.addWidget(self._customer_status_label)
        progress_layout.addWidget(self._services_status_label)
        progress_layout.addWidget(self._payment_status_label)
        progress_layout.addWidget(self._ready_status_label)
        progress_group.setLayout(progress_layout)

        customer_group = QGroupBox("1. Customer")
        customer_layout = QFormLayout()
        self.customer_search_input = QLineEdit()
        self.customer_search_input.setPlaceholderText("Search phone or name...")
        self.new_customer_button = QPushButton("New Customer")
        self.customer_search_input.returnPressed.connect(self.search_customer)
        customer_search_layout = QHBoxLayout()
        customer_search_layout.addWidget(self.customer_search_input)
        customer_search_layout.addWidget(self.new_customer_button)
        customer_layout.addRow(customer_search_layout)

        self.customer_name_label = QLabel("Name: ")
        self.customer_phone_label = QLabel("Phone: ")
        customer_layout.addRow(self.customer_name_label)
        customer_layout.addRow(self.customer_phone_label)
        self.packages_label = QLabel()
        self.packages_label.setWordWrap(True)
        self.packages_label.hide()
        customer_layout.addRow(self.packages_label)
        customer_group.setLayout(customer_layout)
        left_panel.addWidget(customer_group)
        self.new_customer_button.clicked.connect(self.create_new_customer)

        staff_group = QGroupBox("2. Staff")
        staff_layout = QFormLayout()
        self.staff_combo = QComboBox()
        staff_layout.addRow("Select Staff:", self.staff_combo)
        staff_group.setLayout(staff_layout)
        left_panel.addWidget(staff_group)

        services_group = QGroupBox("3. Services")
        services_layout = QVBoxLayout()
        self.services_table = QTableWidget()
        self.services_table.setColumnCount(5)
        self.services_table.setHorizontalHeaderLabels(["Service", "Qty", "Price", "Total", "ID"])
        self.services_table.setColumnHidden(4, True)
        self.services_table.setEditTriggers(QTableWidget.EditTrigger.AllEditTriggers)
        self.services_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.services_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.services_table.setAlternatingRowColors(True)
        self.services_table.verticalHeader().setVisible(False)
        self.services_table.setMinimumHeight(170)
        services_layout.addWidget(self.services_table)

        service_controls_layout = QHBoxLayout()
        self.category_combo = QComboBox()
        self.category_combo.addItem("All Categories", None)
        self.category_combo.currentIndexChanged.connect(self.filter_services_by_category)

        self.service_search_input = QLineEdit()
        self.service_search_input.setPlaceholderText("Search services...")
        self.service_search_input.textChanged.connect(self.filter_services_by_search)

        self.service_combo = QComboBox()
        self.add_service_button = QPushButton("Add Service")
        self.remove_service_button = QPushButton("Remove Service")

        service_controls_layout.addWidget(self.category_combo, 1)
        service_controls_layout.addWidget(self.service_search_input, 1)
        service_controls_layout.addWidget(self.service_combo, 2)
        service_buttons_layout = QHBoxLayout()
        service_buttons_layout.addStretch(1)
        service_buttons_layout.addWidget(self.remove_service_button)
        service_buttons_layout.addWidget(self.add_service_button)
        services_layout.addLayout(service_controls_layout)
        services_layout.addLayout(service_buttons_layout)
        services_group.setLayout(services_layout)
        left_panel.addWidget(services_group)

        notes_group = QGroupBox("Customer Notes")
        notes_layout = QVBoxLayout()
        self.customer_notes_area = QTextEdit()
        self.customer_notes_area.setMaximumHeight(90)
        notes_layout.addWidget(self.customer_notes_area)
        notes_group.setLayout(notes_layout)
        left_panel.addWidget(notes_group)

        totals_group = QGroupBox("4. Totals")
        totals_layout = QFormLayout()
        self.subtotal_label = QLabel(format_money(Decimal("0"), self._currency_symbol))
        self.discount_type_combo = QComboBox()
        self.discount_type_combo.addItems([f"Flat ({self._currency_symbol})", "Percent (%)"])
        self.discount_input = QLineEdit("0")
        self.discount_input.setValidator(plain_number_validator(9999999.99, self))
        self.tax_input = QLineEdit("0")
        self.tax_input.setValidator(plain_number_validator(100.0, self))
        self.total_label = QLabel(format_money(Decimal("0"), self._currency_symbol))
        self.total_label.setObjectName("bill_total")
        totals_layout.addRow("Subtotal:", self.subtotal_label)

        discount_layout = QHBoxLayout()
        discount_layout.addWidget(self.discount_type_combo)
        discount_layout.addWidget(self.discount_input)
        totals_layout.addRow("Discount:", discount_layout)

        totals_layout.addRow("Tax (%):", self.tax_input)
        totals_layout.addRow("Total:", self.total_label)
        totals_group.setLayout(totals_layout)
        right_panel.addWidget(totals_group)

        payment_group = QGroupBox("5. Payment")
        payment_layout = QFormLayout()
        self._payment_layout = payment_layout
        self.payment_method_combo = QComboBox()
        self.payment_method_combo.addItems(["Cash", "UPI", "Card", "Other"])
        payment_layout.addRow("Method:", self.payment_method_combo)

        self.transaction_id_input = QLineEdit()
        self.transaction_id_input.setPlaceholderText("Transaction ID (UPI/Card)")
        payment_layout.addRow("Transaction ID:", self.transaction_id_input)

        self.payment_status_combo = QComboBox()
        self.payment_status_combo.addItems(["Paid", "Pending"])
        payment_layout.addRow("Status:", self.payment_status_combo)

        self.upi_code = UpiCode()
        self._upi_hint = QLabel("The customer scans this to pay. Check that the money arrived.")
        self._upi_hint.setWordWrap(True)
        payment_layout.addRow(self.upi_code)
        payment_layout.addRow(self._upi_hint)

        payment_group.setLayout(payment_layout)
        right_panel.addWidget(payment_group)
        right_panel.addWidget(progress_group)
        right_panel.addStretch(1)

        action_button_layout = QHBoxLayout()
        self.preview_button = QPushButton("Preview")
        self.save_bill_button = QPushButton("Save Bill")
        self.save_and_send_button = QPushButton("Save, PDF && Send")
        self.save_and_send_button.setObjectName("btn_primary")
        action_button_layout.addWidget(self.preview_button)
        action_button_layout.addWidget(self.save_bill_button)
        action_button_layout.addWidget(self.save_and_send_button)
        self._main_layout.addLayout(action_button_layout)

        self.load_staff()
        self.load_services()
        self._load_default_tax()
        self._update_transaction_visibility()
        self._update_progress_status()

        self.add_service_button.clicked.connect(self.add_service_to_bill)
        self.remove_service_button.clicked.connect(self.remove_service_from_bill)
        self.discount_type_combo.currentIndexChanged.connect(self.update_totals)
        self.discount_input.textChanged.connect(self.update_totals)
        self.tax_input.textChanged.connect(self.update_totals)
        self.services_table.cellChanged.connect(self.update_totals_from_table)
        self.save_bill_button.clicked.connect(self.save_bill)
        self.save_and_send_button.clicked.connect(self.save_bill_and_send)
        self.preview_button.clicked.connect(self.preview_bill)
        self.payment_method_combo.currentTextChanged.connect(self._update_transaction_visibility)
        self.payment_method_combo.currentTextChanged.connect(self._update_progress_status)
        self.payment_method_combo.currentTextChanged.connect(self.update_totals)
        self.payment_status_combo.currentTextChanged.connect(self._update_progress_status)

        self._shortcuts = [
            QShortcut(QKeySequence("Ctrl+S"), self, self.save_bill),
            QShortcut(QKeySequence("Ctrl+P"), self, self.preview_bill),
        ]

    def refresh(self) -> None:
        self._currency_symbol = self._settings_service.get_setting("currency_symbol", "\u20B9") or "\u20B9"
        self.discount_type_combo.setItemText(0, f"Flat ({self._currency_symbol})")
        self.load_staff()
        self.load_services()
        if not self.selected_customer and self.services_table.rowCount() == 0:
            self._load_default_tax()
        self._load_packages()
        self.update_totals()

    def load_staff(self) -> None:
        chosen = self.staff_combo.currentData()
        self.staff_combo.clear()
        staff_list = self._staff_service.list_active_staff()
        for staff in staff_list:
            self.staff_combo.addItem(staff.name, staff.id)
        # Coming back to a half-finished bill must not hand it to someone else.
        if chosen is not None:
            self.staff_combo.setCurrentIndex(self.staff_combo.findData(chosen))

    def load_services(self) -> None:
        self.category_combo.blockSignals(True)
        self.service_combo.blockSignals(True)
        try:
            self.all_services = self._service_catalog.list_active()
            self._last_load_time = datetime.now()
            categories = sorted({s.category for s in self.all_services if s.category})
            self.category_combo.clear()
            self.category_combo.addItem("All Categories", None)
            for category in categories:
                self.category_combo.addItem(category, category)
            self.populate_service_combo(self.all_services)
        finally:
            self.category_combo.blockSignals(False)
            self.service_combo.blockSignals(False)

    def populate_service_combo(self, services: list[ServiceData]) -> None:
        self.service_combo.blockSignals(True)
        try:
            self.service_combo.clear()
            for service in services:
                display_text = service.display_name or service.name or ""
                price = service.price if service.price is not None else Decimal("0")
                self.service_combo.addItem(
                    f"{display_text} - {format_money(price, self._currency_symbol)}",
                    service.id,
                )
        finally:
            self.service_combo.blockSignals(False)

    def filter_services_by_category(self) -> None:
        selected_category = self.category_combo.currentData()
        search_text = (self.service_search_input.text() or "").lower()
        filtered = self.all_services

        if selected_category:
            filtered = [s for s in filtered if s.category == selected_category]
        if search_text:
            filtered = [
                s
                for s in filtered
                if (
                    search_text in (s.display_name or s.name or "").lower()
                    or search_text in (s.name or "").lower()
                    or (s.notes and search_text in s.notes.lower())
                )
            ]
        self.populate_service_combo(filtered)

    def filter_services_by_search(self) -> None:
        self.filter_services_by_category()

    def search_customer(self) -> None:
        search_term = self.customer_search_input.text().strip()
        if not search_term:
            return
        customers = self._customer_service.search_customers(search_term)
        if not customers:
            QMessageBox.information(self, "Customer Not Found", "No customer found with that name or phone number.")
            self._forget_customer()
            return

        if len(customers) == 1:
            selected = customers[0]
        else:
            dialog = CustomerSelectionDialog(customers, self)
            if not dialog.exec() or not dialog.selected_customer:
                return
            selected = dialog.selected_customer

        self._apply_selected_customer(selected)

    def create_new_customer(self) -> None:
        dialog = CustomerDialog(self._customer_service, self)
        if dialog.exec() and dialog.saved_customer:
            self._apply_selected_customer(dialog.saved_customer)

    def _forget_customer(self) -> None:
        self.selected_customer = None
        self.customer_name_label.setText("Name: ")
        self.customer_phone_label.setText("Phone: ")
        self.customer_notes_area.clear()
        self._load_packages()
        self._charge_prepaid_lines()
        self._update_progress_status()

    def _apply_selected_customer(self, customer: CustomerData) -> None:
        self.selected_customer = customer
        self.customer_name_label.setText(f"Name: {customer.name}")
        self.customer_phone_label.setText(f"Phone: {customer.phone}")
        self.customer_notes_area.setPlainText(customer.notes or "")
        self._load_packages()
        self._charge_prepaid_lines()
        for row in range(self.services_table.rowCount()):
            self._offer_prepaid_visit(row)
        self._update_progress_status()

    def _load_packages(self) -> None:
        """Show what the customer has already paid for."""
        self._packages = (
            self._billing_service.open_packages(self.selected_customer.id) if self.selected_customer else []
        )
        lines = []
        for package in self._packages:
            until = f", until {package.expires_on:%d %b %Y}" if package.expires_on else ""
            visits = "visit" if package.visits_left == 1 else "visits"
            lines.append(f"{package.name}: {package.visits_left} {visits} left{until}")
        self.packages_label.setText("\n".join(lines))
        self.packages_label.setVisible(bool(lines))

    def _offer_prepaid_visit(self, row: int) -> None:
        """Ask to use a visit the customer has already paid for on this line."""
        table = self.services_table
        service_id, quantity = int(table.item(row, 4).text()), int(table.item(row, 1).text())
        used = {package.id: 0 for package in self._packages}
        for other in range(table.rowCount()):
            package_id = table.item(other, 0).data(PACKAGE_ROLE)
            if package_id in used:
                used[package_id] += int(table.item(other, 1).text())
        for package in self._packages:
            if package.service_id == service_id and package.visits_left - used[package.id] >= quantity:
                left = package.visits_left - used[package.id]
                if confirm_action(
                    self, "Prepaid Visit", f"{package.name}: {left} left. Use it for this bill?"
                ):
                    self._set_line_price(row, package.id)
                return

    def _charge_prepaid_lines(self) -> None:
        """Prepaid visits belong to one customer: put the normal prices back."""
        for row in range(self.services_table.rowCount()):
            if self.services_table.item(row, 0).data(PACKAGE_ROLE) is not None:
                self._set_line_price(row, None)

    def _set_line_price(self, row: int, package_id: int | None) -> None:
        name_item = self.services_table.item(row, 0)
        name = name_item.data(NAME_ROLE)
        name_item.setData(PACKAGE_ROLE, package_id)
        name_item.setText(name if package_id is None else f"{name} (prepaid visit)")
        price = name_item.data(PRICE_ROLE) if package_id is None else "0.00"
        self.services_table.item(row, 2).setText(price)
        self.update_totals_from_table(row, 2)

    def _ensure_fresh_services(self) -> None:
        if (datetime.now() - self._last_load_time).total_seconds() > 300:
            self.load_services()

    def add_service_to_bill(self) -> None:
        self._ensure_fresh_services()
        service_id = self.service_combo.currentData()
        service = next((s for s in self.all_services if s.id == service_id), None)
        if not service:
            QMessageBox.warning(self, "Error", "Service not found.")
            return

        self.services_table.blockSignals(True)
        try:
            row_position = self.services_table.rowCount()
            self.services_table.insertRow(row_position)
            service_item = QTableWidgetItem(service.display_name or service.name or "")
            service_item.setData(NAME_ROLE, service_item.text())
            service_item.setData(PRICE_ROLE, str(service.price if service.price is not None else Decimal("0")))
            service_item.setFlags(service_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.services_table.setItem(row_position, 0, service_item)

            qty_item = QTableWidgetItem("1")
            qty_item.setData(Qt.ItemDataRole.UserRole, QIntValidator(1, 999, self))
            self.services_table.setItem(row_position, 1, qty_item)

            price = service.price if service.price is not None else Decimal("0")
            price_item = QTableWidgetItem(str(price))
            total_item = QTableWidgetItem(str(price))
            id_item = QTableWidgetItem(str(service.id))
            price_item.setFlags(price_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            total_item.setFlags(total_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            id_item.setFlags(id_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.services_table.setItem(row_position, 2, price_item)
            self.services_table.setItem(row_position, 3, total_item)
            self.services_table.setItem(row_position, 4, id_item)
        finally:
            self.services_table.blockSignals(False)
        self._offer_prepaid_visit(row_position)
        self.update_totals()
        self._update_progress_status()

    def remove_service_from_bill(self) -> None:
        selected_row = self.services_table.currentRow()
        if selected_row >= 0:
            self.services_table.removeRow(selected_row)
            self.update_totals()
            self._update_progress_status()

    def update_totals_from_table(self, row: int, column: int) -> None:
        if column in (1, 2):
            try:
                if column == 1:
                    validator = self.services_table.item(row, 1).data(Qt.ItemDataRole.UserRole)
                    if validator:
                        state, _, _ = validator.validate(self.services_table.item(row, 1).text(), 0)
                    else:
                        state = QValidator.State.Acceptable
                    if state != QValidator.State.Acceptable:
                        self.services_table.item(row, 1).setText("1")
                qty = int(self.services_table.item(row, 1).text())
                price = Decimal(self.services_table.item(row, 2).text())
                line_total = qty * price
                self.services_table.item(row, 3).setText(f"{line_total:.2f}")
            except (InvalidOperation, ValueError, TypeError):
                pass
            self.update_totals()
            self._update_progress_status()

    def update_totals(self) -> None:
        subtotal = Decimal("0")
        for row in range(self.services_table.rowCount()):
            try:
                subtotal += Decimal(self.services_table.item(row, 3).text())
            except (InvalidOperation, ValueError, TypeError):
                pass

        self.subtotal_label.setText(format_money(subtotal, self._currency_symbol))

        try:
            discount_value = self._number(self.discount_input, "Discount")
        except ValidationError:
            discount_value = Decimal("0")

        discount_amount = Decimal("0")
        if self.discount_type_combo.currentIndex() == 0:
            discount_amount = round_money(min(discount_value, subtotal))
            self.discount_input.setStyleSheet("" if discount_value <= subtotal else "background-color: #ffcccc;")
        else:
            capped_percent = min(discount_value, Decimal("100"))
            discount_amount = round_money(subtotal * capped_percent / Decimal("100"))
            self.discount_input.setStyleSheet("" if discount_value <= Decimal("100") else "background-color: #ffcccc;")

        try:
            tax_percent = self._number(self.tax_input, "Tax")
        except ValidationError:
            tax_percent = Decimal("0")

        total = subtotal - discount_amount
        total += round_money(total * tax_percent / Decimal("100"))

        self.total_label.setText(format_money(total, self._currency_symbol))
        self._show_upi_code(total)
        self._update_progress_status()

    def _show_upi_code(self, total: Decimal) -> None:
        upi_id = self._settings_service.get_setting("upi_id", "")
        wanted = bool(upi_id) and total > 0 and self.payment_method_combo.currentText() == "UPI"
        if wanted:
            name = self._settings_service.get_setting("business_name", "") or ""
            self.upi_code.show_link(upi_link(upi_id, name, total))
        self._payment_layout.setRowVisible(self.upi_code, wanted)
        self._payment_layout.setRowVisible(self._upi_hint, wanted)

    @staticmethod
    def _number(field: QLineEdit, label: str) -> Decimal:
        """Read a number field; an empty one counts as zero."""
        try:
            value = Decimal(field.text().strip() or "0")
        except InvalidOperation:
            value = Decimal("NaN")
        if not value.is_finite() or not 0 <= value < Decimal("100000000"):
            raise ValidationError(f"{label} is not a number this bill can use: {field.text()}")
        return value

    def _collect_items_from_table(self) -> list[BillItemInput]:
        items = []
        for row in range(self.services_table.rowCount()):
            items.append(
                BillItemInput(
                    service_id=int(self.services_table.item(row, 4).text()),
                    quantity=int(self.services_table.item(row, 1).text()),
                    unit_price=Decimal(self.services_table.item(row, 2).text()),
                    package_id=self.services_table.item(row, 0).data(PACKAGE_ROLE),
                )
            )
        return items

    def save_bill(self, and_send: bool = False) -> None:
        if not self.selected_customer:
            QMessageBox.warning(self, "No Customer", "Please select a customer.")
            return
        if self.staff_combo.currentData() is None:
            QMessageBox.warning(self, "No Staff", "Please select a staff member.")
            return
        if self.services_table.rowCount() == 0:
            QMessageBox.warning(self, "No Services", "Please add at least one service.")
            return

        if not confirm_action(
            self,
            "Save Bill",
            f"Create bill for {self.total_label.text()}?",
        ):
            return

        try:
            self._sync_customer_notes()
            items = self._collect_items_from_table()
            options = BillOptions(
                discount_type="flat" if self.discount_type_combo.currentIndex() == 0 else "percent",
                discount_value=self._number(self.discount_input, "Discount"),
                tax_percent=self._number(self.tax_input, "Tax"),
                payment_method=self.payment_method_combo.currentText(),
                transaction_id=self.transaction_id_input.text().strip() or None,
                payment_status=self.payment_status_combo.currentText(),
            )
            bill = self._billing_service.create_bill(
                customer_id=self.selected_customer.id,
                staff_id=self.staff_combo.currentData(),
                items=items,
                options=options,
            )
        except (ValidationError, BusinessError) as exc:
            QMessageBox.warning(self, "Validation Error", str(exc))
            return

        QMessageBox.information(self, "Bill Saved", f"Bill #{bill.bill_number} has been saved.")

        if and_send:
            self.generate_and_send(bill)

        self._clear_form()

    def _clear_form(self) -> None:
        self._forget_customer()
        self.customer_search_input.clear()
        self.services_table.setRowCount(0)
        self.discount_type_combo.setCurrentIndex(0)
        self._load_default_tax()
        self.discount_input.setText("0")
        self.transaction_id_input.clear()
        self.payment_method_combo.setCurrentText("Cash")
        self.payment_status_combo.setCurrentText("Paid")
        self.update_totals()
        self._update_progress_status()

    def _sync_customer_notes(self) -> None:
        if not self.selected_customer:
            return

        updated_notes = self.customer_notes_area.toPlainText().strip() or None
        if updated_notes == self.selected_customer.notes:
            return

        updated_customer = CustomerData(
            id=self.selected_customer.id,
            name=self.selected_customer.name,
            phone=self.selected_customer.phone,
            notes=updated_notes,
            last_visit_at=self.selected_customer.last_visit_at,
        )
        self.selected_customer = self._customer_service.update_customer(
            self.selected_customer.id,
            updated_customer,
        )

    def save_bill_and_send(self) -> None:
        self.save_bill(and_send=True)

    def generate_and_send(self, bill) -> None:
        try:
            pdf_path = self._billing_service.generate_receipt(bill.id)
            QMessageBox.information(self, "PDF Generated", f"Receipt saved to {pdf_path}")
            send_whatsapp_receipt(
                bill=bill,
                billing_service=self._billing_service,
                notification_service=self._notification_service,
                parent=self,
                customer_phone=self.selected_customer.phone if self.selected_customer else None,
                customer_name=self.selected_customer.name if self.selected_customer else None,
            )
        except Exception as exc:
            self._billing_service.update_whatsapp_status(bill.id, "Failed", str(exc))
            QMessageBox.critical(self, "Error", f"An error occurred: {exc}")

    def _load_default_tax(self) -> None:
        default_tax = self._settings_service.get_setting("default_tax_percent", "0")
        self.tax_input.setText(default_tax or "0")

    def _update_transaction_visibility(self) -> None:
        method = self.payment_method_combo.currentText()
        self._payment_layout.setRowVisible(self.transaction_id_input, method not in {"Cash"})

    def preview_bill(self) -> None:
        if not self.selected_customer:
            QMessageBox.warning(self, "No Customer", "Please select a customer.")
            return
        if self.services_table.rowCount() == 0:
            QMessageBox.warning(self, "No Services", "Please add at least one service.")
            return
        pdf_path = self._generate_preview_pdf()
        if not pdf_path:
            return
        open_pdf(pdf_path, self, title="Preview Generated")

    def _generate_preview_pdf(self) -> str | None:
        try:
            receipt_items: list[ReceiptItemData] = []
            subtotal = Decimal("0")

            for row in range(self.services_table.rowCount()):
                service_name_item = self.services_table.item(row, 0)
                qty_item = self.services_table.item(row, 1)
                unit_price_item = self.services_table.item(row, 2)

                if not service_name_item or not qty_item or not unit_price_item:
                    continue

                quantity = int(qty_item.text())
                unit_price = Decimal(unit_price_item.text())
                line_total = unit_price * Decimal(quantity)
                subtotal += line_total

                receipt_items.append(
                    ReceiptItemData(
                        service_name=service_name_item.data(NAME_ROLE),
                        display_name=service_name_item.data(NAME_ROLE),
                        variant=None,
                        quantity=quantity,
                        unit_price=unit_price,
                        line_total=line_total,
                        sac_code=self._sac_code(row),
                        prepaid=service_name_item.data(PACKAGE_ROLE) is not None,
                    )
                )

            discount_value = self._number(self.discount_input, "Discount")
            if self.discount_type_combo.currentIndex() == 0:
                discount_amount = round_money(min(discount_value, subtotal))
            else:
                capped_percent = min(discount_value, Decimal("100"))
                discount_amount = round_money(subtotal * capped_percent / Decimal("100"))

            taxable_total = subtotal - discount_amount
            tax_percent = self._number(self.tax_input, "Tax")
            tax_amount = round_money(taxable_total * tax_percent / Decimal("100"))
            total = taxable_total + tax_amount

            receipt = ReceiptData(
                bill_id=0,
                bill_number="PREVIEW",
                bill_datetime=datetime.now(),
                subtotal=subtotal,
                discount_amount=discount_amount,
                tax_percent=tax_percent,
                tax_amount=tax_amount,
                total=total,
                payment_method=self.payment_method_combo.currentText(),
                payment_status=self.payment_status_combo.currentText(),
                transaction_id=self.transaction_id_input.text().strip() or None,
                customer_name=self.selected_customer.name,
                customer_phone=self.selected_customer.phone,
                staff_name=self.staff_combo.currentText() or "",
                items=receipt_items,
            )

            return generate_receipt_pdf(
                receipt=receipt,
                settings_service=self._settings_service,
                is_preview=True,
            )
        except Exception as exc:
            QMessageBox.warning(self, "Preview Failed", f"Failed to generate preview: {exc}")
            return None

    def _sac_code(self, row: int) -> str | None:
        service_id = int(self.services_table.item(row, 4).text())
        return next((s.sac_code for s in self.all_services if s.id == service_id), None)

    def _update_progress_status(self) -> None:
        customer_done = self.selected_customer is not None
        services_done = self.services_table.rowCount() > 0
        payment_done = bool(self.payment_method_combo.currentText())

        self._customer_status_label.setText(
            f"Customer: {'Done' if customer_done else 'Pending'}"
        )
        self._services_status_label.setText(
            f"Services: {'Done' if services_done else 'Pending'}"
        )
        self._payment_status_label.setText(
            f"Payment: {'Done' if payment_done else 'Pending'}"
        )

        if customer_done and services_done and payment_done:
            self._ready_status_label.setText("Ready to Save")
        else:
            self._ready_status_label.setText("")
