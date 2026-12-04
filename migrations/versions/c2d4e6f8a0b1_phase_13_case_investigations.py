"""Phase 13 case investigations and reply interpretations."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "c2d4e6f8a0b1"
down_revision = "a11fc4579e02"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "case_investigations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "case_id",
            UUID(as_uuid=True),
            sa.ForeignKey("workflow_cases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "episode_id",
            UUID(as_uuid=True),
            sa.ForeignKey("episodes.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("role", sa.String(24), nullable=False),
        sa.Column("prompt_version", sa.String(40), nullable=False),
        sa.Column("model_name", sa.String(160), nullable=False),
        sa.Column(
            "evidence_ids",
            JSONB,
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "output",
            JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("guard_status", sa.String(16), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('investigator', 'reply_interpreter')",
            name="ck_case_investigations_role",
        ),
        sa.CheckConstraint(
            "guard_status IN ('accepted', 'abstained', 'rejected')",
            name="ck_case_investigations_guard_status",
        ),
    )
    op.create_index("ix_case_investigations_episode_id", "case_investigations", ["episode_id"])
    op.create_index(
        "ix_case_investigations_case_created",
        "case_investigations",
        ["case_id", "created_at"],
    )


def downgrade():
    op.drop_index("ix_case_investigations_case_created", table_name="case_investigations")
    op.drop_index("ix_case_investigations_episode_id", table_name="case_investigations")
    op.drop_table("case_investigations")
