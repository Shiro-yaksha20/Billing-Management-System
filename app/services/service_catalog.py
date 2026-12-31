"""Service catalog operations."""

from __future__ import annotations

from decimal import Decimal
from typing import List, Optional

from ..csv_service_importer import export_services_to_csv, import_services_from_csv
from ..dto.service_dto import ServiceData
from ..exceptions.business_errors import InsufficientDataError
from ..exceptions.validation_errors import ValidationError
from ..models import Service
from ..repositories.service_repository import ServiceRepository


def is_sac_code(code: str) -> bool:
    """Tell whether this looks like a GST service code."""
    return code.isascii() and code.isdigit() and 4 <= len(code) <= 6 and code.startswith("99")


class ServiceCatalog:
    """Service catalog operations for services and CSV import/export."""

    def __init__(self, service_repo: ServiceRepository) -> None:
        self._service_repo = service_repo

    def list_all(self) -> List[ServiceData]:
        return [self._to_service_data(service) for service in self._service_repo.list_all()]

    def list_active(self) -> List[ServiceData]:
        return [self._to_service_data(service) for service in self._service_repo.list_active()]

    def list_categories(self) -> List[str]:
        return self._service_repo.list_categories()

    def rename_category(self, old_name: str, new_name: str) -> int:
        return self._service_repo.rename_category(old_name, new_name)

    def delete_category(self, category: str) -> int:
        return self._service_repo.clear_category(category)

    def create_service(
        self,
        name: str,
        description: Optional[str],
        price: Optional[Decimal],
        duration_minutes: Optional[int],
        category: Optional[str] = None,
        variant: Optional[str] = None,
        display_name: Optional[str] = None,
        sac_code: Optional[str] = None,
        package_visits: Optional[int] = None,
        package_service_id: Optional[int] = None,
        package_days: Optional[int] = None,
    ) -> ServiceData:
        self._validate(name, price, duration_minutes)
        billing_details = self._billing_details(
            sac_code, package_visits, package_service_id, package_days
        )

        normalized_name = name.strip()
        normalized_variant = variant.strip() if variant else None
        resolved_display_name = (display_name or "").strip()
        if not resolved_display_name:
            resolved_display_name = (
                f"{normalized_name} ({normalized_variant})"
                if normalized_variant
                else normalized_name
            )

        service = Service(
            name=normalized_name,
            description=description,
            price=price,
            duration_minutes=duration_minutes,
            category=category.strip() if category else None,
            variant=normalized_variant,
            display_name=resolved_display_name,
            active=True,
            **billing_details,
        )
        created = self._service_repo.add(service)
        return self._to_service_data(created)

    def update_service(
        self,
        service_id: int,
        name: str,
        description: Optional[str],
        price: Optional[Decimal],
        duration_minutes: Optional[int],
        category: Optional[str] = None,
        variant: Optional[str] = None,
        display_name: Optional[str] = None,
        sac_code: Optional[str] = None,
        package_visits: Optional[int] = None,
        package_service_id: Optional[int] = None,
        package_days: Optional[int] = None,
    ) -> Optional[ServiceData]:
        self._validate(name, price, duration_minutes)
        billing_details = self._billing_details(
            sac_code, package_visits, package_service_id, package_days
        )
        normalized_name = name.strip()
        normalized_variant = variant.strip() if variant else None
        resolved_display_name = (display_name or "").strip()
        if not resolved_display_name:
            resolved_display_name = (
                f"{normalized_name} ({normalized_variant})"
                if normalized_variant
                else normalized_name
            )

        service = self._service_repo.update_service(
            service_id,
            normalized_name,
            description,
            price,
            duration_minutes,
            category.strip() if category else None,
            normalized_variant,
            resolved_display_name,
            **billing_details,
        )
        if not service:
            return None
        return self._to_service_data(service)

    def toggle_active(self, service_id: int) -> bool:
        return self._service_repo.toggle_active(service_id)

    def import_from_csv(self, path: str, deactivate_existing: bool) -> dict:
        return import_services_from_csv(
            path,
            service_repo=self._service_repo,
            deactivate_existing=deactivate_existing,
        )

    def export_to_csv(self, path: str, active_only: bool) -> bool:
        return export_services_to_csv(path, service_repo=self._service_repo, active_only=active_only)

    def _billing_details(
        self,
        sac_code: Optional[str],
        package_visits: Optional[int],
        package_service_id: Optional[int],
        package_days: Optional[int],
    ) -> dict:
        """Check the service code and the package, and return them as columns."""
        sac_code = (sac_code or "").strip() or None
        if sac_code and not is_sac_code(sac_code):
            raise ValidationError("A service code has 4 to 6 digits, such as 999721.")
        if package_visits is None:
            package_service_id = package_days = None
        else:
            covered = self._service_repo.get_by_id(package_service_id) if package_service_id else None
            if package_visits < 1 or (package_days is not None and package_days < 1):
                raise ValidationError("A package needs at least one visit and one day.")
            if not covered or covered.package_visits is not None:
                raise ValidationError("Choose the service this package pays for.")
        return {
            "sac_code": sac_code,
            "package_visits": package_visits,
            "package_service_id": package_service_id,
            "package_days": package_days,
        }

    @staticmethod
    def _validate(name: str, price: Optional[Decimal], duration_minutes: Optional[int]) -> None:
        if not name.strip():
            raise InsufficientDataError("Service name is required.")
        if price is not None and not (price.is_finite() and 0 <= price < Decimal("100000000")):
            raise ValidationError("Price must be a number from 0 to 99,999,999.")
        if duration_minutes is not None and duration_minutes < 0:
            raise ValidationError("Duration cannot be negative.")

    @staticmethod
    def _to_service_data(service: Service) -> ServiceData:
        return ServiceData(
            id=service.id,
            name=service.name,
            description=service.description,
            price=service.price,
            duration_minutes=service.duration_minutes,
            active=service.active,
            category=service.category,
            display_name=service.display_name,
            variant=service.variant,
            notes=service.notes,
            sac_code=service.sac_code,
            package_visits=service.package_visits,
            package_service_id=service.package_service_id,
            package_days=service.package_days,
        )
