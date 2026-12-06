from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import EventConfig, Ticket


def get_event_config(db: Session, *, for_update: bool = False) -> EventConfig | None:
    stmt = select(EventConfig).where(EventConfig.singleton_key == 1)
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return db.execute(stmt).scalar_one_or_none()


def count_issued_tickets(db: Session, event_id) -> int:
    stmt = select(func.count()).select_from(Ticket).where(Ticket.event_id == event_id)
    return int(db.execute(stmt).scalar_one() or 0)
