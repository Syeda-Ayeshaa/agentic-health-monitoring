"""Allow terminal dead-letter graph outbox events.

Revision ID: e5c041b27d93
Revises: d5a2b7190e64
Create Date: 2026-11-29
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e5c041b27d93"
down_revision: str | Sequence[str] | None = "d5a2b7190e64"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_graph_outbox_events_status", "graph_outbox_events", type_="check")
    op.create_check_constraint(
        "ck_graph_outbox_events_status",
        "graph_outbox_events",
        "status IN ('pending', 'processing', 'processed', 'failed', 'dead_letter')",
    )


def downgrade() -> None:
    op.execute("UPDATE graph_outbox_events SET status = 'failed' WHERE status = 'dead_letter'")
    op.drop_constraint("ck_graph_outbox_events_status", "graph_outbox_events", type_="check")
    op.create_check_constraint(
        "ck_graph_outbox_events_status",
        "graph_outbox_events",
        "status IN ('pending', 'processing', 'processed', 'failed')",
    )
