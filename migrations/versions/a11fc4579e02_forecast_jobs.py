"""Durable episode forecast jobs and wearable summary inputs."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "a11fc4579e02"
down_revision = "e9a1b3c5d7f0"
branch_labels = None
depends_on = None

OLD = "observation_type IN ('glucose', 'insulin_delivery', 'meal')"
NEW = (
    OLD[:-1] + ", 'heart_rate_summary', 'sleep_summary', 'steps', "
    "'glucose_hourly', 'breathing_rate', 'spo2')"
)


def upgrade():
    op.drop_constraint("ck_observations_type", "observations", type_="check")
    op.create_check_constraint("ck_observations_type", "observations", NEW)
    op.create_table(
        "forecast_jobs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "episode_id",
            UUID(as_uuid=True),
            sa.ForeignKey("episodes.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("signal", sa.String(32), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "available_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("result", JSONB(none_as_null=True)),
    )
    op.create_index("ix_forecast_jobs_episode_id", "forecast_jobs", ["episode_id"])
    op.create_index(
        "ix_forecast_jobs_due",
        "forecast_jobs",
        ["available_at", "created_at"],
        postgresql_where=sa.text("result IS NULL"),
    )


def downgrade():
    op.drop_constraint("ck_observations_type", "observations", type_="check")
    op.create_check_constraint("ck_observations_type", "observations", OLD)
    op.drop_table("forecast_jobs")
