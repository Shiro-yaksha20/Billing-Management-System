"""Prepaid visits: sold on one bill, used on later ones."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from app.exceptions.validation_errors import ValidationError
from app.infrastructure import database as infra_db
from app.infrastructure import pdf_generator
from app.models import CustomerPackage

PLAN = 3


@pytest.fixture
def salon(shop):
    """The shop, with '5 haircuts for 1600' on the price list."""
    shop.catalog.create_service(
        "5 Haircuts", None, Decimal("1600"), None, package_visits=5, package_service_id=1, package_days=90
    )
    return shop


def _left(shop, customer=1) -> list[int]:
    return [package.visits_left for package in shop.billing.open_packages(customer)]


def test_buying_a_package_gives_prepaid_visits(salon) -> None:
    bill = salon.sell((PLAN, 1, "1600"), tax="5")
    package = salon.billing.open_packages(1)[0]

    assert bill.total == Decimal("1680.00")  # taxed when it is paid for
    assert (package.name, package.service_id, package.visits_left) == ("5 Haircuts", 1, 5)
    assert package.expires_on == (datetime.now() + timedelta(days=90)).date()
    assert _left(salon, customer=2) == []


def test_two_packages_on_one_bill(salon) -> None:
    salon.sell((PLAN, 2, "1600"))
    assert _left(salon) == [10]


def test_using_a_visit(salon) -> None:
    salon.sell((PLAN, 1, "1600"))
    package = salon.billing.open_packages(1)[0]
    bill = salon.sell((1, 2, "0", package.id), (2, 1, "600"))

    assert bill.total == Decimal("600.00")
    assert _left(salon) == [3]


def test_a_used_up_package_is_no_longer_offered(salon) -> None:
    salon.sell((PLAN, 1, "1600"))
    package = salon.billing.open_packages(1)[0]
    salon.sell((1, 5, "0", package.id))

    assert _left(salon) == []
    with pytest.raises(ValidationError):
        salon.sell((1, 1, "0", package.id))


def test_visits_are_counted_over_all_lines_of_a_bill(salon) -> None:
    salon.sell((PLAN, 1, "1600"))
    package = salon.billing.open_packages(1)[0]
    with pytest.raises(ValidationError):
        salon.sell((1, 3, "0", package.id), (1, 3, "0", package.id))
    assert _left(salon) == [5]


@pytest.mark.parametrize(
    "line,customer",
    [((1, 1, "0"), 2), ((2, 1, "0"), 1), ((1, 1, "400"), 1)],
    ids=["someone else's package", "another service", "visit that is charged"],
)
def test_wrong_use_is_refused(salon, line, customer) -> None:
    salon.sell((PLAN, 1, "1600"))
    package = salon.billing.open_packages(1)[0]
    with pytest.raises(ValidationError):
        salon.sell((*line, package.id), customer=customer)


def test_expired_visits_are_gone(salon) -> None:
    salon.sell((PLAN, 1, "1600"))
    package = salon.billing.open_packages(1)[0]
    with infra_db.db_session() as db:
        db.get(CustomerPackage, package.id).expires_on = (datetime.now() - timedelta(days=1)).date()

    assert _left(salon) == []
    with pytest.raises(ValidationError):
        salon.sell((1, 1, "0", package.id))


def test_cancelling_a_visit_gives_it_back(salon) -> None:
    salon.sell((PLAN, 1, "1600"))
    package = salon.billing.open_packages(1)[0]
    visit = salon.sell((1, 1, "0", package.id))
    salon.billing.cancel_bill(visit.id)

    assert _left(salon) == [5]


def test_cancelling_the_purchase_takes_the_visits_away(salon) -> None:
    purchase = salon.sell((PLAN, 1, "1600"))
    salon.billing.cancel_bill(purchase.id)
    assert _left(salon) == []


def test_a_purchase_in_use_cannot_be_cancelled(salon) -> None:
    purchase = salon.sell((PLAN, 1, "1600"))
    package = salon.billing.open_packages(1)[0]
    visit = salon.sell((1, 1, "0", package.id))
    with pytest.raises(ValidationError):
        salon.billing.cancel_bill(purchase.id)

    salon.billing.cancel_bill(visit.id)
    assert salon.billing.cancel_bill(purchase.id)


def test_changing_the_price_list_keeps_what_was_sold(salon) -> None:
    salon.sell((PLAN, 1, "1600"))
    salon.catalog.update_service(
        PLAN, "3 Haircuts", None, Decimal("1100"), None, package_visits=3, package_service_id=2
    )
    package = salon.billing.open_packages(1)[0]
    assert (package.name, package.service_id, package.visits_left) == ("5 Haircuts", 1, 5)


@pytest.mark.parametrize(
    "details",
    [
        {"package_visits": 0, "package_service_id": 1},
        {"package_visits": 5},
        {"package_visits": 5, "package_service_id": 99},
        {"package_visits": 5, "package_service_id": PLAN},
        {"package_visits": 5, "package_service_id": 1, "package_days": 0},
    ],
    ids=["no visits", "for nothing", "unknown service", "package of packages", "no days"],
)
def test_impossible_packages_are_refused(salon, details) -> None:
    with pytest.raises(ValidationError):
        salon.catalog.create_service("Odd", None, Decimal("1"), None, **details)


def test_a_service_can_become_ordinary_again(salon) -> None:
    salon.catalog.update_service(PLAN, "Just a service", None, Decimal("10"), None)
    salon.sell((PLAN, 1, "10"))
    assert _left(salon) == []


def test_receipt_says_the_visit_was_prepaid(salon, monkeypatch) -> None:
    printed: list[str] = []
    original = pdf_generator.Paragraph
    monkeypatch.setattr(
        pdf_generator, "Paragraph", lambda text, *a, **k: printed.append(text) or original(text, *a, **k)
    )
    salon.sell((PLAN, 1, "1600"))
    package = salon.billing.open_packages(1)[0]
    salon.billing.generate_receipt(salon.sell((1, 1, "0", package.id)).id)

    assert "Haircut (prepaid visit)" in printed
