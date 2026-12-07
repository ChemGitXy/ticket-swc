"""Allow admin manual multi-ticket issuance while keeping Excel batch initial owner unique.

Revision ID: 20261207_0002
Revises: 20261206_0001
Create Date: 2026-12-07 13:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261207_0002"
down_revision: Union[str, None] = "20261206_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("uq_tickets_event_initial_owner", "tickets", type_="unique")
    op.create_index(
        "uq_tickets_event_batch_initial_owner",
        "tickets",
        ["event_id", "initial_owner_id"],
        unique=True,
        postgresql_where=sa.text("import_batch_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_tickets_event_batch_initial_owner", table_name="tickets")
    op.create_unique_constraint(
        "uq_tickets_event_initial_owner",
        "tickets",
        ["event_id", "initial_owner_id"],
    )
