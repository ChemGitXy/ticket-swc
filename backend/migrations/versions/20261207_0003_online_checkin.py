"""Add online check-in fields on event_config and tickets.

Revision ID: 20261207_0003
Revises: 20261207_0002
Create Date: 2026-12-07 20:35:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261207_0003"
down_revision: Union[str, None] = "20261207_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "event_config",
        sa.Column("checkin_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "event_config",
        sa.Column("checkin_passcode_hash", sa.String(length=255), nullable=True),
    )

    op.add_column(
        "tickets",
        sa.Column("checked_in", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "tickets",
        sa.Column("checked_in_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "tickets",
        sa.Column("checked_in_by", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "tickets",
        sa.Column("checkin_source", sa.String(length=16), nullable=True),
    )
    op.add_column(
        "tickets",
        sa.Column("checkin_request_id", sa.String(length=64), nullable=True),
    )
    op.create_index("ix_tickets_checked_in", "tickets", ["checked_in"], unique=False)
    op.create_index("ix_tickets_checkin_source", "tickets", ["checkin_source"], unique=False)
    op.create_index(
        "ix_tickets_checkin_request_id",
        "tickets",
        ["checkin_request_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_tickets_checkin_request_id", table_name="tickets")
    op.drop_index("ix_tickets_checkin_source", table_name="tickets")
    op.drop_index("ix_tickets_checked_in", table_name="tickets")
    op.drop_column("tickets", "checkin_request_id")
    op.drop_column("tickets", "checkin_source")
    op.drop_column("tickets", "checked_in_by")
    op.drop_column("tickets", "checked_in_at")
    op.drop_column("tickets", "checked_in")
    op.drop_column("event_config", "checkin_passcode_hash")
    op.drop_column("event_config", "checkin_enabled")
