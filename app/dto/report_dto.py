"""Report DTOs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Dict, List, Tuple


@dataclass(frozen=True)
class StaffSales:
    """Paid sales of one staff member, before tax and after discount."""

    name: str
    bills: int
    sales: Decimal
    commission: Decimal


@dataclass(frozen=True)
class SalesReport:
    """Paid sales in a period. Cancelled bills are left out everywhere."""

    sales: Decimal
    bills: int
    average_bill: Decimal
    tax: Decimal
    unpaid: Decimal
    unpaid_bills: int
    timeline: List[Tuple[str, Decimal]]
    hours: Dict[int, int]
    services: List[Tuple[str, int, Decimal]]
    payments: List[Tuple[str, int, Decimal]]
    staff: List[StaffSales]


@dataclass(frozen=True)
class DayClosingData:
    """The cash count at the end of a day, and what the app expected then."""

    day: date
    opening: Decimal
    cash_sales: Decimal
    counted: Decimal
    note: str

    @property
    def expected(self) -> Decimal:
        return self.opening + self.cash_sales

    @property
    def difference(self) -> Decimal:
        return self.counted - self.expected
