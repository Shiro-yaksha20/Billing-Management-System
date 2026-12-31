"""Service dialog for creating or editing services."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
)

from ...exceptions.validation_errors import ValidationError
from ...services.service_catalog import ServiceCatalog
from ..helpers import level_labels


class ServiceDialog(QDialog):
    """Dialog for adding or editing a service."""

    def __init__(self, service_catalog: ServiceCatalog, parent=None, service_id: int | None = None) -> None:
        super().__init__(parent)
        self._service_catalog = service_catalog
        self._service_id = service_id

        self.setMinimumWidth(460)
        self.layout = QFormLayout(self)
        self.name_input = QLineEdit()
        self.category_input = QLineEdit()
        self.variant_input = QLineEdit()
        self.display_name_input = QLineEdit()
        self.description_input = QLineEdit()
        self.price_input = QLineEdit()
        self.duration_input = QLineEdit()
        self.sac_code_input = QLineEdit()
        self.sac_code_input.setPlaceholderText("Empty uses the code in Settings")
        self.package_visits_input = QLineEdit()
        self.package_visits_input.setPlaceholderText("Only for a package, such as 10")
        self.package_service_combo = QComboBox()
        self.package_service_combo.addItem("Choose a service", None)
        self.package_days_input = QLineEdit()
        self.package_days_input.setPlaceholderText("Empty means no end date")
        services = self._service_catalog.list_all()
        for option in services:
            if option.package_visits is None and option.id != self._service_id:
                self.package_service_combo.addItem(option.display_name or option.name, option.id)

        if self._service_id:
            self.setWindowTitle("Edit Service")
            service = next((s for s in services if s.id == self._service_id), None)
            if service:
                self.name_input.setText(service.name or "")
                self.category_input.setText(service.category or "")
                self.variant_input.setText(service.variant or "")
                self.display_name_input.setText(service.display_name or "")
                self.description_input.setText(service.description or "")
                self.price_input.setText(str(service.price) if service.price is not None else "")
                self.duration_input.setText(
                    str(service.duration_minutes) if service.duration_minutes is not None else ""
                )
                self.sac_code_input.setText(service.sac_code or "")
                self.package_visits_input.setText(str(service.package_visits or ""))
                self.package_service_combo.setCurrentIndex(
                    max(0, self.package_service_combo.findData(service.package_service_id))
                )
                self.package_days_input.setText(str(service.package_days or ""))
        else:
            self.setWindowTitle("Add Service")

        self.layout.addRow("Name:", self.name_input)
        self.layout.addRow("Category:", self.category_input)
        self.layout.addRow("Variant:", self.variant_input)
        self.layout.addRow("Display Name:", self.display_name_input)
        self.layout.addRow("Description:", self.description_input)
        self.layout.addRow("Price:", self.price_input)
        self.layout.addRow("Duration (minutes):", self.duration_input)
        self.layout.addRow("GST service code:", self.sac_code_input)
        self.layout.addRow("Prepaid visits:", self.package_visits_input)
        self.layout.addRow("Visits are for:", self.package_service_combo)
        self.layout.addRow("Valid for (days):", self.package_days_input)
        self.package_visits_input.textChanged.connect(self._show_package_fields)
        self._show_package_fields()

        button_box = QHBoxLayout()
        save_button = QPushButton("Save")
        save_button.setObjectName("btn_primary")
        cancel_button = QPushButton("Cancel")
        button_box.addWidget(save_button)
        button_box.addWidget(cancel_button)
        self.layout.addRow(button_box)

        save_button.clicked.connect(self.save_service)
        cancel_button.clicked.connect(self.reject)
        level_labels(self)

    def _show_package_fields(self) -> None:
        is_package = bool(self.package_visits_input.text().strip())
        for field in (self.package_service_combo, self.package_days_input):
            self.layout.setRowVisible(field, is_package)

    def save_service(self) -> None:
        try:
            name = self.name_input.text().strip()
            category = self.category_input.text().strip() or None
            variant = self.variant_input.text().strip() or None
            display_name = self.display_name_input.text().strip() or None
            description = self.description_input.text().strip() or None
            price_text = self.price_input.text().strip()
            price = Decimal(price_text) if price_text else None
            duration_text = self.duration_input.text().strip()
            duration = int(duration_text) if duration_text else None
            visits_text = self.package_visits_input.text().strip()
            days_text = self.package_days_input.text().strip()
            billing_details = {
                "sac_code": self.sac_code_input.text().strip() or None,
                "package_visits": int(visits_text) if visits_text else None,
                "package_service_id": self.package_service_combo.currentData(),
                "package_days": int(days_text) if days_text else None,
            }
        except (InvalidOperation, ValueError):
            QMessageBox.warning(self, "Invalid Input", "Please enter valid numbers for price, duration, visits and days.")
            return

        try:
            if self._service_id:
                updated = self._service_catalog.update_service(
                    self._service_id,
                    name=name,
                    category=category,
                    variant=variant,
                    display_name=display_name,
                    description=description,
                    price=price,
                    duration_minutes=duration,
                    **billing_details,
                )
                if not updated:
                    QMessageBox.critical(self, "Error", "Service not found in database.")
                    return
            else:
                self._service_catalog.create_service(
                    name=name,
                    category=category,
                    variant=variant,
                    display_name=display_name,
                    description=description,
                    price=price,
                    duration_minutes=duration,
                    **billing_details,
                )
        except ValidationError as exc:
            QMessageBox.warning(self, "Input Error", str(exc))
            return

        self.accept()
