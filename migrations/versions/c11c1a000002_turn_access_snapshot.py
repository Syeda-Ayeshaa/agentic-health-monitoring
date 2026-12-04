"""Bind queries to a turn's access snapshot in addition to current grants."""

from alembic import op

revision = "c11c1a000002"
down_revision = "c11c1a000001"
branch_labels = None
depends_on = None


def replace_view(snapshot_filter):
    op.execute(f"""
        CREATE OR REPLACE VIEW clinical_read.patients WITH (security_barrier=true) AS
        SELECT p.id, p.external_ref, p.display_name, p.created_at FROM public.patients p
        WHERE EXISTS (
          SELECT 1 FROM public.clinician_patients a JOIN public.clinicians c ON c.id=a.clinician_id
          WHERE a.patient_id=p.id AND a.revoked_at IS NULL AND c.disabled_at IS NULL
            AND c.id=NULLIF(current_setting('ahm.clinician', true), '')::uuid
        )
        AND (NULLIF(current_setting('ahm.episode', true), '') IS NULL OR EXISTS (
          SELECT 1 FROM public.episodes e WHERE e.patient_id=p.id
            AND e.id=NULLIF(current_setting('ahm.episode', true), '')::uuid
        ))
        {snapshot_filter}
    """)


def upgrade():
    replace_view("""
        AND (NULLIF(current_setting('ahm.patients', true), '') IS NULL
          OR p.id=ANY(NULLIF(current_setting('ahm.patients', true), '')::uuid[]))
    """)


def downgrade():
    replace_view("")
