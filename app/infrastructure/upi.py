"""UPI payment links and the QR codes that carry them."""

from __future__ import annotations

import re
from decimal import Decimal
from urllib.parse import quote

from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing


def is_upi_id(address: str) -> bool:
    """Tell whether this looks like name@bank."""
    return bool(re.fullmatch(r"[A-Za-z0-9.\-_]{2,256}@[A-Za-z][A-Za-z0-9]{1,63}", address))


def upi_link(upi_id: str, name: str, amount: Decimal, note: str = "") -> str:
    """Return the link a UPI app reads, with the amount filled in."""
    link = f"upi://pay?pa={upi_id}&pn={quote(name)}&am={amount:.2f}&cu=INR"
    return f"{link}&tn={quote(note)}" if note else link


def qr_modules(text: str) -> list[list[bool]]:
    """Return the dark and light squares of a QR code, row by row."""
    code = QrCodeWidget(text, barLevel="M").qr
    code.make()
    return [[bool(cell) for cell in row] for row in code.modules]


def qr_drawing(text: str, size: float) -> Drawing:
    """Return the QR code as a drawing for a PDF."""
    drawing = Drawing(size, size)
    # Flush with the text beside it: the page margin is the quiet zone on the left.
    drawing.transform = (1, 0, 0, 1, -4 * size / (len(qr_modules(text)) + 8), 0)
    drawing.add(QrCodeWidget(text, barLevel="M", barWidth=size, barHeight=size))
    return drawing
