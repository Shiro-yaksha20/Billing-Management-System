"""Main application window."""

from __future__ import annotations

from decimal import Decimal

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QGroupBox,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .bill_history_view import BillHistoryView
from .billing_view import BillingView
from .customer_view import CustomerView
from .export_view import ExportView
from .reports_view import ReportsView
from .settings_view import SettingsView
from ..services.backup_service import BackupService
from ..services.billing_service import BillingService
from ..services.customer_service import CustomerService
from ..services.notification_service import NotificationService
from ..services.report_service import ReportService
from ..services.restore_service import RestoreService
from ..services.service_catalog import ServiceCatalog
from ..services.settings_service import SettingsService
from ..services.staff_service import StaffService
from .helpers import (
    DateItem,
    MoneyItem,
    add_stat_card,
    format_money,
    level_labels,
    numbers_right,
    sorting_paused,
    status_item,
)


class MainWindow(QMainWindow):
    """Main application window."""

    def __init__(
        self,
        billing_service: BillingService,
        customer_service: CustomerService,
        staff_service: StaffService,
        service_catalog: ServiceCatalog,
        report_service: ReportService,
        settings_service: SettingsService,
        notification_service: NotificationService,
        backup_service: BackupService,
        restore_service: RestoreService,
    ) -> None:
        super().__init__()
        self._billing_service = billing_service
        self._customer_service = customer_service
        self._staff_service = staff_service
        self._service_catalog = service_catalog
        self._report_service = report_service
        self._settings_service = settings_service
        self._notification_service = notification_service
        self._backup_service = backup_service
        self._restore_service = restore_service
        self._currency_symbol = self._settings_service.get_setting(
            "currency_symbol",
            "\u20B9",
        ) or "\u20B9"

        business_name = self._settings_service.get_setting("business_name", "Billing System")
        self.setWindowTitle(f"{business_name} - Billing")
        self.setMinimumSize(800, 600)
        self.resize(1024, 768)

        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)
        self._main_layout = QHBoxLayout(self.central_widget)
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        self._main_layout.setSpacing(0)

        self._nav_list = QListWidget()
        self._nav_list.setObjectName("nav_sidebar")
        self._nav_list.setFixedWidth(180)
        self._nav_list.addItems(
            ["Dashboard", "New Bill", "Customers", "Bill History", "Reports", "Export", "Settings"]
        )
        self._nav_list.currentRowChanged.connect(self._on_nav_changed)
        self._nav_name = QLabel()
        self._nav_name.setObjectName("nav_name")
        self._nav_name.setTextFormat(Qt.TextFormat.PlainText)
        self._nav_name.setWordWrap(True)
        self._nav_name.setFixedWidth(180)
        nav_panel = QWidget()
        nav_panel.setObjectName("nav_panel")
        nav_panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        nav_layout = QVBoxLayout(nav_panel)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(0)
        nav_layout.addWidget(self._nav_name)
        nav_layout.addWidget(self._nav_list)
        self._main_layout.addWidget(nav_panel)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(20, 14, 20, 16)
        header = QHBoxLayout()
        self._page_title = QLabel()
        self._page_title.setObjectName("page_title")
        self._new_bill_button = QPushButton("New Bill", clicked=self.open_billing_window)
        self._new_bill_button.setObjectName("btn_primary")
        header.addWidget(self._page_title)
        header.addStretch(1)
        header.addWidget(self._new_bill_button)
        content_layout.addLayout(header)

        self._stack = QStackedWidget()
        content_layout.addWidget(self._stack, 1)
        self._main_layout.addWidget(content, 1)

        self._dashboard_page = QWidget()
        dashboard_layout = QVBoxLayout(self._dashboard_page)
        stats_layout = QHBoxLayout()
        zero = format_money(Decimal("0"), self._currency_symbol)
        self._today_sales_value = add_stat_card(stats_layout, "Today's sales", zero)
        self._today_bills_value = add_stat_card(stats_layout, "Bills today", "0")
        self._today_customers_value = add_stat_card(stats_layout, "Customers today", "0")
        self._pending_amount_value = add_stat_card(stats_layout, "Still to collect", zero)
        self._pending_count_value = add_stat_card(stats_layout, "Unpaid bills", "0")
        dashboard_layout.addLayout(stats_layout)

        recent_group = QGroupBox("Recent bills")
        recent_layout = QVBoxLayout(recent_group)
        self._recent_table = QTableWidget()
        self._recent_table.setColumnCount(5)
        self._recent_table.setHorizontalHeaderLabels(["Bill #", "Customer", "Date", "Total", "Status"])
        self._recent_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._recent_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._recent_table.setSortingEnabled(True)
        self._recent_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._recent_table.setAlternatingRowColors(True)
        self._recent_table.verticalHeader().setVisible(False)
        numbers_right(self._recent_table, 3)
        recent_layout.addWidget(self._recent_table)
        dashboard_layout.addWidget(recent_group, 1)

        self._billing_view = BillingView(
            billing_service=self._billing_service,
            customer_service=self._customer_service,
            staff_service=self._staff_service,
            service_catalog=self._service_catalog,
            notification_service=self._notification_service,
            settings_service=self._settings_service,
            parent=self,
        )
        self._customer_view = CustomerView(
            customer_service=self._customer_service,
            billing_service=self._billing_service,
            notification_service=self._notification_service,
            settings_service=self._settings_service,
            parent=self,
        )
        self._bill_history_view = BillHistoryView(
            billing_service=self._billing_service,
            notification_service=self._notification_service,
            settings_service=self._settings_service,
            parent=self,
        )
        self._reports_view = ReportsView(
            report_service=self._report_service,
            customer_service=self._customer_service,
            notification_service=self._notification_service,
            settings_service=self._settings_service,
            parent=self,
        )
        self._export_view = ExportView(
            report_service=self._report_service,
            customer_service=self._customer_service,
            parent=self,
        )
        self._settings_view = SettingsView(
            settings_service=self._settings_service,
            staff_service=self._staff_service,
            service_catalog=self._service_catalog,
            backup_service=self._backup_service,
            restore_service=self._restore_service,
            parent=self,
        )

        self._stack.addWidget(self._dashboard_page)
        self._stack.addWidget(self._billing_view)
        self._stack.addWidget(self._customer_view)
        self._stack.addWidget(self._bill_history_view)
        self._stack.addWidget(self._reports_view)
        self._stack.addWidget(self._export_view)
        self._stack.addWidget(self._settings_view)

        for index in range(self._stack.count()):
            self._stack.widget(index).layout().setContentsMargins(0, 0, 0, 0)

        level_labels(self)
        self._setup_shortcuts()
        self._nav_list.setCurrentRow(0)

    def _on_nav_changed(self, index: int) -> None:
        if index >= 0:
            self._stack.setCurrentIndex(index)
            self._page_title.setText(self._nav_list.item(index).text())
            self._new_bill_button.setVisible(index != 1)
            self._nav_name.setText(self._settings_service.get_setting("business_name", "") or "Billing")
            self._refresh_current_view(index)

    def _refresh_current_view(self, index: int) -> None:
        if index == 0:
            self._refresh_dashboard()
            return

        current = self._stack.currentWidget()
        if hasattr(current, "refresh"):
            current.refresh()

    def _setup_shortcuts(self) -> None:
        self._shortcuts = [
            QShortcut(QKeySequence("Ctrl+N"), self, lambda: self._nav_list.setCurrentRow(1)),
            QShortcut(QKeySequence("Ctrl+F"), self, self._focus_search),
            QShortcut(QKeySequence("F5"), self, self._refresh_active_view),
            QShortcut(QKeySequence("Ctrl+1"), self, lambda: self._nav_list.setCurrentRow(0)),
            QShortcut(QKeySequence("Ctrl+2"), self, lambda: self._nav_list.setCurrentRow(1)),
            QShortcut(QKeySequence("Ctrl+3"), self, lambda: self._nav_list.setCurrentRow(2)),
        ]

    def _focus_search(self) -> None:
        current = self._stack.currentWidget()
        for attr in ("customer_search_input", "search_input", "_customer_input", "_bill_number_input"):
            widget = getattr(current, attr, None)
            if widget is not None:
                widget.setFocus()
                return

    def _refresh_active_view(self) -> None:
        self._refresh_current_view(self._nav_list.currentRow())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._refresh_dashboard()

    def _refresh_dashboard(self) -> None:
        try:
            stats = self._billing_service.get_dashboard_stats()
        except Exception:
            return

        self._today_sales_value.setText(format_money(Decimal(stats.today_sales), self._currency_symbol))
        self._today_bills_value.setText(str(stats.today_bills_count))
        self._pending_amount_value.setText(
            format_money(Decimal(stats.pending_amount), self._currency_symbol)
        )
        self._pending_count_value.setText(str(stats.pending_count))
        self._today_customers_value.setText(str(stats.today_customers))

        with sorting_paused(self._recent_table):
            self._recent_table.setRowCount(len(stats.recent_bills))
            for row, bill in enumerate(stats.recent_bills):
                items = (
                    QTableWidgetItem(bill.bill_number or str(bill.id)),
                    QTableWidgetItem(bill.customer_name or ""),
                    DateItem(bill.bill_datetime),
                    MoneyItem(Decimal(bill.total or 0), self._currency_symbol),
                    status_item(bill.payment_status or ""),
                )
                for column, item in enumerate(items):
                    self._recent_table.setItem(row, column, item)

    def open_settings_window(self) -> None:
        self._nav_list.setCurrentRow(6)

    def open_customers_window(self) -> None:
        self._nav_list.setCurrentRow(2)

    def open_billing_window(self) -> None:
        self._nav_list.setCurrentRow(1)

    def open_reports_window(self) -> None:
        self._nav_list.setCurrentRow(4)

    def open_export_dialog(self) -> None:
        self._nav_list.setCurrentRow(5)

    def open_bill_history_window(self) -> None:
        self._nav_list.setCurrentRow(3)
