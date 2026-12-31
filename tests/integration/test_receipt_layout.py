"""The look of the receipt: paper size, readable ink, long bills and what is due."""

from __future__ import annotations

import re
from decimal import Decimal

import pytest
from reportlab.lib.pagesizes import A4

from app.infrastructure import pdf_generator


@pytest.fixture
def printed(monkeypatch):
    lines: list[tuple[str, object]] = []
    original = pdf_generator.Paragraph
    monkeypatch.setattr(
        pdf_generator, "Paragraph", lambda text, style: lines.append((text, style)) or original(text, style)
    )
    return lines


def _pages(path: str) -> int:
    with open(path, "rb") as pdf:
        return len(re.findall(rb"/Type /Page\b", pdf.read()))


def test_receipt_is_a4(shop) -> None:
    path = shop.billing.generate_receipt(shop.sell((1, 1, "400")).id)
    with open(path, "rb") as pdf:
        box = re.search(rb"/MediaBox \[ ([\d. ]+) \]", pdf.read()).group(1).split()
    assert [round(float(n)) for n in box[2:]] == [round(n) for n in A4]


def test_every_word_is_dark_enough_to_read(shop, printed) -> None:
    shop.settings.set_setting("business_gstin", "33ABCDE1234F1Z5")
    shop.billing.generate_receipt(shop.sell((1, 1, "400"), tax="5").id)

    def light(channel: float) -> float:
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4

    assert printed
    for text, style in printed:
        ink = style.textColor
        brightness = 0.2126 * light(ink.red) + 0.7152 * light(ink.green) + 0.0722 * light(ink.blue)
        assert 1.05 / (brightness + 0.05) >= 4.5, text


def test_unpaid_bill_says_amount_due_and_a_paid_one_total(shop, printed) -> None:
    shop.billing.generate_receipt(shop.sell((1, 1, "400")).id)
    assert "Total" in [text for text, _ in printed][-6:] and "Amount due" not in [t for t, _ in printed]
    printed.clear()
    shop.billing.generate_receipt(shop.sell((1, 1, "400"), status="Pending").id)
    texts = [text for text, _ in printed]
    assert texts[texts.index("Amount due") + 1] == "\u20b9400.00"


def test_the_total_is_the_largest_amount(shop, printed) -> None:
    shop.billing.generate_receipt(shop.sell((1, 1, "400"), (2, 1, "600")).id)
    sizes = {text: style.fontSize for text, style in printed if text.startswith("\u20b9")}
    assert sizes.pop("\u20b91,000.00") > max(sizes.values())


def test_long_bill_repeats_the_headings(shop, printed, monkeypatch) -> None:
    made = []
    original = pdf_generator.Table
    monkeypatch.setattr(pdf_generator, "Table", lambda *a, **k: made.append(k) or original(*a, **k))
    path = shop.billing.generate_receipt(shop.sell(*[(1, 1, "10")] * 30).id)
    assert _pages(path) == 2
    assert any(k.get("repeatRows") == 1 for k in made)


def test_instagram_is_printed_once(shop, printed) -> None:
    shop.settings.set_setting("business_instagram", "@example")
    shop.billing.generate_receipt(shop.sell((1, 1, "400")).id)
    assert sum("@example" in text for text, _ in printed) == 1


def test_small_gst_receipt_with_code_fits_one_page(shop) -> None:
    shop.settings.set_setting("business_gstin", "33ABCDE1234F1Z5")
    shop.settings.set_setting("upi_id", "example@upi")
    bill = shop.sell((1, 1, "400"), (2, 1, "600"), tax="5", status="Pending", discount=str(Decimal("50")))
    assert _pages(shop.billing.generate_receipt(bill.id)) == 1
