"""Notification service for outbound messaging."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import quote

from ..infrastructure.whatsapp_client import send_whatsapp_message
from .settings_service import SettingsService


@dataclass(frozen=True)
class NotificationResult:
    """Result of a notification attempt."""

    success: bool
    response: dict
    error_message: Optional[str] = None


class NotificationService:
    """Service for sending notifications."""

    def __init__(self, settings_service: SettingsService) -> None:
        self._settings_service = settings_service

    def send_whatsapp_receipt(
        self,
        phone_number: str,
        customer_name: str,
        total: str,
        attachment_path: Optional[str] = None,
    ) -> NotificationResult:
        currency_symbol = (
            self._settings_service.get_setting("currency_symbol", "\u20B9") or "\u20B9"
        )
        template = self._settings_service.get_setting(
            "whatsapp_message_template",
            "Hi {customer_name}, thank you for visiting {business_name}. Your bill total is {currency_symbol}{total}.",
        )
        business_name = self._settings_service.get_setting("business_name", "") or ""
        try:
            message = template.format(
                customer_name=customer_name,
                business_name=business_name,
                currency_symbol=currency_symbol,
                total=total,
            )
        except (KeyError, IndexError, ValueError, AttributeError) as exc:
            return NotificationResult(
                success=False,
                response={},
                error_message=(
                    f"The message template in Settings has a mistake near {exc}. It can use "
                    "{customer_name}, {business_name}, {currency_symbol} and {total}."
                ),
            )

        # WhatsApp delivers free text only within 24 hours of the customer's last message.
        # An approved template also reaches customers who never wrote.
        template_name = (self._settings_service.get_setting("whatsapp_template_name", "") or "").strip()
        approved = None
        if template_name:
            approved = {
                "name": template_name,
                "language": self._settings_service.get_setting("whatsapp_template_language", "en") or "en",
                "values": [customer_name, business_name or "-", f"{currency_symbol}{total}"],
            }

        success, response = send_whatsapp_message(
            self._full_number(phone_number), message, self._settings_service, attachment_path, approved
        )
        error_message = None
        if not success:
            error_message = self._reason(response)
        return NotificationResult(success=success, response=response, error_message=error_message)

    def call_back_link(self, phone_number: str, customer_name: str) -> str:
        """Return a link that opens WhatsApp with a message ready to send."""
        business = self._settings_service.get_setting("business_name", "") or "us"
        message = f"Hi {customer_name}, it has been a while since your last visit to {business}. " \
            "Would you like to book a time?"
        return f"https://wa.me/{self._full_number(phone_number)}?text={quote(message)}"

    def _full_number(self, phone_number: str) -> str:
        """Return the number with its country code, digits only."""
        typed = (phone_number or "").strip()
        digits = re.sub(r"\D", "", typed)
        country = re.sub(r"\D", "", self._settings_service.get_setting("whatsapp_country_code", "91") or "")
        if typed.startswith("+") or not country:
            return digits
        if digits.startswith("00"):
            return digits[2:]
        digits = digits.lstrip("0")
        # Indian mobile numbers can start with 91 themselves, so the length decides.
        has_country = digits.startswith(country) and not (country == "91" and len(digits) == 10)
        return digits if has_country else f"{country}{digits}"

    @staticmethod
    def _reason(response: dict) -> str:
        """Pick the readable part out of an error answer."""
        details = response.get("details")
        for error in (response.get("error"), details.get("error") if isinstance(details, dict) else None):
            if isinstance(error, dict) and error.get("message"):
                return str(error["message"])[:500]
        return str(response)[:500]
