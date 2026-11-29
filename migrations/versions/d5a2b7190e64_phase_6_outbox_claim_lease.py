"""Add claim lease timestamp to the graph outbox.

Revision ID: d5a2b7190e64
Revises: ce712a90b4f1
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d5a2b7190e64"
down_revision: str | Sequence[str] | None = "ce712a90b4f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("graph_outbox_events", sa.Column("claimed_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("graph_outbox_events", "claimed_at")
