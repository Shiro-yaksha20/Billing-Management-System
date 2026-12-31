"""Day closing repository for cash counts."""

from __future__ import annotations

from contextlib import AbstractContextManager
from datetime import date
from typing import Callable, List

from sqlalchemy.orm import Session

from .base_repository import BaseRepository
from ..models import DayClosing

SessionFactory = Callable[[], AbstractContextManager[Session]]


class DayClosingRepository(BaseRepository[DayClosing]):
    """Repository for one cash count per day."""

    def __init__(self, session_factory: SessionFactory) -> None:
        super().__init__(session_factory, DayClosing)

    def list_between(self, start: date, end: date) -> List[DayClosing]:
        with self._session_factory() as db:
            return (
                db.query(DayClosing)
                .filter(DayClosing.day >= start, DayClosing.day <= end)
                .order_by(DayClosing.day)
                .all()
            )

    def save(self, day: date, **values) -> DayClosing:
        """Store the count for a day, in place of an earlier one."""
        with self._session_factory() as db:
            row = db.query(DayClosing).filter(DayClosing.day == day).first() or DayClosing(day=day)
            for name, value in values.items():
                setattr(row, name, value)
            db.add(row)
            db.flush()
            return row
