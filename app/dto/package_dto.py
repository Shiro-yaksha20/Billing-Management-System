"""Package DTOs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional


@dataclass(frozen=True)
class PackageData:
    """Prepaid visits a customer has bought."""

    id: int
    name: str
    service_id: int
    visits_left: int
    expires_on: Optional[date]
