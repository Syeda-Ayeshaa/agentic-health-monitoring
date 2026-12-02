"""Schedule graph outbox retries without busy-looping.

Revision ID: e9a1b3c5d7f0
Revises: c4a9e71d3f20
"""

import sqlalchemy as sa
from alembic import op

revision = "e9a1b3c5d7f0"
down_revision = "c4a9e71d3f20"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "graph_outbox_events",
        sa.Column(
            "available_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )


def downgrade():
    op.drop_column("graph_outbox_events", "available_at")
