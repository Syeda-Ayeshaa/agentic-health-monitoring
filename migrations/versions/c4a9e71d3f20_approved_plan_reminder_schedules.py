"""Create approved-plan reminder schedules and recurring occurrences.

Revision ID: c4a9e71d3f20
Revises: b7c2d30f91a4
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c4a9e71d3f20"
down_revision: str | Sequence[str] | None = "b7c2d30f91a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reminder_schedules",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("episode_id", sa.UUID(), nullable=False),
        sa.Column("plan_version_id", sa.UUID(), nullable=False),
        sa.Column("source_type", sa.String(length=24), nullable=False),
        sa.Column("source_index", sa.Integer(), nullable=False),
        sa.Column("instruction", sa.String(length=500), nullable=False),
        sa.Column("source_schedule", sa.String(length=240), nullable=True),
        sa.Column("schedule_spec", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("active_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "source_type IN ('medication', 'plan_reminder')", name="ck_reminder_schedule_source"
        ),
        sa.CheckConstraint(
            "status IN ('active', 'needs_clarification', 'ended', 'cancelled')",
            name="ck_reminder_schedule_status",
        ),
        sa.ForeignKeyConstraint(["episode_id"], ["episodes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["plan_version_id"], ["care_plan_versions.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "plan_version_id", "source_type", "source_index", name="uq_plan_reminder_source"
        ),
    )
    op.create_index(
        "ix_reminder_schedules_episode_status",
        "reminder_schedules",
        ["episode_id", "status"],
    )
    op.add_column("reminders", sa.Column("schedule_id", sa.UUID(), nullable=True))
    op.add_column("reminders", sa.Column("occurrence_key", sa.String(length=32), nullable=True))
    op.create_foreign_key(
        "fk_reminders_schedule_id_reminder_schedules",
        "reminders",
        "reminder_schedules",
        ["schedule_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_unique_constraint(
        "uq_reminder_schedule_occurrence", "reminders", ["schedule_id", "occurrence_key"]
    )
    op.drop_constraint("ck_workflow_jobs_type", "workflow_jobs", type_="check")
    op.create_check_constraint(
        "ck_workflow_jobs_type",
        "workflow_jobs",
        "job_type IN ('case.start', 'case.resume', 'reminder.deliver', 'reminder.expand_schedule')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_workflow_jobs_type", "workflow_jobs", type_="check")
    op.create_check_constraint(
        "ck_workflow_jobs_type",
        "workflow_jobs",
        "job_type IN ('case.start', 'case.resume', 'reminder.deliver')",
    )
    op.drop_constraint("uq_reminder_schedule_occurrence", "reminders", type_="unique")
    op.drop_constraint(
        "fk_reminders_schedule_id_reminder_schedules", "reminders", type_="foreignkey"
    )
    op.drop_column("reminders", "occurrence_key")
    op.drop_column("reminders", "schedule_id")
    op.drop_index("ix_reminder_schedules_episode_status", table_name="reminder_schedules")
    op.drop_table("reminder_schedules")
