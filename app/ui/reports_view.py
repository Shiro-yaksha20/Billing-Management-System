"""Reports page: sales, staff, day closing and customers to call back."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..dto.report_dto import SalesReport
from ..exceptions.validation_errors import ValidationError
from ..services.customer_service import CustomerService
from ..services.notification_service import NotificationService
from ..services.report_service import ReportService
from ..services.settings_service import SettingsService
from .charts import BarChart
from .helpers import MoneyItem, add_stat_card, format_money, plain_number_validator, sorting_paused

CHOSEN = "Chosen dates"
PERIODS = ["Today", "This week", "This month", "Last month", "This year", CHOSEN]
CALL_BACK_TAB = 3


def period_dates(period: str, today: date) -> tuple[date, date]:
    """Return the first and the last day of a named period."""
    month = today.replace(day=1)
    if period == "Today":
        return today, today
    if period == "This week":
        return today - timedelta(days=today.weekday()), today
    if period == "Last month":
        last = month - timedelta(days=1)
        return last.replace(day=1), last
    if period == "This year":
        return today.replace(month=1, day=1), today
    return month, today


def _number_item(value: int) -> QTableWidgetItem:
    item = QTableWidgetItem()
    item.setData(Qt.ItemDataRole.DisplayRole, value)  # sorts as a number
    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return item


def _table(headers: list[str], numbers_from: int) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    for column in range(len(headers)):
        side = Qt.AlignmentFlag.AlignRight if column >= numbers_from else Qt.AlignmentFlag.AlignLeft
        table.horizontalHeaderItem(column).setTextAlignment(side | Qt.AlignmentFlag.AlignVCenter)
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    # Rows keep the order of the report until someone clicks a column to sort.
    table.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
    table.setSortingEnabled(True)
    table.verticalHeader().setVisible(False)
    table.setAlternatingRowColors(True)
    table.setMinimumHeight(170)
    return table


def _date_edit() -> QDateEdit:
    edit = QDateEdit()
    edit.setCalendarPopup(True)
    edit.setDisplayFormat("dd MMM yyyy")
    return edit


class ReportsView(QWidget):
    """Page with the sales figures of a period."""

    def __init__(
        self,
        report_service: ReportService,
        customer_service: CustomerService,
        notification_service: NotificationService,
        settings_service: SettingsService,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._report_service = report_service
        self._customer_service = customer_service
        self._notification_service = notification_service
        self._settings_service = settings_service
        self._currency = "\u20B9"
        self._today = date.today()

        layout = QVBoxLayout(self)
        layout.addWidget(self._build_period_row())
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_sales_tab(), "Sales")
        self.tabs.addTab(self._build_staff_tab(), "Staff")
        self.tabs.addTab(self._build_closing_tab(), "Day closing")
        self.tabs.addTab(self._build_call_back_tab(), "Call back")
        self.tabs.currentChanged.connect(
            lambda index: self._period_row.setVisible(index != CALL_BACK_TAB)
        )
        layout.addWidget(self.tabs, 1)

        self._apply_period()
        self.closing_date.setMaximumDate(self._today)
        self.closing_date.setDate(self._today)
        self._load_closing()
        self._load_away()

    def refresh(self) -> None:
        self._currency = self._settings_service.get_setting("currency_symbol", "\u20B9") or "\u20B9"
        if self._today != date.today():  # the app stayed open overnight
            self._today = date.today()
            self.closing_date.setMaximumDate(self._today)
            self.closing_date.setDate(self._today)
        self._apply_period()
        self._show_drawer()
        self._load_away()

    # Period and export

    def _build_period_row(self) -> QWidget:
        self._period_row = QWidget()
        row = QHBoxLayout(self._period_row)
        row.setContentsMargins(0, 0, 0, 0)
        self.period_combo = QComboBox()
        self.period_combo.addItems(PERIODS)
        self.period_combo.setCurrentText("This month")
        self.start_date, self.end_date = _date_edit(), _date_edit()
        self.export_button = QPushButton("Save as Excel")
        row.addWidget(self.period_combo)
        row.addWidget(self.start_date)
        row.addWidget(QLabel("to"))
        row.addWidget(self.end_date)
        row.addStretch(1)
        row.addWidget(self.export_button)
        self.period_combo.currentTextChanged.connect(self._apply_period)
        self.start_date.dateChanged.connect(self._dates_typed)
        self.end_date.dateChanged.connect(self._dates_typed)
        self.export_button.clicked.connect(self._export)
        return self._period_row

    def _apply_period(self) -> None:
        period = self.period_combo.currentText()
        if period != CHOSEN:
            for edit, day in zip((self.start_date, self.end_date), period_dates(period, self._today)):
                edit.blockSignals(True)
                edit.setDate(day)
                edit.blockSignals(False)
        self._load_period()

    def _dates_typed(self) -> None:
        self.period_combo.blockSignals(True)
        self.period_combo.setCurrentText(CHOSEN)
        self.period_combo.blockSignals(False)
        self._load_period()

    def _dates(self) -> tuple[date, date]:
        first, last = sorted((self.start_date.date().toPyDate(), self.end_date.date().toPyDate()))
        return first, last

    def _load_period(self) -> None:
        start, end = self._dates()
        report = self._report_service.sales_report(start, end)
        self._show_sales(report)
        self._fill(
            self.staff_table,
            [
                (QTableWidgetItem(row.name), _number_item(row.bills), self._money(row.sales),
                 self._money(row.commission))
                for row in report.staff
            ],
        )
        self._load_closings()

    def _export(self) -> None:
        start, end = self._dates()
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Report", f"report_{start}_{end}.xlsx", "Excel Files (*.xlsx)"
        )
        if not path:
            return
        if self._report_service.export_report(path, start, end):
            QMessageBox.information(self, "Report Saved", f"Report saved to:\n{path}")
        else:
            QMessageBox.warning(
                self, "Report Not Saved", "The report could not be saved. Is the file open in Excel?"
            )

    # Sales

    def _build_sales_tab(self) -> QWidget:
        content = QWidget()
        layout = QVBoxLayout(content)
        titles = {
            "sales": "Paid sales",
            "bills": "Paid bills",
            "average": "Average bill",
            "tax": "Tax in sales",
            "unpaid": "Unpaid",
        }
        rows = QHBoxLayout(), QHBoxLayout()  # two rows, so large amounts fit a small window
        self.cards = {
            key: add_stat_card(rows[number > 2], title, "")
            for number, (key, title) in enumerate(titles.items())
        }
        for cards in rows:
            layout.addLayout(cards)

        self.sales_chart = BarChart(lambda value: format_money(Decimal(str(value)), self._currency))
        self._sales_group = self._group("Sales by day", self.sales_chart)
        layout.addWidget(self._sales_group)

        row = QHBoxLayout()
        self.hours_chart = BarChart(lambda value: f"{value:.0f} {'bill' if value == 1 else 'bills'}")
        self.payments_table = _table(["Method", "Bills", "Amount"], 1)
        row.addWidget(self._group("Busy hours (bills)", self.hours_chart), 3)
        row.addWidget(self._group("Payments", self.payments_table), 2)
        layout.addLayout(row)

        self.services_table = _table(["Service", "Times sold", "Before discount and tax"], 1)
        self.services_table.setMinimumHeight(230)
        layout.addWidget(self._group("Best services", self.services_table))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        return scroll

    def _show_sales(self, report: SalesReport) -> None:
        self.cards["sales"].setText(format_money(report.sales, self._currency))
        self.cards["bills"].setText(str(report.bills))
        self.cards["average"].setText(format_money(report.average_bill, self._currency))
        self.cards["tax"].setText(format_money(report.tax, self._currency))
        self.cards["unpaid"].setText(format_money(report.unpaid, self._currency))
        by_day = report.timeline[0][0][0].isdigit()
        self._sales_group.setTitle("Sales by day" if by_day else "Sales by month")
        self.sales_chart.set_points(
            [
                (label, label.split()[0] if len(report.timeline) > 7 else label.rsplit(" ", 1)[0], float(total))
                for label, total in report.timeline
            ]
        )
        hours = range(min(report.hours, default=0), max(report.hours, default=0) + 1)
        self.hours_chart.set_points(
            [(f"{hour}:00 to {hour + 1}:00", f"{hour}:00", report.hours.get(hour, 0)) for hour in hours]
        )
        for table, rows in ((self.services_table, report.services), (self.payments_table, report.payments)):
            self._fill(
                table,
                [(QTableWidgetItem(name), _number_item(count), self._money(total)) for name, count, total in rows],
            )

    # Staff

    def _build_staff_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        note = QLabel(
            "Commission is counted on paid bills, after discount and before tax. "
            "Set each person's rate in Settings > Staff."
        )
        note.setWordWrap(True)
        self.staff_table = _table(["Staff", "Paid bills", "Sales before tax", "Commission"], 1)
        layout.addWidget(note)
        layout.addWidget(self.staff_table, 1)
        return page

    # Day closing

    def _build_closing_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.closing_date = _date_edit()
        self.takings_label = QLabel()
        self.takings_label.setWordWrap(True)
        self.opening_input, self.counted_input = QLineEdit(), QLineEdit()
        for field in (self.opening_input, self.counted_input):
            field.setValidator(plain_number_validator(99999999.99, self))
            field.textChanged.connect(self._show_drawer)
        self.opening_input.setPlaceholderText("0")
        self.expected_label, self.difference_label = QLabel(), QLabel()
        self.note_input = QLineEdit()
        self.save_closing_button = QPushButton("Save Day Closing")
        self.save_closing_button.setObjectName("btn_primary")
        form.addRow("Day:", self.closing_date)
        form.addRow("Money received:", self.takings_label)
        form.addRow("Cash at opening:", self.opening_input)
        form.addRow("Should be in drawer:", self.expected_label)
        form.addRow("Cash counted:", self.counted_input)
        form.addRow("Difference:", self.difference_label)
        form.addRow("Note:", self.note_input)
        layout.addLayout(form)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.save_closing_button)
        layout.addLayout(buttons)
        self.closings_table = _table(["Day", "Expected", "Counted", "Difference", "Note"], 1)
        self.closings_table.horizontalHeaderItem(4).setTextAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        layout.addWidget(self.closings_table, 1)
        self.closing_date.dateChanged.connect(self._load_closing)
        self.save_closing_button.clicked.connect(self._save_closing)
        return page

    def _load_closing(self) -> None:
        saved = self._report_service.get_closing(self.closing_date.date().toPyDate())
        self.opening_input.setText(str(saved.opening) if saved else "")
        self.counted_input.setText(str(saved.counted) if saved else "")
        self.note_input.setText(saved.note if saved else "")
        self._show_drawer()

    def _show_drawer(self) -> None:
        takings = self._report_service.day_takings(self.closing_date.date().toPyDate())
        parts = [f"{method} {format_money(total, self._currency)}" for method, total in takings.items()]
        self.takings_label.setText(", ".join(parts) or "Nothing yet")
        expected = self._amount(self.opening_input) + takings.get("Cash", Decimal("0"))
        self.expected_label.setText(format_money(expected, self._currency))
        if not self.counted_input.text().strip():
            self.difference_label.setText("Count the cash first")
            return
        difference = self._amount(self.counted_input) - expected
        words = "Short by" if difference < 0 else "Over by"
        self.difference_label.setText(
            f"{words} {format_money(abs(difference), self._currency)}" if difference else "None, it matches"
        )

    def _save_closing(self) -> None:
        if not self.counted_input.text().strip():
            QMessageBox.warning(self, "No Cash Count", "Please count the cash and type the amount.")
            return
        day = self.closing_date.date().toPyDate()
        try:
            self._report_service.close_day(
                day, self._amount(self.opening_input), self._amount(self.counted_input), self.note_input.text()
            )
        except ValidationError as exc:
            QMessageBox.warning(self, "Not Saved", str(exc))
            return
        self._load_closings()
        QMessageBox.information(self, "Day Closed", f"Cash count for {day:%d %b %Y} saved.")

    def _load_closings(self) -> None:
        closings = self._report_service.list_closings(*self._dates())
        self._fill(
            self.closings_table,
            [
                (QTableWidgetItem(f"{c.day:%Y-%m-%d}"), self._money(c.expected), self._money(c.counted),
                 self._money(c.difference), QTableWidgetItem(c.note))
                for c in reversed(closings)
            ],
        )

    @staticmethod
    def _amount(field: QLineEdit) -> Decimal:
        try:
            return Decimal(field.text().strip() or "0")
        except InvalidOperation:
            return Decimal("0")

    # Call back

    def _build_call_back_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        row = QHBoxLayout()
        self.away_days = QSpinBox()
        self.away_days.setRange(1, 3650)
        self.away_days.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.away_days.setFixedWidth(64)
        self.away_days.setValue(60)
        self.message_button = QPushButton("Write on WhatsApp")
        self.message_button.setObjectName("btn_primary")
        row.addWidget(QLabel("Not seen for"))
        row.addWidget(self.away_days)
        row.addWidget(QLabel("days or more"))
        row.addStretch(1)
        row.addWidget(self.message_button)
        layout.addLayout(row)
        self.away_table = _table(["Customer", "Phone", "Last visit", "Days ago"], 3)
        layout.addWidget(self.away_table, 1)
        note = QLabel("This opens WhatsApp with a message ready. Nothing is sent until you press send there.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.away_days.valueChanged.connect(self._load_away)
        self.message_button.clicked.connect(self._write_message)
        return page

    def _load_away(self) -> None:
        self._fill(
            self.away_table,
            [
                (QTableWidgetItem(c.name), QTableWidgetItem(c.phone),
                 QTableWidgetItem(f"{c.last_visit_at:%Y-%m-%d}"),
                 _number_item((self._today - c.last_visit_at.date()).days))
                for c in self._customer_service.customers_away(self.away_days.value())
            ],
        )

    def _write_message(self) -> None:
        row = self.away_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "No Customer Selected", "Please select a customer.")
            return
        link = self._notification_service.call_back_link(
            self.away_table.item(row, 1).text(), self.away_table.item(row, 0).text()
        )
        if not QDesktopServices.openUrl(QUrl(link)):
            QMessageBox.warning(self, "WhatsApp Not Opened", "No browser could be opened for WhatsApp.")

    # Shared

    @staticmethod
    def _group(title: str, widget: QWidget) -> QGroupBox:
        group = QGroupBox(title)
        QVBoxLayout(group).addWidget(widget)
        return group

    def _money(self, amount: Decimal) -> MoneyItem:
        return MoneyItem(amount, self._currency)

    @staticmethod
    def _fill(table: QTableWidget, rows: list[tuple]) -> None:
        table.setCurrentItem(None)
        with sorting_paused(table):
            table.setRowCount(len(rows))
            for row, items in enumerate(rows):
                for column, item in enumerate(items):
                    table.setItem(row, column, item)
