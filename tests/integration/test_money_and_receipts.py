"""Amounts must add up, and receipts must show what the bill says."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import pytest
import requests

import app.services.notification_service as notification_module
from app.dto.bill_dto import BillItemInput, BillOptions
from app.dto.receipt_dto import ReceiptData, ReceiptItemData
from app.exceptions.validation_errors import ValidationError
from app.infrastructure import database as infra_db
from app.infrastructure import pdf_generator, whatsapp_client
from app.repositories import (
    BillRepository,
    CustomerRepository,
    SettingsRepository,
    StaffRepository,
)
from app.services import BillingService, NotificationService, ReportService, SettingsService


@pytest.fixture
def billing(sample_bill) -> BillingService:
    factory = infra_db.db_session
    return BillingService(
        BillRepository(factory),
        CustomerRepository(factory),
        StaffRepository(factory),
        SettingsService(SettingsRepository(factory)),
    )


def _options(**changes) -> BillOptions:
    values = dict(
        discount_type="percent",
        discount_value=Decimal("0"),
        tax_percent=Decimal("0"),
        payment_method="Cash",
        transaction_id=None,
        payment_status="Paid",
    )
    values.update(changes)
    return BillOptions(**values)


def test_total_is_the_sum_of_the_printed_parts(billing) -> None:
    items = [BillItemInput(1, 1, Decimal("99.99"))]
    bill = billing.create_bill(1, 1, items, _options(discount_value=Decimal("12.5"), tax_percent=Decimal("18")))
    saved = billing.get_bills(bill_number=bill.bill_number)[0]

    for row in (bill, saved):
        assert (row.discount_amount, row.tax_amount, row.total) == (
            Decimal("12.50"),
            Decimal("15.75"),
            Decimal("103.24"),
        )
        assert row.subtotal - row.discount_amount + row.tax_amount == row.total


@pytest.mark.parametrize("quantity,price", [(0, "10"), (-1, "10"), (1, "-10"), (1, "NaN"), (1, "Infinity")])
def test_impossible_items_are_refused(billing, quantity, price) -> None:
    with pytest.raises(ValidationError):
        billing.create_bill(1, 1, [BillItemInput(1, quantity, Decimal(price))], _options())


def test_unknown_payment_status_is_refused(billing) -> None:
    with pytest.raises(ValidationError):
        billing.create_bill(1, 1, [BillItemInput(1, 1, Decimal("1"))], _options(payment_status="paid?"))


def test_pending_bill_can_be_paid_and_cancelled(billing) -> None:
    bill = billing.create_bill(1, 1, [BillItemInput(1, 1, Decimal("70"))], _options(payment_status="Pending"))
    assert billing.mark_paid(bill.id)
    assert billing.get_bills(bill_number=bill.bill_number)[0].payment_status == "Paid"
    assert billing.cancel_bill(bill.id)
    with pytest.raises(ValidationError):
        billing.mark_paid(bill.id)


def _receipt(**changes) -> ReceiptData:
    values = dict(
        bill_id=1,
        bill_number="INV-1",
        bill_datetime=datetime(2026, 1, 2, 3, 4),
        subtotal=Decimal("100"),
        discount_amount=Decimal("0"),
        tax_percent=Decimal("2.5"),
        tax_amount=Decimal("2.5"),
        total=Decimal("102.5"),
        payment_method="Cash",
        payment_status="Paid",
        transaction_id=None,
        customer_name="Test",
        customer_phone="1",
        staff_name="S",
        items=[ReceiptItemData("Haircut", "Haircut (Short)", "Short", 1, Decimal("100"), Decimal("100"))],
    )
    values.update(changes)
    return ReceiptData(**values)


@pytest.fixture
def printed(monkeypatch):
    """Collect every line of text that goes on the receipt."""
    lines: list[str] = []
    original = pdf_generator.Paragraph

    def _paragraph(text, *args, **kwargs):
        made = original(text, *args, **kwargs)
        lines.append(made.getPlainText())
        return made

    monkeypatch.setattr(pdf_generator, "Paragraph", _paragraph)
    return lines


@pytest.mark.parametrize("name", ["A & B <Salon>", "Tom <b>", "</para>", "R&D"])
def test_receipt_with_signs_in_names(receipts_dir, settings_service, printed, name) -> None:
    settings_service.set_setting("business_name", name)
    settings_service.set_setting("business_address", name)
    pdf_generator.generate_receipt_pdf(_receipt(customer_name=name, staff_name=name), settings_service)

    assert printed.count(name) >= 3


def test_receipt_text_matches_the_bill(receipts_dir, settings_service, printed) -> None:
    pdf_generator.generate_receipt_pdf(_receipt(), settings_service)

    assert "Tax (2.5%)" in printed
    assert "Haircut (Short)" in printed
    assert not any("123 Business" in line or "555-1234" in line for line in printed)


def test_rupee_sign_is_in_the_receipt_font() -> None:
    from reportlab.pdfbase import pdfmetrics

    face = pdfmetrics.getFont(pdf_generator.DEFAULT_FONT).face
    assert ord("\u20b9") in getattr(face, "charToGlyph", {})


def test_logo_and_tagline_are_printed(receipts_dir, settings_service, printed, tmp_path) -> None:
    from PIL import Image

    logo = tmp_path / "logo.png"
    Image.new("RGB", (400, 100), "purple").save(logo)
    settings_service.set_setting("business_logo_path", str(logo))
    settings_service.set_setting("business_tagline", "Since 1990")
    path = pdf_generator.generate_receipt_pdf(_receipt(), settings_service)
    with open(path, "rb") as pdf:
        assert b"/Subtype /Image" in pdf.read()
    assert "Since 1990" in printed

    logo.write_bytes(b"broken")
    assert pdf_generator.generate_receipt_pdf(_receipt(), settings_service)


@pytest.mark.parametrize(
    "typed,sent",
    [
        ("9198765432", "919198765432"),
        ("98765 43210", "919876543210"),
        ("+91 98765 43210", "919876543210"),
        ("919876543210", "919876543210"),
        ("09876543210", "919876543210"),
        ("(98765) 43210", "919876543210"),
        ("+1 415 555 0100", "14155550100"),
    ],
)
def test_whatsapp_number(settings_service, monkeypatch, typed, sent) -> None:
    used = []
    monkeypatch.setattr(
        notification_module, "send_whatsapp_message", lambda phone, *a: (used.append(phone) or True, {})
    )
    NotificationService(settings_service).send_whatsapp_receipt(typed, "A", "1.00")
    assert used == [sent]


@pytest.mark.parametrize("template", ["Hi {name}", "100% {", "{total.x}", "{0}"])
def test_mistyped_message_template_is_reported(settings_service, monkeypatch, template) -> None:
    monkeypatch.setattr(notification_module, "send_whatsapp_message", lambda *a: pytest.fail("sent"))
    settings_service.set_setting("whatsapp_message_template", template)

    result = NotificationService(settings_service).send_whatsapp_receipt("9876543210", "A", "1")

    assert result.success is False
    assert "template" in result.error_message.lower()


def test_whatsapp_log_hides_the_number(settings_service, monkeypatch) -> None:
    logged = []

    class _Log:
        def info(self, message, *args):
            logged.append(message % args)

        error = info

    class _Response:
        status_code = 400
        text = "bad number 919876543210"

        def json(self):
            return {"error": {"message": "Bad number"}}

    monkeypatch.setattr(whatsapp_client, "logger", _Log())
    monkeypatch.setattr(settings_service, "get_secret", lambda key: "t")
    monkeypatch.setattr(requests, "post", lambda *a, **k: _Response())
    settings_service.set_setting("whatsapp_phone_id", "1")

    result = NotificationService(settings_service).send_whatsapp_receipt("9876543210", "A", "1")

    assert result.error_message == "Bad number"
    assert logged and not any("9876543210" in line for line in logged)


def test_excel_amounts_are_numbers_and_each_bill_counts_once(billing, tmp_path) -> None:
    from openpyxl import load_workbook

    items = [BillItemInput(1, 1, Decimal("10.50")), BillItemInput(1, 2, Decimal("20"))]
    billing.create_bill(1, 1, items, _options())
    path = tmp_path / "bills.xlsx"
    settings = SettingsService(SettingsRepository(infra_db.db_session))
    assert ReportService(BillRepository(infra_db.db_session), settings).export_bills(str(path))

    book = load_workbook(path)
    assert all(isinstance(row[10].value, (int, float)) for row in book.worksheets[0].iter_rows(min_row=2))
    totals = [row[-1].value for row in book["Bill totals"].iter_rows(min_row=2)]
    assert sorted(totals) == [50, 50.5]


def test_names_cannot_become_formulas(billing, tmp_path) -> None:
    from openpyxl import load_workbook

    with infra_db.db_session() as db:
        from app.models import Customer

        db.query(Customer).one().name = "=1+1"
    report = ReportService(
        BillRepository(infra_db.db_session), SettingsService(SettingsRepository(infra_db.db_session))
    )
    xlsx, csv_file = tmp_path / "a.xlsx", tmp_path / "a.csv"
    assert report.export_bills(str(xlsx)) and report.export_bills_csv(str(csv_file))

    assert load_workbook(xlsx).worksheets[0]["D2"].data_type == "s"
    assert "'=1+1" in csv_file.read_text(encoding="utf-8-sig")
    assert csv_file.read_bytes().startswith(b"\xef\xbb\xbf")


def test_approved_template_is_sent_when_named(settings_service, monkeypatch, tmp_path) -> None:
    import json

    sent = []

    class _Response:
        status_code = 200

        def json(self):
            return {"id": "media-1"}

    monkeypatch.setattr(settings_service, "get_secret", lambda key: "t")
    monkeypatch.setattr(requests, "post", lambda url, **k: sent.append((url, k.get("data"))) or _Response())
    for key, value in (("whatsapp_phone_id", "1"), ("whatsapp_template_name", "receipt"), ("business_name", "Salon")):
        settings_service.set_setting(key, value)
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"pdf")

    assert NotificationService(settings_service).send_whatsapp_receipt("9876543210", "Asha", "10.00", str(pdf)).success

    template = json.loads(sent[-1][1])["template"]
    header, body = template["components"]
    assert (template["name"], template["language"]) == ("receipt", {"code": "en"})
    assert header["parameters"][0]["document"]["id"] == "media-1"
    assert [p["text"] for p in body["parameters"]] == ["Asha", "Salon", "\u20b910.00"]


@pytest.mark.parametrize(
    "status,answer,ok,text",
    [
        (200, {"verified_name": "Salon", "display_phone_number": "+91 1"}, True, "Connected to Salon +91 1"),
        (401, {"error": {"message": "Token expired"}}, False, "Token expired"),
        (500, {}, False, "HTTP 500"),
    ],
)
def test_connection_check_asks_whatsapp(monkeypatch, status, answer, ok, text) -> None:
    class _Response:
        status_code = status

        def json(self):
            return answer

    monkeypatch.setattr(requests, "get", lambda *a, **k: _Response())
    assert whatsapp_client.check_connection("t", "1", "") == (ok, text)
