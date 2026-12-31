"""Package repository for prepaid visits."""

from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Callable, Iterable, List, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

from .base_repository import BaseRepository
from ..models import Bill, BillItem, CustomerPackage, Service

SessionFactory = Callable[[], AbstractContextManager[Session]]


class PackageRepository(BaseRepository[CustomerPackage]):
    """Repository for packages customers have bought."""

    def __init__(self, session_factory: SessionFactory) -> None:
        super().__init__(session_factory, CustomerPackage)

    def plans(self, service_ids: Iterable[int]) -> dict[int, Service]:
        """Return the services among these that are sold as a package."""
        with self._session_factory() as db:
            rows = db.query(Service).filter(
                Service.id.in_(list(service_ids)), Service.package_visits.isnot(None)
            )
            return {service.id: service for service in rows}

    def list_with_use(self, customer_id: int) -> List[Tuple[CustomerPackage, int]]:
        """Return a customer's packages with the visits used, oldest first."""
        with self._session_factory() as db:
            return (
                db.query(CustomerPackage, self._used())
                .join(Bill, Bill.id == CustomerPackage.bill_id)
                .filter(CustomerPackage.customer_id == customer_id, Bill.payment_status != "Cancelled")
                .order_by(CustomerPackage.id)
                .all()
            )

    def used_from_bill(self, bill_id: int) -> int:
        """Count the visits used from packages bought on this bill."""
        with self._session_factory() as db:
            rows = db.query(self._used()).select_from(CustomerPackage)
            return sum(row[0] for row in rows.filter(CustomerPackage.bill_id == bill_id))

    @staticmethod
    def _used():
        """Visits are counted from the bills, so a cancelled bill gives them back."""
        visit_bill = Bill.__table__.alias("visit_bill")
        return (
            BillItem.__table__.select()
            .with_only_columns(func.coalesce(func.sum(BillItem.quantity), 0))
            .select_from(BillItem.__table__.join(visit_bill, visit_bill.c.id == BillItem.bill_id))
            .where(
                BillItem.customer_package_id == CustomerPackage.id,
                visit_bill.c.payment_status != "Cancelled",
            )
            .correlate(CustomerPackage.__table__)
            .scalar_subquery()
        )
