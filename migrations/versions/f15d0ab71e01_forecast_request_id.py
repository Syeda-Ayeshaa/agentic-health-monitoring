"""Correlate forecast jobs with their originating ingestion or correction."""

import sqlalchemy as sa
from alembic import op

revision = "f15d0ab71e01"
down_revision = "d14c7f532a91"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("forecast_jobs", sa.Column("request_id", sa.String(36)))


def downgrade():
    op.drop_column("forecast_jobs", "request_id")
