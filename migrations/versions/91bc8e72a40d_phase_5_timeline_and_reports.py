"""Phase 5 observation context, patient reports, corrections, and ingestion receipts

Revision ID: 91bc8e72a40d
Revises: 7a4e91d3c6b2
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "91bc8e72a40d"
down_revision: str | Sequence[str] | None = "7a4e91d3c6b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("observations", sa.Column("source_device", sa.String(length=160), nullable=True))
    op.add_column(
        "observations",
        sa.Column(
            "quality_flags",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column("observations", sa.Column("normalized_value", sa.Float(), nullable=True))
    op.add_column("observations", sa.Column("normalized_unit", sa.String(length=32), nullable=True))

    op.create_table(
        "ingestion_jobs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("episode_id", sa.UUID(), nullable=False),
        sa.Column("source", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="succeeded", nullable=False),
        sa.Column("received_count", sa.Integer(), nullable=False),
        sa.Column("created_count", sa.Integer(), nullable=False),
        sa.Column("duplicate_count", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(length=36), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("status = 'succeeded'", name="ck_ingestion_jobs_status"),
        sa.ForeignKeyConstraint(["episode_id"], ["episodes.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ingestion_jobs_episode_id", "ingestion_jobs", ["episode_id"])

    op.create_table(
        "patient_reports",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("patient_id", sa.UUID(), nullable=False),
        sa.Column("episode_id", sa.UUID(), nullable=False),
        sa.Column("report_type", sa.String(length=32), nullable=False),
        sa.Column("original_text", sa.String(length=4000), nullable=False),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("happened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("happened_on", sa.Date(), nullable=True),
        sa.Column("time_precision", sa.String(length=16), nullable=False),
        sa.Column(
            "reported_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "report_type IN ('treatment_start', 'dose_acknowledgement', 'symptom', "
            "'barrier', 'note')",
            name="ck_patient_reports_type",
        ),
        sa.CheckConstraint(
            "time_precision IN ('exact', 'date', 'approximate', 'unknown')",
            name="ck_patient_reports_precision",
        ),
        sa.ForeignKeyConstraint(["episode_id"], ["episodes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_patient_reports_episode_id", "patient_reports", ["episode_id"])

    op.create_table(
        "observation_corrections",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("observation_id", sa.UUID(), nullable=False),
        sa.Column("previous", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("corrected", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("reason", sa.String(length=1000), nullable=False),
        sa.Column("request_id", sa.String(length=36), nullable=False),
        sa.Column(
            "corrected_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["observation_id"], ["observations.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_observation_corrections_observation_id", "observation_corrections", ["observation_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_observation_corrections_observation_id", table_name="observation_corrections")
    op.drop_table("observation_corrections")
    op.drop_index("ix_patient_reports_episode_id", table_name="patient_reports")
    op.drop_table("patient_reports")
    op.drop_index("ix_ingestion_jobs_episode_id", table_name="ingestion_jobs")
    op.drop_table("ingestion_jobs")
    op.drop_column("observations", "normalized_unit")
    op.drop_column("observations", "normalized_value")
    op.drop_column("observations", "quality_flags")
    op.drop_column("observations", "source_device")
