"""What a GST receipt must show, and the UPI code on an unpaid one."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.exceptions.validation_errors import ValidationError
from app.infrastructure import pdf_generator, upi

GSTIN = "33ABCDE1234F1Z5"


@pytest.fixture
def printed(monkeypatch):
    lines: list[str] = []
    original = pdf_generator.Paragraph
    monkeypatch.setattr(
        pdf_generator, "Paragraph", lambda text, *a, **k: lines.append(text) or original(text, *a, **k)
    )
    return lines


@pytest.fixture
def codes(monkeypatch):
    made: list[str] = []
    original = pdf_generator.qr_drawing
    monkeypatch.setattr(
        pdf_generator, "qr_drawing", lambda text, size: made.append(text) or original(text, size)
    )
    return made


def test_registered_salon_prints_central_and_state_tax(shop, printed) -> None:
    shop.settings.set_setting("business_gstin", GSTIN)
    bill = shop.sell((1, 1, "2600"), discount="260", tax="5")
    shop.billing.generate_receipt(bill.id)

    assert "TAX INVOICE" in printed
    assert printed[printed.index("Taxable value") + 1] == "\u20b92,340.00"
    assert printed[printed.index("CGST (2.5%)") + 1] == "\u20b958.50"
    assert printed[printed.index("SGST (2.5%)") + 1] == "\u20b958.50"
    assert "Authorised signatory" in printed
    assert not any(line.startswith("Tax (") for line in printed)


def test_an_odd_paisa_is_not_lost_in_the_split() -> None:
    central, state = pdf_generator.split_gst(Decimal("0.33"))
    assert central + state == Decimal("0.33")


def test_unregistered_salon_prints_no_gst_lines(shop, printed) -> None:
    bill = shop.sell((1, 1, "400"))
    shop.billing.generate_receipt(bill.id)

    assert not any(word in line for line in printed for word in ("GST", "TAX INVOICE", "signatory"))


def test_service_code_comes_from_the_service_or_the_default(shop, printed) -> None:
    shop.settings.set_setting("default_sac_code", "999721")
    shop.catalog.update_service(2, "Manicure", None, Decimal("600"), 45, sac_code="999722")
    bill = shop.sell((1, 1, "400"), (2, 1, "600"))
    shop.billing.generate_receipt(bill.id)

    assert "SAC" in printed and "999721" in printed and "999722" in printed


def test_receipt_without_service_codes_has_no_empty_column(shop, printed) -> None:
    shop.billing.generate_receipt(shop.sell((1, 1, "400")).id)
    assert "SAC" not in printed


@pytest.mark.parametrize("code", ["99", "99972a", "999721999"])
def test_a_wrong_service_code_is_refused(shop, code) -> None:
    with pytest.raises(ValidationError):
        shop.catalog.create_service("Facial", None, Decimal("900"), None, sac_code=code)


def test_upi_link_has_the_exact_amount_and_safe_text() -> None:
    link = upi.upi_link("salon@okbank", "Asha & Co", Decimal("2457"), "INV-2026-0001")
    assert link == "upi://pay?pa=salon@okbank&pn=Asha%20%26%20Co&am=2457.00&cu=INR&tn=INV-2026-0001"


@pytest.mark.parametrize("address", ["", "salon", "salon@", "@bank", "a b@bank", "salon@bank&am=1"])
def test_wrong_upi_ids_are_refused(address) -> None:
    assert not upi.is_upi_id(address)


@pytest.mark.parametrize("address", ["salon@okbank", "98765.43210@ybl", "my-salon_1@hdfcbank"])
def test_real_looking_upi_ids_are_accepted(address) -> None:
    assert upi.is_upi_id(address)


def test_unpaid_receipt_has_a_code_to_pay(shop, codes) -> None:
    shop.settings.set_setting("upi_id", "salon@okbank")
    bill = shop.sell((1, 1, "400"), status="Pending")
    shop.billing.generate_receipt(bill.id)

    assert codes == [upi.upi_link("salon@okbank", "", Decimal("400"), bill.bill_number)]


def test_nothing_asks_for_money_twice(shop, codes) -> None:
    shop.billing.generate_receipt(shop.sell((1, 1, "400"), status="Pending").id)  # no UPI ID set
    shop.settings.set_setting("upi_id", "salon@okbank")
    shop.billing.generate_receipt(shop.sell((1, 1, "400")).id)  # paid
    cancelled = shop.sell((1, 1, "400"), status="Pending")
    shop.billing.cancel_bill(cancelled.id)
    shop.billing.generate_receipt(cancelled.id)
    shop.billing.generate_receipt(shop.sell((1, 1, "0"), status="Pending").id)  # nothing to pay

    assert codes == []


def test_code_on_screen_and_on_paper_is_the_same_pattern() -> None:
    modules = upi.qr_modules("upi://pay?pa=salon@okbank")
    assert len(modules) == len(modules[0]) >= 21
    assert all(modules[0][:7]) and not any(modules[7][:8])  # the corner square


@pytest.mark.parametrize("lines", [1, 5])
def test_unpaid_tax_invoice_fits_one_page(shop, lines) -> None:
    from pathlib import Path

    for key, value in (("business_gstin", GSTIN), ("upi_id", "salon@okbank"), ("business_name", "Salon"),
                       ("business_address", "12 Sample Street"), ("business_phone", "9000000000")):
        shop.settings.set_setting(key, value)
    bill = shop.sell(*[(1, 1, "400")] * lines, discount="10", tax="5", status="Pending")
    data = Path(shop.billing.generate_receipt(bill.id)).read_bytes()
    assert data.count(b"/Type /Page\n") == 1
