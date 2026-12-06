from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Admin, User


def get_user_by_student_id(db: Session, student_id: str) -> User | None:
    stmt = select(User).where(User.student_id == student_id)
    return db.execute(stmt).scalar_one_or_none()


def get_user_by_id(db: Session, user_id: uuid.UUID | str) -> User | None:
    uid = uuid.UUID(str(user_id))
    return db.get(User, uid)


def get_admin_by_username(db: Session, username: str) -> Admin | None:
    stmt = select(Admin).where(Admin.username == username)
    return db.execute(stmt).scalar_one_or_none()


def get_admin_by_id(db: Session, admin_id: uuid.UUID | str) -> Admin | None:
    aid = uuid.UUID(str(admin_id))
    return db.get(Admin, aid)
