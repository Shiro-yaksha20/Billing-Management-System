"""Bill repository for bill data access."""

from __future__ import annotations

from contextlib import AbstractContextManager
from datetime import date, datetime
from decimal import Decimal
from typing import Callable, Iterable, Optional

from sqlalchemy import func, text
from sqlalchemy.orm import Session, selectinload

from .base_repository import BaseRepository
from .utils import escape_like
from ..models import Bill, BillItem, Customer, Service, Staff

SessionFactory = Callable[[], AbstractContextManager[Session]]


class BillRepository(BaseRepository[Bill]):
    """Repository for bill CRUD and query operations."""

    def __init__(self, session_factory: SessionFactory) -> None:
        super().__init__(session_factory, Bill)

    def get_by_bill_number(self, bill_number: str) -> Optional[Bill]:
        with self._session_factory() as db:
            return db.query(Bill).filter(Bill.bill_number == bill_number).first()

    def list_by_customer(self, customer_id: int) -> Iterable[Bill]:
        with self._session_factory() as db:
            return (
                db.query(Bill)
                .options(selectinload(Bill.customer))
                .filter(Bill.customer_id == customer_id)
                .order_by(Bill.bill_datetime.desc())
                .all()
            )

    def find_recent(self, limit: int = 5) -> Iterable[Bill]:
        with self._session_factory() as db:
            return (
                db.query(Bill)
                .options(selectinload(Bill.customer))
                .order_by(Bill.bill_datetime.desc())
                .limit(limit)
                .all()
            )

    def find_by_date_range(self, start_date: datetime, end_date: datetime) -> Iterable[Bill]:
        with self._session_factory() as db:
            return (
                db.query(Bill)
                .options(selectinload(Bill.customer))
                .filter(Bill.bill_datetime >= start_date, Bill.bill_datetime <= end_date)
                .order_by(Bill.bill_datetime.desc())
                .all()
            )

    def search(
        self,
        bill_number: str | None = None,
        customer_name: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        payment_status: str | None = None,
        payment_method: str | None = None,
    ) -> Iterable[Bill]:
        with self._session_factory() as db:
            query = db.query(Bill).options(selectinload(Bill.customer))
            if bill_number:
                safe_bill_number = escape_like(bill_number)
                query = query.filter(Bill.bill_number.ilike(f"%{safe_bill_number}%", escape="\\"))
            if customer_name:
                safe_customer_name = escape_like(customer_name)
                query = query.join(Customer).filter(
                    Customer.name.ilike(f"%{safe_customer_name}%", escape="\\")
                )
            if start_date:
                query = query.filter(Bill.bill_datetime >= start_date)
            if end_date:
                query = query.filter(Bill.bill_datetime <= end_date)
            if payment_status:
                query = query.filter(Bill.payment_status == payment_status)
            if payment_method:
                query = query.filter(Bill.payment_method == payment_method)

            return query.order_by(Bill.bill_datetime.desc()).all()

    def update_bill_number(self, bill_id: int, bill_number: str) -> bool:
        with self._session_factory() as db:
            bill = db.query(Bill).filter(Bill.id == bill_id).first()
            if not bill:
                return False
            bill.bill_number = bill_number
            return True

    def update_whatsapp_status(
        self,
        bill_id: int,
        status: str,
        error: str | None = None,
    ) -> bool:
        with self._session_factory() as db:
            bill = db.query(Bill).filter(Bill.id == bill_id).first()
            if not bill:
                return False
            bill.whatsapp_status = status
            bill.whatsapp_last_error = error
            return True

    def update_pdf_path(self, bill_id: int, pdf_path: str) -> bool:
        with self._session_factory() as db:
            bill = db.query(Bill).filter(Bill.id == bill_id).first()
            if not bill:
                return False
            bill.pdf_path = pdf_path
            return True

    def update_payment_status(self, bill_id: int, payment_status: str) -> bool:
        """Update both bill status fields to keep legacy and new fields in sync."""
        with self._session_factory() as db:
            bill = db.query(Bill).filter(Bill.id == bill_id).first()
            if not bill:
                return False
            bill.payment_status = payment_status
            bill.status = payment_status
            bill.pdf_path = None  # the old receipt shows the old status
            if payment_status == "Paid":
                bill.paid_at = datetime.now()
            return True

    def update_payment_method(self, bill_id: int, payment_method: str) -> bool:
        with self._session_factory() as db:
            bill = db.query(Bill).filter(Bill.id == bill_id).first()
            if not bill:
                return False
            bill.payment_method = payment_method
            return True

    def get_with_details(self, bill_id: int) -> Bill | None:
        with self._session_factory() as db:
            return (
                db.query(Bill)
                .options(
                    selectinload(Bill.customer),
                    selectinload(Bill.staff),
                    selectinload(Bill.items).selectinload(BillItem.service),
                )
                .filter(Bill.id == bill_id)
                .first()
            )

    def find_for_export(
        self,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        customer_id: int | None = None,
    ) -> Iterable[Bill]:
        with self._session_factory() as db:
            query = db.query(Bill).options(
                selectinload(Bill.customer),
                selectinload(Bill.staff),
                selectinload(Bill.items).selectinload(BillItem.service),
            )
            if start_date:
                query = query.filter(Bill.bill_datetime >= start_date)
            if end_date:
                query = query.filter(Bill.bill_datetime <= end_date)
            if customer_id:
                query = query.filter(Bill.customer_id == customer_id)
            return query.order_by(Bill.bill_datetime.desc()).all()

    def get_daily_stats(self, target_date: date) -> dict:
        """Get today's sales, and everything still to collect from any day."""
        start = datetime.combine(target_date, datetime.min.time())
        end = datetime.combine(target_date, datetime.max.time())

        with self._session_factory() as db:
            result = db.execute(
                text(
                    """
                    SELECT
                        COUNT(CASE WHEN today THEN 1 END) AS total_bills,
                        COALESCE(SUM(CASE WHEN today AND payment_status = 'Paid' THEN total END), 0)
                            AS paid_total,
                        COALESCE(SUM(CASE WHEN payment_status = 'Pending' THEN total END), 0)
                            AS pending_total,
                        COUNT(CASE WHEN payment_status = 'Pending' THEN 1 END) AS pending_count,
                        COUNT(DISTINCT CASE WHEN today THEN customer_id END) AS unique_customers
                    FROM (
                        SELECT *, bill_datetime BETWEEN :start AND :end AS today
                        FROM bill
                        WHERE COALESCE(payment_status, 'Paid') != 'Cancelled'
                    )
                    """
                ),
                {"start": start, "end": end},
            ).fetchone()

            return {
                "total_bills": int(result[0] or 0),
                "paid_total": Decimal(str(result[1] or 0)).quantize(Decimal("0.01")),
                "pending_total": Decimal(str(result[2] or 0)).quantize(Decimal("0.01")),
                "pending_count": int(result[3] or 0),
                "unique_customers": int(result[4] or 0),
            }

    def get_sales(self, start: datetime, end: datetime) -> dict:
        """Add up the paid bills of a period in the ways a report shows them."""
        paid = (
            Bill.bill_datetime.between(start, end),
            func.coalesce(Bill.payment_status, "Paid") == "Paid",
        )
        count, total = func.count(Bill.id), func.sum(Bill.total)
        before_tax = func.coalesce(Bill.subtotal, 0) - func.coalesce(Bill.discount_amount, 0)
        rate = func.coalesce(Bill.commission_percent, Staff.commission_percent, 0)
        day = func.date(Bill.bill_datetime)
        hour = func.strftime("%H", Bill.bill_datetime)
        service = func.coalesce(Service.display_name, Service.name)
        amount = func.sum(BillItem.line_total)
        with self._session_factory() as db:
            return {
                "days": db.query(day, count, total, func.sum(Bill.tax_amount))
                .filter(*paid)
                .group_by(day)
                .all(),
                "hours": db.query(hour, count).filter(*paid).group_by(hour).all(),
                "payments": db.query(Bill.payment_method, count, total)
                .filter(*paid)
                .group_by(Bill.payment_method)
                .order_by(total.desc())
                .all(),
                "services": db.query(service, func.sum(BillItem.quantity), amount)
                .select_from(BillItem)
                .join(Bill, Bill.id == BillItem.bill_id)
                .join(Service, Service.id == BillItem.service_id)
                .filter(*paid)
                .group_by(Service.id)
                .order_by(amount.desc(), service)
                .all(),
                "staff": db.query(
                    Staff.name, count, func.sum(before_tax), func.sum(before_tax * rate / 100)
                )
                .join(Bill, Bill.staff_id == Staff.id)
                .filter(*paid)
                .group_by(Staff.id)
                .order_by(func.sum(before_tax).desc(), Staff.name)
                .all(),
                "unpaid": db.query(count, total)
                .filter(Bill.bill_datetime.between(start, end), Bill.payment_status == "Pending")
                .one(),
            }

    def get_takings(self, start: datetime, end: datetime) -> list:
        """Add up the money that came in, by method, on the day it was paid."""
        with self._session_factory() as db:
            return (
                db.query(Bill.payment_method, func.sum(Bill.total))
                .filter(
                    func.coalesce(Bill.paid_at, Bill.bill_datetime).between(start, end),
                    func.coalesce(Bill.payment_status, "Paid") == "Paid",
                )
                .group_by(Bill.payment_method)
                .all()
            )
