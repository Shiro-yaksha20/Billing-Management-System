"""Sales figures, commission, day closing and customers to call back."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from app.exceptions.validation_errors import ValidationError

MAY = (date(2026, 5, 1), date(2026, 5, 31))


@pytest.fixture
def may(shop):
    """Three paid bills, one unpaid, one cancelled, and one from another month."""
    shop.sell((1, 2, "400"), when=datetime(2026, 5, 1, 10, 5), tax="5", discount="100")  # 735
    shop.sell((2, 1, "600"), when=datetime(2026, 5, 1, 17, 0), method="UPI", stylist=2)
    shop.sell((1, 1, "400"), when=datetime(2026, 5, 31, 23, 59, 59), customer=2)
    shop.sell((1, 1, "400"), when=datetime(2026, 5, 9, 17, 30), status="Pending")
    cancelled = shop.sell((2, 1, "600"), when=datetime(2026, 5, 9, 12, 0))
    shop.billing.cancel_bill(cancelled.id)
    shop.sell((2, 1, "600"), when=datetime(2026, 6, 1, 0, 0))
    return shop


def test_month_totals_leave_out_unpaid_and_cancelled_bills(may) -> None:
    report = may.reports.sales_report(*MAY)

    assert (report.sales, report.bills, report.tax) == (Decimal("1735.00"), 3, Decimal("35.00"))
    assert report.average_bill == Decimal("578.33")
    assert (report.unpaid, report.unpaid_bills) == (Decimal("400.00"), 1)


def test_every_day_of_a_month_is_on_the_chart(may) -> None:
    points = may.reports.sales_report(*MAY).timeline

    assert len(points) == 31
    assert points[0] == ("1 May 2026", Decimal("1335.00"))
    assert points[1][1] == 0
    assert points[-1] == ("31 May 2026", Decimal("400.00"))


def test_a_long_period_is_shown_by_month(may) -> None:
    points = may.reports.sales_report(date(2026, 4, 15), date(2026, 6, 30)).timeline

    assert points == [
        ("Apr 2026", Decimal("0")),
        ("May 2026", Decimal("1735.00")),
        ("Jun 2026", Decimal("600.00")),
    ]


def test_services_payments_and_hours(may) -> None:
    report = may.reports.sales_report(*MAY)

    assert report.services == [("Haircut", 3, Decimal("1200.00")), ("Manicure", 1, Decimal("600.00"))]
    assert report.payments == [("Cash", 2, Decimal("1135.00")), ("UPI", 1, Decimal("600.00"))]
    assert report.hours == {10: 1, 17: 1, 23: 1}


def test_empty_period(shop) -> None:
    report = shop.reports.sales_report(*MAY)
    assert (report.sales, report.bills, report.average_bill) == (0, 0, 0)
    assert report.services == report.payments == report.staff == []


def test_period_the_wrong_way_round_is_refused(shop) -> None:
    with pytest.raises(ValidationError):
        shop.reports.sales_report(MAY[1], MAY[0])


def test_commission_is_counted_before_tax_and_after_discount(shop) -> None:
    shop.staff.update_staff(1, "Kavya", None, None, commission_percent=Decimal("12.5"))
    shop.sell((1, 2, "400"), when=datetime(2026, 5, 1, 10, 0), tax="5", discount="100")
    shop.sell((1, 1, "400"), when=datetime(2026, 5, 2, 10, 0), status="Pending")
    shop.sell((2, 1, "600"), when=datetime(2026, 5, 3, 10, 0), stylist=2)

    rows = {row.name: row for row in shop.reports.sales_report(*MAY).staff}
    assert (rows["Kavya"].bills, rows["Kavya"].sales) == (1, Decimal("700.00"))
    assert rows["Kavya"].commission == Decimal("87.50")
    assert rows["Ravi"].commission == 0


def test_a_new_rate_does_not_change_bills_already_made(shop) -> None:
    may_first = datetime(2026, 5, 1, 10, 0)
    shop.sell((1, 1, "400"), when=may_first)  # before any rate was set
    shop.staff.update_staff(1, "Kavya", None, None, commission_percent=Decimal("10"))
    shop.sell((1, 1, "400"), when=may_first)
    shop.staff.update_staff(1, "Kavya", None, None, commission_percent=Decimal("50"))

    # The bill without a rate takes today's rate; the other one keeps its 10%.
    assert shop.reports.sales_report(*MAY).staff[0].commission == Decimal("240.00")


@pytest.mark.parametrize("rate", ["-1", "100.01", "NaN"])
def test_impossible_commission_is_refused(shop, rate) -> None:
    with pytest.raises(ValidationError):
        shop.staff.create_staff("New", None, None, commission_percent=Decimal(rate))


def test_day_takings_follow_the_day_the_money_came_in(shop) -> None:
    today = date.today()
    unpaid = shop.sell((1, 1, "400"), when=datetime.now() - timedelta(days=3), status="Pending", method="UPI")
    shop.sell((2, 1, "600"))
    assert shop.reports.day_takings(today) == {"Cash": Decimal("600.00")}

    shop.billing.mark_paid(unpaid.id, "Cash")
    assert shop.reports.day_takings(today) == {"Cash": Decimal("1000.00")}


def test_closing_a_day_compares_the_drawer(shop) -> None:
    today = date.today()
    shop.sell((1, 1, "400"))
    shop.sell((2, 1, "600"), method="Card")
    closing = shop.reports.close_day(today, opening=Decimal("500"), counted=Decimal("880"), note=" tea ")

    assert (closing.cash_sales, closing.expected, closing.difference) == (400, 900, Decimal("-20"))
    assert closing.note == "tea"
    assert shop.reports.get_closing(today) == closing
    assert shop.reports.get_closing(today - timedelta(days=1)) is None


def test_closing_again_replaces_the_first_count(shop) -> None:
    today = date.today()
    shop.reports.close_day(today, Decimal("0"), Decimal("10"), "")
    shop.reports.close_day(today, Decimal("0"), Decimal("0"), "")

    assert shop.reports.get_closing(today).difference == 0
    assert len(shop.reports.list_closings(today, today)) == 1


@pytest.mark.parametrize("opening,counted", [("-1", "0"), ("0", "-1"), ("NaN", "0"), ("0", "Infinity")])
def test_impossible_cash_amounts_are_refused(shop, opening, counted) -> None:
    with pytest.raises(ValidationError):
        shop.reports.close_day(date.today(), Decimal(opening), Decimal(counted), "")


def test_report_workbook_has_every_table(may, tmp_path) -> None:
    may.staff.update_staff(1, "=1+1", None, None, commission_percent=Decimal("10"))
    may.reports.close_day(date(2026, 5, 1), Decimal("0"), Decimal("735"), "")
    path = tmp_path / "report.xlsx"
    assert may.reports.export_report(str(path), *MAY)

    book = load_workbook(path)
    assert book.sheetnames == ["Summary", "Sales", "Services", "Payments", "Staff", "Day closing"]
    assert book["Summary"]["B2"].value == 1735
    name = next(cell for cell in book["Staff"]["A"] if cell.value == "=1+1")
    assert name.data_type == "s"
    assert book["Day closing"].max_row == 2


def test_customers_who_stopped_coming(shop) -> None:
    now = datetime.now()
    shop.sell((1, 1, "400"), customer=1, when=now - timedelta(days=61))
    shop.sell((1, 1, "400"), customer=2, when=now - timedelta(days=59))
    shop.customers.create_customer("Never came", "9000000009", None)

    assert [c.name for c in shop.customers.customers_away(60)] == ["Asha"]
    assert [c.name for c in shop.customers.customers_away(30)] == ["Meena", "Asha"]


def test_call_back_link_opens_a_ready_message(shop) -> None:
    shop.settings.set_setting("business_name", "Glow & Co")
    link = shop.messages.call_back_link("98765 43210", "Asha")

    assert link.startswith("https://wa.me/919876543210?text=Hi%20Asha")
    assert "Glow%20%26%20Co" in link
