"""Medication review jobs, episode closure outcomes and reminder subscription."""

import sqlalchemy as sa
from alembic import op

revision = "d14c7f532a91"
down_revision = "c2d4e6f8a0b1"
branch_labels = None
depends_on = None

OLD = "job_type IN ('case.start', 'case.resume', 'reminder.deliver', 'reminder.expand_schedule')"
NEW = OLD[:-1] + ", 'medication.course_review')"


def upgrade():
    op.add_column("episodes", sa.Column("closure_outcome", sa.String(1000)))
    op.add_column("episodes", sa.Column("reminder_subscribed_at", sa.DateTime(timezone=True)))
    op.drop_constraint("ck_workflow_jobs_type", "workflow_jobs", type_="check")
    op.create_check_constraint("ck_workflow_jobs_type", "workflow_jobs", NEW)
    op.execute("""
        INSERT INTO workflow_jobs (id, job_type, payload, idempotency_key, available_at)
        SELECT gen_random_uuid(), 'medication.course_review',
               jsonb_build_object('schedule_id', s.id),
               'medication.course_review:' || s.id,
               (((s.schedule_spec->>'end_date')::date + 1)::timestamp
                   AT TIME ZONE (s.schedule_spec->>'timezone'))
        FROM reminder_schedules s
        JOIN episodes e ON e.id = s.episode_id
        JOIN care_plan_versions p ON p.id = s.plan_version_id
        WHERE s.source_type = 'medication' AND s.schedule_spec->>'end_date' IS NOT NULL
          AND s.status IN ('active', 'ended') AND e.status = 'open' AND p.status = 'approved'
          AND ((s.schedule_spec->>'end_date')::date + 1)::timestamp
              AT TIME ZONE (s.schedule_spec->>'timezone') >= now()
        ON CONFLICT (idempotency_key) DO NOTHING
    """)


def downgrade():
    op.execute("DELETE FROM workflow_jobs WHERE job_type = 'medication.course_review'")
    op.drop_constraint("ck_workflow_jobs_type", "workflow_jobs", type_="check")
    op.create_check_constraint("ck_workflow_jobs_type", "workflow_jobs", OLD)
    op.drop_column("episodes", "reminder_subscribed_at")
    op.drop_column("episodes", "closure_outcome")
