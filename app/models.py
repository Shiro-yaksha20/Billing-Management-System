"""ORM models for the salon billing database."""

from __future__ import annotations

import datetime
from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    Date,
    Text,
    DateTime,
    ForeignKey,
    Numeric,
    Enum,
    Index,
)
from sqlalchemy.orm import relationship, declarative_base

Base = declarative_base()


class TimestampMixin:
    """Mixin for created/updated timestamps."""

    created_at = Column(DateTime, default=datetime.datetime.now)
    updated_at = Column(DateTime, default=datetime.datetime.now, onupdate=datetime.datetime.now)


class Staff(Base, TimestampMixin):
    """Staff member record."""

    __tablename__ = "staff"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    phone = Column(String)
    role = Column(String)
    active = Column(Boolean, default=True)
    commission_percent = Column(Numeric(5, 2))

    bills = relationship("Bill", back_populates="staff")


class Service(Base, TimestampMixin):
    """Service catalog record."""

    __tablename__ = "service"
    id = Column(Integer, primary_key=True)
    category = Column(String)  # e.g., "Basic", "Facial", "Bridal"
    name = Column(String, nullable=False)
    variant = Column(String)  # e.g., "Short", "Medium", "Long", "Honey", "Rica"
    display_name = Column(String)  # Full formatted name for display
    description = Column(String)
    price = Column(Numeric(10, 2))
    duration_minutes = Column(Integer)
    notes = Column(Text)  # Pricing notes, special instructions
    active = Column(Boolean, default=True)
    sac_code = Column(String)  # Service code printed on a GST receipt
    # A service with package_visits is a package: buying it prepays that many visits.
    package_visits = Column(Integer)
    package_service_id = Column(Integer)
    package_days = Column(Integer)


class Customer(Base, TimestampMixin):
    """Customer record."""

    __tablename__ = "customer"
    __table_args__ = (
        Index("ix_customer_phone", "phone"),
        Index("ix_customer_name", "name"),
    )
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    phone = Column(String, nullable=False)
    notes = Column(Text)
    last_visit_at = Column(DateTime)

    bills = relationship("Bill", back_populates="customer")


class Bill(Base, TimestampMixin):
    """Bill header record."""

    __tablename__ = "bill"
    __table_args__ = (
        Index("ix_bill_datetime", "bill_datetime"),
        Index("ix_bill_customer_id", "customer_id"),
        Index("ix_bill_payment_status", "payment_status"),
    )
    id = Column(Integer, primary_key=True)
    bill_number = Column(String, unique=True)
    customer_id = Column(Integer, ForeignKey("customer.id"), nullable=False)
    staff_id = Column(Integer, ForeignKey("staff.id"), nullable=False)
    bill_datetime = Column(DateTime, default=datetime.datetime.now)
    subtotal = Column(Numeric(10, 2))
    discount_amount = Column(Numeric(10, 2), default=0)
    discount_type = Column(Enum("flat", "percent", "none", name="discount_type_enum"), default="none")
    tax_amount = Column(Numeric(10, 2), default=0)
    tax_percent = Column(Numeric(5, 2))
    total = Column(Numeric(10, 2), nullable=False)
    payment_method = Column(Enum("Cash", "UPI", "Card", "Other", name="payment_method_enum"), default="Cash")
    status = Column(String, default="Paid")  # Paid, Pending
    # TODO: "Cancelled" status removed - implement void/cancel bill feature if needed.
    pdf_path = Column(String)
    whatsapp_status = Column(Enum("Not Sent", "Sent", "Failed", name="whatsapp_status_enum"), default="Not Sent")
    whatsapp_last_error = Column(Text)
    transaction_id = Column(String)  # UPI/Card transaction reference
    payment_status = Column(String, default="Paid")
    paid_at = Column(DateTime)  # empty on bills from before 3.2.0: they count on the bill's own day
    commission_percent = Column(Numeric(5, 2))  # the rate on the day of the bill

    customer = relationship("Customer", back_populates="bills")
    staff = relationship("Staff", back_populates="bills")
    items = relationship("BillItem", back_populates="bill", cascade="all, delete-orphan")
    packages_sold = relationship("CustomerPackage", cascade="all, delete-orphan")


class BillItem(Base):
    """Bill line item record."""

    __tablename__ = "bill_item"
    id = Column(Integer, primary_key=True)
    bill_id = Column(Integer, ForeignKey("bill.id"))
    service_id = Column(Integer, ForeignKey("service.id"))
    quantity = Column(Integer, default=1)
    unit_price = Column(Numeric(10, 2))
    line_total = Column(Numeric(10, 2))
    customer_package_id = Column(Integer, ForeignKey("customer_package.id"))  # a prepaid visit

    bill = relationship("Bill", back_populates="items")
    service = relationship("Service")


class CustomerPackage(Base):
    """Prepaid visits bought by a customer."""

    __tablename__ = "customer_package"
    id = Column(Integer, primary_key=True)
    customer_id = Column(Integer, ForeignKey("customer.id"), nullable=False, index=True)
    bill_id = Column(Integer, ForeignKey("bill.id"), nullable=False)
    service_id = Column(Integer, ForeignKey("service.id"), nullable=False)
    name = Column(String, nullable=False)
    visits = Column(Integer, nullable=False)
    expires_on = Column(Date)


class DayClosing(Base, TimestampMixin):
    """Cash count at the end of a day."""

    __tablename__ = "day_closing"
    id = Column(Integer, primary_key=True)
    day = Column(Date, unique=True, nullable=False)
    opening = Column(Numeric(10, 2), nullable=False)
    cash_sales = Column(Numeric(10, 2), nullable=False)
    counted = Column(Numeric(10, 2), nullable=False)
    note = Column(Text)


class Setting(Base):
    """Application setting record."""

    __tablename__ = "setting"
    id = Column(Integer, primary_key=True)
    key = Column(String, unique=True, nullable=False)
    value = Column(Text)
