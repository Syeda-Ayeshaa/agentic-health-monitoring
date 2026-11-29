"""Preserve source timestamp offsets and precision for Phase 5 events.

Revision ID: a3f18e6b0c92
Revises: 91bc8e72a40d
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a3f18e6b0c92"
down_revision: str | Sequence[str] | None = "91bc8e72a40d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("observations", sa.Column("observed_offset_minutes", sa.Integer()))
    op.add_column(
        "observations",
        sa.Column("time_precision", sa.String(length=16), server_default="unknown", nullable=False),
    )
    op.create_check_constraint(
        "ck_observations_time_precision",
        "observations",
        "time_precision IN ('exact', 'minute', 'approximate', 'unknown')",
    )
    op.add_column("patient_reports", sa.Column("happened_offset_minutes", sa.Integer()))


def downgrade() -> None:
    op.drop_column("patient_reports", "happened_offset_minutes")
    op.drop_constraint("ck_observations_time_precision", "observations", type_="check")
    op.drop_column("observations", "time_precision")
    op.drop_column("observations", "observed_offset_minutes")
