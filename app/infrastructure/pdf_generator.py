"""PDF generation utilities for receipt creation."""

from __future__ import annotations

import os
import re
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable,
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
)

from ..constants import ASSETS_DIR, RECEIPTS_DIR
from ..dto.receipt_dto import ReceiptData
from .logging import logger
from .upi import qr_drawing, upi_link

if TYPE_CHECKING:
    from ..services.settings_service import SettingsService

try:
    pdfmetrics.registerFont(TTFont("DejaVuSans", str(ASSETS_DIR / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("DejaVuSans-Bold", str(ASSETS_DIR / "DejaVuSans-Bold.ttf")))
    DEFAULT_FONT, BOLD_FONT = "DejaVuSans", "DejaVuSans-Bold"
except Exception:
    DEFAULT_FONT, BOLD_FONT = "Helvetica", "Helvetica-Bold"

# The app's own colours, dark enough to read on paper
INK = colors.HexColor("#2B2438")
SOFT = colors.HexColor("#574D69")
ACCENT = colors.HexColor("#6B5594")
HAIRLINE = colors.HexColor("#D6CCE4")

WIDTH = A4[0] - 1.2 * inch - 12  # ReportLab keeps 6 points free on each side


def _build_styles():
    """Create all paragraph styles used in the receipt."""
    def style(name, size, leading, color=INK, font=DEFAULT_FONT, align=0, **more):
        return ParagraphStyle(
            name, fontName=font, fontSize=size, leading=leading, textColor=color, alignment=align, **more
        )

    return {
        "business_name": style("BusinessName", 19, 24, font=BOLD_FONT, spaceAfter=3),
        "business_sub": style("BusinessSub", 9, 13, SOFT),
        "document_title": style("DocumentTitle", 10, 14, ACCENT, BOLD_FONT, TA_RIGHT),
        "document_number": style("DocumentNumber", 12, 17, font=BOLD_FONT, align=TA_RIGHT),
        "document_date": style("DocumentDate", 9, 13, SOFT, align=TA_RIGHT),
        "label": style("Label", 8.5, 12, SOFT),
        "label_right": style("LabelRight", 8.5, 12, SOFT, align=TA_RIGHT),
        "value": style("Value", 9.5, 14),
        "value_right": style("ValueRight", 9.5, 14, align=TA_RIGHT),
        "total_label": style("TotalLabel", 11, 22, font=BOLD_FONT),
        "total_value": style("TotalValue", 17, 22, ACCENT, BOLD_FONT, TA_RIGHT),
        "preview_banner": style("PreviewBanner", 12, 16, colors.HexColor("#A63A3A"), BOLD_FONT, TA_CENTER),
    }


def _divider(color=INK, thickness=1):
    """Return a horizontal rule flowable."""
    return HRFlowable(
        width="100%", thickness=thickness,
        color=color, spaceAfter=10, spaceBefore=10,
    )


def _columns(cells: list, widths: list) -> Table:
    """Set blocks of text side by side, level at the top and flush with the margins."""
    return Table([cells], colWidths=widths, style=[
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ])


def _text(value: object) -> str:
    """Escape a value for Paragraph, which reads its text as markup."""
    return escape(str(value or "")).replace("\n", "<br/>")


def _percent(value: Decimal) -> str:
    """Write 18.00 as 18 and 2.50 as 2.5."""
    return re.sub(r"\.?0+$", "", f"{value:.2f}")


def split_gst(tax_amount: Decimal) -> tuple[Decimal, Decimal]:
    """Split the tax into its central and state halves, which add up to the whole."""
    central = (tax_amount / 2).quantize(Decimal("0.01"))
    return central, tax_amount - central


def _logo(path: str | None) -> Image | None:
    """Return the logo at a size that fits the header, or None if it cannot be read."""
    if not path or not os.path.exists(path):
        return None
    try:
        width, height = ImageReader(path).getSize()
        scale = min(2.4 * inch / width, 0.9 * inch / height)
        return Image(path, width=width * scale, height=height * scale, hAlign="LEFT")
    except Exception as exc:
        logger.warning("Logo left out of the receipt: %s", exc)
        return None


def generate_receipt_pdf(
    receipt: ReceiptData,
    settings_service: SettingsService,
    is_preview: bool = False,
) -> str:
    """Generate a PDF receipt for the given receipt data and return the path."""
    if not os.path.exists(RECEIPTS_DIR):
        os.makedirs(RECEIPTS_DIR)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"receipt_{receipt.bill_id}_{timestamp}.pdf"
    file_path = os.path.join(RECEIPTS_DIR, filename)

    if os.path.exists(file_path):
        logger.warning("PDF already exists: %s, appending counter", file_path)
        counter = 1
        while os.path.exists(file_path):
            filename = f"receipt_{receipt.bill_id}_{timestamp}_{counter}.pdf"
            file_path = os.path.join(RECEIPTS_DIR, filename)
            counter += 1

    temp_path = file_path + ".tmp"
    try:
        doc = SimpleDocTemplate(
            temp_path,
            pagesize=A4,
            leftMargin=0.6 * inch,
            rightMargin=0.6 * inch,
            topMargin=0.5 * inch,
            bottomMargin=0.5 * inch,
        )
    except Exception as exc:
        raise IOError(f"Failed to create PDF document: {exc}")

    s = _build_styles()
    story = []

    currency_symbol = settings_service.get_setting("currency_symbol", "\u20B9") or "\u20B9"

    def _money(value: Decimal | None) -> str:
        amount = value if value is not None else Decimal("0")
        return _text(f"{currency_symbol}{amount:,.2f}")

    # ── Preview banner ──────────────────────────────────────────────
    if is_preview:
        story.append(Paragraph("PREVIEW — NOT A RECEIPT", s["preview_banner"]))
        story.append(_divider(colors.HexColor("#A63A3A")))

    # ── Business header ─────────────────────────────────────────────
    business_name = settings_service.get_setting("business_name", "") or "Receipt"
    business_address = settings_service.get_setting("business_address", "")
    business_phone = settings_service.get_setting("business_phone", "")
    tagline = settings_service.get_setting("business_tagline", "")
    instagram = settings_service.get_setting("business_instagram", "")
    gstin = settings_service.get_setting("business_gstin", "")

    is_tax_invoice = bool(gstin) and (receipt.tax_amount or Decimal("0")) > 0
    is_unpaid = receipt.payment_status == "Pending"

    seller = []
    logo = _logo(settings_service.get_setting("business_logo_path", ""))
    if logo:
        seller.extend([logo, Spacer(1, 6)])
    seller.append(Paragraph(_text(business_name), s["business_name"]))
    contact = "   ".join(part for part in (business_phone and f"Phone: {business_phone}", instagram) if part)
    for line in (tagline, business_address, contact, gstin and f"GSTIN: {gstin}"):
        if line:
            seller.append(Paragraph(_text(line), s["business_sub"]))
    document = [
        Paragraph("TAX INVOICE" if is_tax_invoice else "RECEIPT", s["document_title"]),
        Paragraph(_text(receipt.bill_number or receipt.bill_id), s["document_number"]),
        Paragraph(receipt.bill_datetime.strftime("%d %b %Y, %I:%M %p"), s["document_date"]),
    ]
    story.append(_columns([seller, document], [WIDTH * 0.64, WIDTH * 0.36]))
    story.append(_divider())

    # ── Customer, staff and payment ─────────────────────────────────
    payment = " \u00b7 ".join(part for part in (receipt.payment_method, receipt.payment_status) if part)
    details = [
        ("Customer", receipt.customer_name, receipt.customer_phone),
        ("Served by", receipt.staff_name, ""),
        ("Payment", payment, receipt.transaction_id and f"ID: {receipt.transaction_id}"),
    ]
    story.append(_columns(
        [
            [Paragraph(label, s["label"]), Paragraph(_text(value), s["value"])]
            + ([Paragraph(_text(extra), s["label"])] if extra else [])
            for label, value, extra in details
        ],
        [WIDTH * 0.4, WIDTH * 0.27, WIDTH * 0.33],
    ))
    story.append(Spacer(1, 18))

    # ── Services table ──────────────────────────────────────────────
    # Header row
    header = [
        Paragraph("Service", s["label"]),
        Paragraph("Qty", s["label_right"]),
        Paragraph("Price", s["label_right"]),
        Paragraph("Total", s["label_right"]),
    ]
    default_code = settings_service.get_setting("default_sac_code", "")
    codes = [item.sac_code or default_code for item in receipt.items]
    if any(codes):
        header.insert(1, Paragraph("SAC", s["label"]))
    data = [header]

    for item, code in zip(receipt.items, codes):
        svc_name = item.display_name or item.service_name
        if item.variant and item.variant not in svc_name:
            svc_name = f"{svc_name} ({item.variant})"
        if item.prepaid:
            svc_name = f"{svc_name} (prepaid visit)"
        row = [
            Paragraph(_text(svc_name), s["value"]),
            Paragraph(str(item.quantity), s["value_right"]),
            Paragraph(_money(item.unit_price), s["value_right"]),
            Paragraph(_money(item.line_total), s["value_right"]),
        ]
        if any(codes):
            row.insert(1, Paragraph(_text(code), s["value"]))
        data.append(row)

    col_widths = [0.52, 0.1, 0.19, 0.19]
    if any(codes):
        col_widths = [0.4, 0.13, 0.09, 0.19, 0.19]
    last = len(data) - 1
    story.append(Table(data, colWidths=[WIDTH * part for part in col_widths], repeatRows=1, style=[
        ("LEFTPADDING", (0, 0), (0, -1), 0),
        ("RIGHTPADDING", (-1, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, 0), 0),
        ("TOPPADDING", (0, 1), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.75, INK),
        ("LINEBELOW", (0, 1), (-1, last), 0.5, HAIRLINE),
    ]))
    story.append(Spacer(1, 14))

    # ── Totals summary (right-aligned) ──────────────────────────────
    sums = [("Subtotal", _money(receipt.subtotal))]
    if (receipt.discount_amount or Decimal("0")) > Decimal("0"):
        sums.append(("Discount", f"\u2212{_money(receipt.discount_amount)}"))

    tax_pct = receipt.tax_percent or Decimal("0")
    tax_lines = [(f"Tax ({_percent(tax_pct)}%)", receipt.tax_amount)]
    if is_tax_invoice:
        # A salon visit is taxed where it happens, so it is always central plus state tax.
        half = re.sub(r"\.?0+$", "", f"{tax_pct / 2:.3f}")
        central, state = split_gst(receipt.tax_amount)
        tax_lines = [
            ("Taxable value", receipt.subtotal - (receipt.discount_amount or Decimal("0"))),
            (f"CGST ({half}%)", central),
            (f"SGST ({half}%)", state),
        ]
    sums.extend((label, _money(amount)) for label, amount in tax_lines)
    totals_data = [[Paragraph(label, s["label"]), Paragraph(amount, s["value_right"])] for label, amount in sums]
    totals_data.append([
        Paragraph("Amount due" if is_unpaid else "Total", s["total_label"]),
        Paragraph(_money(receipt.total), s["total_value"]),
    ])
    totals_table = Table(totals_data, colWidths=[WIDTH * 0.2, WIDTH * 0.26], style=[
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, -2), (-1, -2), 9),
        ("LINEABOVE", (0, -1), (-1, -1), 0.75, INK),
        # The label and the larger figure stand on one line.
        ("VALIGN", (0, -1), (-1, -1), "TOP"),
        ("TOPPADDING", (0, -1), (0, -1), 14),
        ("TOPPADDING", (1, -1), (1, -1), 8),
    ])
    payment_code = []
    upi_id = settings_service.get_setting("upi_id", "")
    if upi_id and is_unpaid and receipt.total > 0:
        note = "" if is_preview else receipt.bill_number or ""
        link = upi_link(
            upi_id, settings_service.get_setting("business_name", "") or "", receipt.total, note
        )
        payment_code = [
            qr_drawing(link, 1.4 * inch),
            Paragraph(f"Scan with any UPI app to pay {_money(receipt.total)}", s["label"]),
        ]
    # The payment code takes the empty space beside the totals.
    closing = [_columns([payment_code, totals_table], [WIDTH * 0.54, WIDTH * 0.46])]
    if is_tax_invoice:
        closing.extend([
            Spacer(1, 34),
            Paragraph(_text(f"For {business_name}"), s["value_right"]),
            Paragraph("Authorised signatory", s["label_right"]),
        ])
    story.append(KeepTogether(closing))
    story.append(Spacer(1, 14))

    # ── Footer ──────────────────────────────────────────────────────
    story.append(_divider(HAIRLINE, 0.5))
    footer_msg = settings_service.get_setting(
        "receipt_footer_message",
        settings_service.get_setting("thank_you_message", "Thank you for your visit!"),
    )
    thanks = [Paragraph(_text(footer_msg), s["value"])]
    review_link = settings_service.get_setting("google_review_link", "")
    if review_link:
        thanks.append(Paragraph(_text(f"Review us: {review_link}"), s["label"]))
    printed_on = Paragraph(f"Printed {datetime.now().strftime('%d %b %Y, %I:%M %p')}", s["label_right"])
    story.append(_columns([thanks, printed_on], [WIDTH * 0.64, WIDTH * 0.36]))

    # ── Build PDF ───────────────────────────────────────────────────
    try:
        doc.build(story)
        os.replace(temp_path, file_path)
        logger.info("PDF generated for bill %s at %s", receipt.bill_id, file_path)
        return file_path
    except Exception as exc:
        try:
            if os.path.exists(temp_path):
                os.remove(temp_path)
        except Exception:
            pass
        raise IOError(f"Failed to build PDF content: {exc}")
