"""Billing service for bill creation and management."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, List

from ..dto.bill_dto import BillData, BillItemInput, BillOptions, DashboardStats
from ..dto.converters import bill_to_dto
from ..dto.package_dto import PackageData
from ..dto.receipt_dto import ReceiptData, ReceiptItemData
from ..exceptions.business_errors import (
    CustomerNotFoundError,
    DiscountExceedsSubtotalError,
    InsufficientDataError,
    NegativeTotalError,
    StaffNotFoundError,
)
from ..exceptions.validation_errors import ValidationError
from ..models import Bill, BillItem, CustomerPackage
from ..infrastructure.pdf_generator import generate_receipt_pdf
from ..repositories.bill_repository import BillRepository
from ..repositories.customer_repository import CustomerRepository
from ..repositories.package_repository import PackageRepository
from ..repositories.staff_repository import StaffRepository
from .settings_service import SettingsService


CENT = Decimal("0.01")


def round_money(amount: Decimal) -> Decimal:
    """Round to two decimals, half up, as it is stored and printed."""
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


class BillingService:
    """Service for bill creation and calculation."""

    def __init__(
        self,
        bill_repo: BillRepository,
        customer_repo: CustomerRepository,
        staff_repo: StaffRepository,
        settings_service: SettingsService,
        package_repo: PackageRepository | None = None,
    ) -> None:
        self._bill_repo = bill_repo
        self._customer_repo = customer_repo
        self._staff_repo = staff_repo
        self._settings_service = settings_service
        self._package_repo = package_repo

    def calculate_discount(
        self, subtotal: Decimal, discount_type: str, discount_value: Decimal
    ) -> Decimal:
        """Calculate discount amount based on type and value."""
        if not discount_value.is_finite():
            raise ValidationError("Discount must be a number.")
        if discount_value < 0:
            raise ValidationError("Discount value cannot be negative.")

        if discount_type == "flat":
            if discount_value > subtotal:
                raise DiscountExceedsSubtotalError("Discount cannot exceed subtotal.")
            return round_money(discount_value)
        if discount_type == "percent":
            if discount_value > Decimal("100"):
                raise ValidationError("Discount percent cannot exceed 100.")
            return round_money(subtotal * discount_value / Decimal("100"))
        if discount_type == "none":
            return Decimal("0")
        raise ValidationError("Invalid discount type.")

    def calculate_tax(self, amount: Decimal, tax_percent: Decimal) -> Decimal:
        """Calculate tax amount for a given taxable amount."""
        if not tax_percent.is_finite() or not 0 <= tax_percent <= 100:
            raise ValidationError("Tax percent must be between 0 and 100.")
        return round_money(amount * tax_percent / Decimal("100"))

    def create_bill(
        self,
        customer_id: int,
        staff_id: int,
        items: List[BillItemInput],
        options: BillOptions,
    ) -> BillData:
        """Create a bill with validation and persistence."""
        self._validate_bill_inputs(customer_id, staff_id, items)
        if options.payment_status not in ("Paid", "Pending"):
            raise ValidationError("Payment status must be Paid or Pending.")
        self._validate_prepaid_visits(customer_id, items)

        line_totals = [round_money(item.unit_price * item.quantity) for item in items]
        subtotal = sum(line_totals, Decimal("0"))
        discount_amount = self.calculate_discount(
            subtotal, options.discount_type, options.discount_value
        )
        total_before_tax = subtotal - discount_amount
        if total_before_tax < 0:
            raise NegativeTotalError("Total cannot be negative.")

        tax_amount = self.calculate_tax(total_before_tax, options.tax_percent)
        total = total_before_tax + tax_amount

        now = datetime.now()
        bill = Bill(
            customer_id=customer_id,
            staff_id=staff_id,
            bill_datetime=now,
            subtotal=subtotal,
            discount_amount=discount_amount,
            discount_type=options.discount_type,
            tax_amount=tax_amount,
            tax_percent=options.tax_percent,
            total=total,
            payment_method=options.payment_method,
            status=options.payment_status,
            transaction_id=options.transaction_id,
            payment_status=options.payment_status,
            paid_at=now if options.payment_status == "Paid" else None,
            commission_percent=getattr(
                self._staff_repo.get_by_id(staff_id), "commission_percent", None
            ),
        )

        for item, line_total in zip(items, line_totals):
            bill.items.append(
                BillItem(
                    service_id=item.service_id,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                    line_total=line_total,
                    customer_package_id=item.package_id,
                )
            )
        bill.packages_sold.extend(self._packages_sold(customer_id, items, now.date()))

        persisted_bill = self._bill_repo.add(bill)
        if not persisted_bill.bill_number:
            bill_number = self._generate_bill_number(persisted_bill)
            self._bill_repo.update_bill_number(persisted_bill.id, bill_number)
            persisted_bill.bill_number = bill_number

        self._customer_repo.update_last_visit(customer_id, persisted_bill.bill_datetime)

        return self._to_bill_data(persisted_bill)

    def open_packages(self, customer_id: int) -> List[PackageData]:
        """Return the prepaid visits a customer can still use."""
        if not self._package_repo:
            return []
        today = date.today()
        return [
            PackageData(
                package.id, package.name, package.service_id, package.visits - used, package.expires_on
            )
            for package, used in self._package_repo.list_with_use(customer_id)
            if used < package.visits and (not package.expires_on or package.expires_on >= today)
        ]

    def _validate_prepaid_visits(self, customer_id: int, items: List[BillItemInput]) -> None:
        wanted: Counter = Counter()
        for item in items:
            if item.package_id is not None:
                wanted[item.package_id] += item.quantity
        if not wanted:
            return
        packages = {package.id: package for package in self.open_packages(customer_id)}
        for item in items:
            if item.package_id is None:
                continue
            package = packages.get(item.package_id)
            if not package or package.service_id != item.service_id or item.unit_price != 0:
                raise ValidationError("This customer has no prepaid visit for that service.")
            if wanted[package.id] > package.visits_left:
                raise ValidationError(f"{package.name} has only {package.visits_left} visits left.")

    def _packages_sold(
        self, customer_id: int, items: List[BillItemInput], today: date
    ) -> List[CustomerPackage]:
        """Turn the packages on a bill into prepaid visits."""
        if not self._package_repo:
            return []
        bought = [item for item in items if item.package_id is None]
        plans = self._package_repo.plans({item.service_id for item in bought})
        return [
            CustomerPackage(
                customer_id=customer_id,
                service_id=plan.package_service_id,
                name=plan.display_name or plan.name,
                visits=plan.package_visits * item.quantity,
                expires_on=today + timedelta(days=plan.package_days) if plan.package_days else None,
            )
            for item in bought
            if (plan := plans.get(item.service_id))
        ]

    def _validate_bill_inputs(
        self, customer_id: int, staff_id: int, items: Iterable[BillItemInput]
    ) -> None:
        if not items:
            raise InsufficientDataError("At least one bill item is required.")
        for item in items:
            if item.quantity < 1:
                raise ValidationError("Quantity must be at least 1.")
            if not item.unit_price.is_finite() or item.unit_price < 0:
                raise ValidationError("Price must be a number, and not below zero.")
        if not self._customer_repo.get_by_id(customer_id):
            raise CustomerNotFoundError("Customer not found.")
        if not self._staff_repo.get_by_id(staff_id):
            raise StaffNotFoundError("Staff member not found.")

    def get_bills(
        self,
        bill_number: str | None = None,
        customer_name: str | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        payment_status: str | None = None,
        payment_method: str | None = None,
    ) -> List[BillData]:
        """Return bills matching the provided filters."""
        bills = self._bill_repo.search(
            bill_number=bill_number,
            customer_name=customer_name,
            start_date=start_date,
            end_date=end_date,
            payment_status=payment_status,
            payment_method=payment_method,
        )
        return [self._to_bill_data(bill) for bill in bills]

    def get_dashboard_stats(self) -> DashboardStats:
        """Get statistics for the dashboard."""
        today = date.today()
        stats_data = self._bill_repo.get_daily_stats(today)
        recent_bills = list(self._bill_repo.find_recent(limit=15))

        return DashboardStats(
            today_sales=stats_data["paid_total"],
            today_bills_count=stats_data["total_bills"],
            pending_amount=stats_data["pending_total"],
            pending_count=stats_data["pending_count"],
            today_customers=stats_data["unique_customers"],
            recent_bills=[self._to_bill_data(b) for b in recent_bills],
        )

    @staticmethod
    def _to_bill_data(bill: Bill) -> BillData:
        return bill_to_dto(bill)

    def generate_receipt(self, bill_id: int) -> str:
        """Generate a receipt PDF for the given bill id."""
        bill = self._bill_repo.get_with_details(bill_id)
        if not bill:
            raise ValidationError("Bill not found.")
        receipt_items = [
            ReceiptItemData(
                service_name=item.service.name if item.service else "",
                display_name=item.service.display_name if item.service else None,
                variant=item.service.variant if item.service else None,
                quantity=item.quantity,
                unit_price=Decimal(item.unit_price or 0),
                line_total=Decimal(item.line_total or 0),
                sac_code=item.service.sac_code if item.service else None,
                prepaid=item.customer_package_id is not None,
            )
            for item in bill.items
        ]
        receipt = ReceiptData(
            bill_id=bill.id,
            bill_number=bill.bill_number,
            bill_datetime=bill.bill_datetime,
            subtotal=Decimal(bill.subtotal or 0),
            discount_amount=Decimal(bill.discount_amount or 0),
            tax_percent=Decimal(bill.tax_percent or 0),
            tax_amount=Decimal(bill.tax_amount or 0),
            total=Decimal(bill.total or 0),
            payment_method=bill.payment_method or "Cash",
            payment_status=bill.payment_status or "Paid",
            transaction_id=bill.transaction_id,
            customer_name=bill.customer.name if bill.customer else "",
            customer_phone=bill.customer.phone if bill.customer else "",
            staff_name=bill.staff.name if bill.staff else "",
            items=receipt_items,
        )
        pdf_path = generate_receipt_pdf(receipt, self._settings_service)
        self._bill_repo.update_pdf_path(bill_id, pdf_path)
        return pdf_path

    def update_whatsapp_status(self, bill_id: int, status: str, error: str | None = None) -> None:
        """Update WhatsApp status for a bill."""
        self._bill_repo.update_whatsapp_status(bill_id, status, error)

    def mark_paid(self, bill_id: int, payment_method: str | None = None) -> bool:
        """Mark an unpaid bill as paid, today, with the method the customer used."""
        bill = self._bill_repo.get_by_id(bill_id)
        if not bill or bill.payment_status != "Pending":
            raise ValidationError("Only a bill with status Pending can be marked as paid.")
        if payment_method:
            self._bill_repo.update_payment_method(bill_id, payment_method)
        return self._bill_repo.update_payment_status(bill_id, "Paid")

    def cancel_bill(self, bill_id: int) -> bool:
        """Mark a bill as cancelled in both legacy and primary status fields."""
        if self._package_repo and self._package_repo.used_from_bill(bill_id):
            raise ValidationError(
                "Visits from the package on this bill have been used. Cancel those bills first."
            )
        return self._bill_repo.update_payment_status(bill_id, "Cancelled")

    def _generate_bill_number(self, bill: Bill) -> str:
        prefix = self._settings_service.get_setting("bill_number_prefix", "INV") or "INV"
        year = bill.bill_datetime.year if bill.bill_datetime else datetime.now().year
        return f"{prefix}-{year}-{bill.id:04d}"
