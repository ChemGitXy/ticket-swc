from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampUUIDMixin, utcnow


class User(TimestampUUIDMixin, Base):
    __tablename__ = "users"

    name: Mapped[str] = mapped_column(String(64), nullable=False)
    student_id: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(254), nullable=False, index=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    credential_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    credential_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ACTIVE")

    owned_tickets: Mapped[list["Ticket"]] = relationship(
        "Ticket",
        foreign_keys="Ticket.owner_id",
        back_populates="owner",
    )


class Admin(TimestampUUIDMixin, Base):
    __tablename__ = "admins"

    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ACTIVE")


class EventConfig(TimestampUUIDMixin, Base):
    __tablename__ = "event_config"
    __table_args__ = (
        CheckConstraint(
            "ticket_min >= 1 AND ticket_max >= ticket_min AND ticket_width >= 1 AND ticket_width <= 12",
            name="ck_event_config_ticket_range",
        ),
    )

    singleton_key: Mapped[int] = mapped_column(Integer, unique=True, nullable=False, default=1)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    theme: Mapped[str] = mapped_column(String(128), nullable=False)
    venue: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    contact_info: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    transfer_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ticket_min: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    ticket_max: Mapped[int] = mapped_column(Integer, nullable=False, default=1500)
    ticket_width: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    background_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    template_config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    template_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    checkin_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    checkin_passcode_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)


class ImportBatch(TimestampUUIDMixin, Base):
    __tablename__ = "import_batches"

    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    valid_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_summary: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    rows: Mapped[list["ImportRow"]] = relationship(
        "ImportRow",
        back_populates="batch",
        cascade="all, delete-orphan",
        order_by="ImportRow.row_number",
    )


class ImportRow(Base):
    __tablename__ = "import_rows"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("import_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    student_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    email: Mapped[str] = mapped_column(String(254), nullable=False, default="")
    is_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    validation_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    batch: Mapped["ImportBatch"] = relationship("ImportBatch", back_populates="rows")


class Ticket(TimestampUUIDMixin, Base):
    __tablename__ = "tickets"
    __table_args__ = (
        UniqueConstraint("event_id", "ticket_no", name="uq_tickets_event_ticket_no"),
        Index(
            "uq_tickets_event_batch_initial_owner",
            "event_id",
            "initial_owner_id",
            unique=True,
            postgresql_where=text("import_batch_id IS NOT NULL"),
        ),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("event_config.id"),
        nullable=False,
    )
    ticket_no: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    initial_owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE", index=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    revoke_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checked_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    checked_in_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    checkin_source: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    checkin_request_id: Mapped[str | None] = mapped_column(
        String(64), unique=True, nullable=True, index=True
    )
    import_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("import_batches.id"),
        nullable=True,
    )

    owner: Mapped["User"] = relationship(
        "User",
        foreign_keys=[owner_id],
        back_populates="owned_tickets",
    )
    initial_owner: Mapped["User"] = relationship("User", foreign_keys=[initial_owner_id])


class Transfer(TimestampUUIDMixin, Base):
    __tablename__ = "transfers"
    __table_args__ = (
        Index(
            "uq_transfers_one_pending_per_ticket",
            "ticket_id",
            unique=True,
            postgresql_where=text("state = 'PENDING'"),
        ),
    )

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tickets.id"),
        nullable=False,
        index=True,
    )
    sender_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )
    target_name: Mapped[str] = mapped_column(String(64), nullable=False)
    target_student_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    receiver_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )
    invite_token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING", index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ticket_no_snapshot: Mapped[str] = mapped_column(String(32), nullable=False)

    ticket: Mapped["Ticket"] = relationship("Ticket")
    sender: Mapped["User"] = relationship("User", foreign_keys=[sender_id])
    receiver: Mapped["User | None"] = relationship("User", foreign_keys=[receiver_id])


class MailJob(TimestampUUIDMixin, Base):
    __tablename__ = "mail_jobs"
    __table_args__ = (
        Index("ix_mail_jobs_state_next_run", "state", "next_run_at"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )
    recipient: Mapped[str] = mapped_column(String(254), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    credential_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dedupe_key: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    encrypted_payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload_scrubbed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    state: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)

    user: Mapped["User | None"] = relationship("User")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    actor_type: Mapped[str] = mapped_column(String(24), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        nullable=False,
        index=True,
    )
