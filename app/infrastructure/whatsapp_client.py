"""WhatsApp API adapter."""

from __future__ import annotations

import json
import os
from typing import Optional, TYPE_CHECKING

import requests

from .logging import logger

if TYPE_CHECKING:
    from ..services.settings_service import SettingsService


DEFAULT_API_VERSION = "v26.0"


def _hidden(number: str) -> str:
    """Keep customers' numbers out of the log."""
    return f"...{number[-3:]}"


def check_connection(token: str, phone_id: str, api_version: str) -> tuple[bool, str]:
    """Ask WhatsApp whether the token may use this phone number."""
    try:
        response = requests.get(
            f"https://graph.facebook.com/{api_version or DEFAULT_API_VERSION}/{phone_id}",
            headers={"Authorization": f"Bearer {token}"},
            params={"fields": "display_phone_number,verified_name"},
            timeout=(5, 15),
        )
        data = response.json()
    except requests.exceptions.RequestException as exc:
        return False, f"Could not reach WhatsApp: {type(exc).__name__}"
    if response.status_code == 200:
        return True, f"Connected to {data.get('verified_name', '')} {data.get('display_phone_number', '')}".strip()
    return False, str(data.get("error", {}).get("message") or f"HTTP {response.status_code}")


def send_whatsapp_message(
    to_number: str,
    message: str,
    settings_service: "SettingsService",
    attachment_path: Optional[str] = None,
    template: Optional[dict] = None,
):
    """Send a WhatsApp message with optional attachment.

    Args:
        to_number: The recipient phone number.
        message: The message body or caption.
        settings_service: SettingsService instance for retrieving API credentials.
        attachment_path: Optional path to a PDF attachment.
        template: Optional approved template: its name, language and body values.
    """
    token = settings_service.get_secret("whatsapp_api_token")
    phone_id = settings_service.get_setting("whatsapp_phone_id")

    if not token or not phone_id:
        logger.error("WhatsApp API token or Phone ID is not configured.")
        return False, {"error": "WhatsApp API token or Phone ID is not configured."}

    api_version = settings_service.get_setting("whatsapp_api_version", DEFAULT_API_VERSION) or DEFAULT_API_VERSION
    url = f"https://graph.facebook.com/{api_version}/{phone_id}/messages"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    try:
        if attachment_path:
            upload_url = f"https://graph.facebook.com/{api_version}/{phone_id}/media"
            filename = os.path.basename(attachment_path)
            with open(attachment_path, "rb") as file:
                files = {
                    "file": (filename, file, "application/pdf"),
                    "messaging_product": (None, "whatsapp"),
                }
                upload_headers = {"Authorization": f"Bearer {token}"}
                upload_response = requests.post(
                    upload_url,
                    headers=upload_headers,
                    files=files,
                    timeout=(5, 30),
                )

            if upload_response.status_code != 200:
                logger.error("Failed to upload media to WhatsApp: HTTP %s", upload_response.status_code)
                return False, {"error": "Failed to upload media.", "details": upload_response.json()}

            media_id = upload_response.json().get("id")
            if not media_id:
                logger.error("Media ID not found in WhatsApp upload response.")
                return False, {"error": "Media ID not found in upload response."}

            payload = {
                "messaging_product": "whatsapp",
                "to": to_number,
                "type": "document",
                "document": {
                    "id": media_id,
                    "filename": filename,
                    "caption": message,
                },
            }
        else:
            payload = {
                "messaging_product": "whatsapp",
                "to": to_number,
                "type": "text",
                "text": {"body": message},
            }

        if template:
            components = [
                {
                    "type": "body",
                    "parameters": [{"type": "text", "text": value} for value in template["values"]],
                }
            ]
            if attachment_path:
                components.insert(
                    0,
                    {
                        "type": "header",
                        "parameters": [
                            {"type": "document", "document": {"id": media_id, "filename": filename}}
                        ],
                    },
                )
            payload = {
                "messaging_product": "whatsapp",
                "to": to_number,
                "type": "template",
                "template": {
                    "name": template["name"],
                    "language": {"code": template["language"]},
                    "components": components,
                },
            }

        response = requests.post(
            url,
            headers=headers,
            data=json.dumps(payload),
            timeout=(5, 30),
        )

        if response.status_code == 200:
            logger.info("WhatsApp message accepted for %s", _hidden(to_number))
            return True, response.json()

        logger.error(
            "Failed to send WhatsApp message to %s: HTTP %s", _hidden(to_number), response.status_code
        )
        return False, response.json()

    except requests.exceptions.RequestException as exc:
        logger.error("HTTP error while sending WhatsApp message: %s", exc)
        return False, {"error": "HTTP error.", "details": str(exc)}
    except IOError as exc:
        logger.error("IO error while reading attachment: %s", exc)
        return False, {"error": "IO error.", "details": str(exc)}
    except Exception as exc:
        logger.error("Unexpected error in send_whatsapp_message: %s", exc)
        return False, {"error": "Unexpected error.", "details": str(exc)}
