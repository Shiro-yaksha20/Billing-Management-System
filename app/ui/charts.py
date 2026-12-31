"""Painted widgets: a bar chart and a UPI code."""

from __future__ import annotations

from collections.abc import Callable
from math import ceil, floor, log10

from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath
from PyQt6.QtWidgets import QToolTip, QWidget

from ..infrastructure.upi import qr_modules
from .theme import COLORS

LEFT, RIGHT, TOP, BOTTOM = 56, 8, 12, 26
BAR_WIDTH = 24


def _tick_step(highest: float) -> float:
    """Return a round distance between at most five grid lines."""
    rough = max(highest, 1) / 4
    size = 10 ** floor(log10(rough))
    return max(1, next(size * n for n in (1, 2, 2.5, 5, 10) if size * n >= rough))


def _short(value: float) -> str:
    return f"{value / 1000:g}K" if value >= 10000 else f"{value:,.0f}"


class BarChart(QWidget):
    """One row of bars, with the exact figure of the bar under the mouse."""

    def __init__(self, describe: Callable[[float], str], parent=None) -> None:
        super().__init__(parent)
        self._describe = describe
        self._points: list[tuple[str, str, float]] = []
        self.setMinimumHeight(190)

    def set_points(self, points: list[tuple[str, str, float]]) -> None:
        """Each point is the full label, the short one under the bar, and the value."""
        self._points = points
        self.setAccessibleDescription(
            ", ".join(f"{label}: {self._describe(value)}" for label, _, value in points if value)
        )
        self.update()

    def values(self) -> list[float]:
        return [value for _, _, value in self._points]

    def _slot(self) -> float:
        return (self.width() - LEFT - RIGHT) / max(len(self._points), 1)

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            index = floor((event.pos().x() - LEFT) / self._slot())
            if 0 <= index < len(self._points):
                label, _, value = self._points[index]
                QToolTip.showText(event.globalPos(), f"{label}\n{self._describe(value)}", self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = painter.font()
        font.setPixelSize(12)
        painter.setFont(font)
        highest = max(self.values(), default=0)
        if highest <= 0:
            painter.setPen(QColor(COLORS["text_soft"]))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No paid bills in this period")
            return

        floor_y = self.height() - BOTTOM
        step = _tick_step(highest)
        top_value = step * ceil(highest / step)
        scale = (floor_y - TOP) / top_value
        for tick in range(round(top_value / step) + 1):
            y = round(floor_y - tick * step * scale) + 0.5
            painter.setPen(QColor(COLORS["border"]))
            painter.drawLine(QPointF(LEFT, y), QPointF(self.width() - RIGHT, y))
            painter.setPen(QColor(COLORS["text_soft"]))
            painter.drawText(
                QRectF(0, y - 9, LEFT - 8, 18),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                _short(tick * step),
            )

        slot = self._slot()
        width = min(BAR_WIDTH, slot - 2)
        metrics = painter.fontMetrics()
        widest = max(metrics.horizontalAdvance(short) for _, short, _ in self._points)
        every = ceil((widest + 8) / slot)
        for index, (_, short, value) in enumerate(self._points):
            middle = LEFT + slot * (index + 0.5)
            if index % every == 0:
                painter.setPen(QColor(COLORS["text_soft"]))
                box = QRectF(middle - widest, floor_y + 6, widest * 2, 18)
                painter.drawText(box, Qt.AlignmentFlag.AlignCenter, short)
            if value <= 0:
                continue
            height = max(value * scale, 2)
            radius = min(4, height, width / 2)
            bar = QPainterPath()
            bar.setFillRule(Qt.FillRule.WindingFill)
            bar.addRoundedRect(QRectF(middle - width / 2, floor_y - height, width, height), radius, radius)
            bar.addRect(QRectF(middle - width / 2, floor_y - height + radius, width, height - radius))
            painter.fillPath(bar, QColor(COLORS["accent"]))


class UpiCode(QWidget):
    """A UPI payment code. Black on white, as payment apps expect."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.link = ""
        self._modules: list[list[bool]] = []
        self.setFixedHeight(190)
        self.setMinimumWidth(190)
        self.setAccessibleName("UPI payment code")

    def show_link(self, link: str) -> None:
        if link != self.link:
            self.link = link
            self._modules = qr_modules(link) if link else []
            self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("white"))
        if not self._modules:
            return
        size = self.height() // (len(self._modules) + 8)  # four empty squares on every side
        left = (self.width() - size * len(self._modules)) // 2
        top = (self.height() - size * len(self._modules)) // 2
        for y, row in enumerate(self._modules):
            for x, dark in enumerate(row):
                if dark:
                    painter.fillRect(left + x * size, top + y * size, size, size, QColor("black"))
