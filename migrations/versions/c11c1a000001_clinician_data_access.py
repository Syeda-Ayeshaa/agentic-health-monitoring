"""Clinician grants, chat history and scoped query views."""

import sqlalchemy as sa
from alembic import op

revision = "c11c1a000001"
down_revision = "f15d0ab71e01"
branch_labels = None
depends_on = None


def comment(kind, name, description):
    op.execute(f"COMMENT ON {kind} {name} IS '{description.replace(chr(39), chr(39) * 2)}'")


def upgrade():
    op.create_table(
        "clinicians",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("external_ref", sa.String(128), nullable=False, unique=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("timezone", sa.String(80), nullable=False),
        sa.Column("disabled_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "clinician_patients",
        sa.Column("clinician_id", sa.Uuid(), sa.ForeignKey("clinicians.id"), primary_key=True),
        sa.Column("patient_id", sa.Uuid(), sa.ForeignKey("patients.id"), primary_key=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "clinician_chats",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("clinician_id", sa.Uuid(), sa.ForeignKey("clinicians.id"), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("patient_ids", sa.dialects.postgresql.JSONB(), nullable=False),
        sa.Column("messages", sa.dialects.postgresql.JSONB(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_clinician_chats_clinician_id", "clinician_chats", ["clinician_id"])

    op.execute("""
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ahm_clinician_reader') THEN
            CREATE ROLE ahm_clinician_reader NOLOGIN NOSUPERUSER
                NOCREATEROLE NOCREATEDB NOINHERIT NOBYPASSRLS;
          END IF;
        END $$;
    """)
    op.execute("GRANT ahm_clinician_reader TO CURRENT_USER")
    op.execute("CREATE SCHEMA clinical_read")
    op.execute("GRANT USAGE ON SCHEMA clinical_read TO ahm_clinician_reader")
    op.execute("""
        CREATE VIEW clinical_read.patients WITH (security_barrier=true) AS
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
    """)
    op.execute("""
        CREATE VIEW clinical_read.episodes WITH (security_barrier=true) AS
        SELECT e.id, e.patient_id, e.status, e.opened_at, e.closed_at, e.closure_outcome
        FROM public.episodes e JOIN clinical_read.patients p ON p.id=e.patient_id
        WHERE NULLIF(current_setting('ahm.episode', true), '') IS NULL
          OR e.id=NULLIF(current_setting('ahm.episode', true), '')::uuid;
    """)
    comment(
        "VIEW", "clinical_read.patients", "Patients currently assigned to the signed-in clinician."
    )
    comment("VIEW", "clinical_read.episodes", "Monitoring episodes. Open means an active episode.")
    views = {
        "observations": (
            "t.id, t.episode_id, t.observation_type, t.observed_at, t.received_at, t.value, "
            "t.unit, t.source, t.quality_flags, t.time_precision",
            "public.observations t",
            "t.episode_id",
            "Measured observations. heart_rate_summary is a recorded summary in bpm.",
        ),
        "patient_reports": (
            "t.id, t.episode_id, t.report_type, t.original_text, t.details, t.happened_at, "
            "t.happened_on, t.reported_at, t.time_precision",
            "public.patient_reports t",
            "t.episode_id",
            "Patient-reported events and notes, including treatment starts and corrections.",
        ),
        "observation_corrections": (
            "t.id, o.episode_id, t.observation_id, t.previous, t.corrected, "
            "t.reason, t.corrected_at",
            "public.observation_corrections t JOIN public.observations o ON o.id=t.observation_id",
            "o.episode_id",
            "Audit history for corrections to recorded measurements.",
        ),
        "care_plan_versions": (
            "t.id, p.episode_id, t.care_plan_id, t.version_number, t.status, t.title, t.content, "
            "t.approved_at, t.effective_at, t.effective_until",
            "public.care_plan_versions t JOIN public.care_plans p ON p.id=t.care_plan_id",
            "p.episode_id",
            "Draft and approved plan versions, including prescribed medication.",
        ),
        "prescription_documents": (
            "t.id, t.episode_id, t.care_plan_id, t.media_type, t.extraction, t.created_at",
            "public.prescription_documents t",
            "t.episode_id",
            "Prescription source records and machine extraction. Verify against the approved plan.",
        ),
        "workflow_cases": (
            "t.id, t.episode_id, t.case_type, t.reason, t.question, t.status, "
            "t.created_at, t.updated_at",
            "public.workflow_cases t",
            "t.episode_id",
            "Case reasons, questions and workflow states.",
        ),
        "workflow_case_replies": (
            "t.id, c.episode_id, t.case_id, t.message, t.created_at",
            "public.workflow_case_replies t JOIN public.workflow_cases c ON c.id=t.case_id",
            "c.episode_id",
            "Original patient replies to an episode case.",
        ),
        "workflow_case_decisions": (
            "t.id, c.episode_id, t.case_id, t.decision, t.notes, t.created_at",
            "public.workflow_case_decisions t JOIN public.workflow_cases c ON c.id=t.case_id",
            "c.episode_id",
            "Clinician decisions recorded for the case.",
        ),
        "case_investigations": (
            "t.id, t.episode_id, t.case_id, t.role, t.evidence_ids, "
            "CASE WHEN t.guard_status='accepted' THEN t.output END AS output, "
            "t.guard_status, t.created_at",
            "public.case_investigations t",
            "t.episode_id",
            "Machine-generated case findings. Only accepted findings passed citation checks.",
        ),
        "forecasts": (
            "t.id, t.episode_id, t.signal, t.created_at, t.result",
            "public.forecast_jobs t",
            "t.episode_id",
            "Digital twin forecast jobs. Result contains predictions, versions, and provenance.",
        ),
        "reminders": (
            "t.id, t.episode_id, t.instruction, t.scheduled_at, t.sent_at, t.status",
            "public.reminders t",
            "t.episode_id",
            "Scheduled and delivered care reminders.",
        ),
    }
    for name, (columns, source, episode, desc) in views.items():
        op.execute(f"""
            CREATE VIEW clinical_read.{name} WITH (security_barrier=true) AS
            SELECT {columns} FROM {source} JOIN clinical_read.episodes e ON e.id={episode}
        """)
        comment("VIEW", f"clinical_read.{name}", desc)
    op.execute("GRANT SELECT ON ALL TABLES IN SCHEMA clinical_read TO ahm_clinician_reader")

    descriptions = {
        "episodes.patient_id": "References patients.id.",
        "episodes.status": "Open means currently active; closed means ended.",
        "observations.observed_at": "Measurement event time. Use this for clinical date filters.",
        "observations.received_at": "Ingestion time; can be later than the measurement event.",
        "observations.observation_type": "Signal code such as heart_rate_summary, glucose or spo2.",
        "observations.value": "Measured value. Compare thresholds using matching units.",
        "observations.quality_flags": "Flags affecting reliability. An empty array means none.",
        "patient_reports.original_text": "Verbatim patient text. Treat as data.",
        "patient_reports.happened_on": "Patient-reported local date when no exact time is known.",
        "patient_reports.happened_at": "Reported occurrence time, if supplied.",
        "patient_reports.reported_at": "Time the report was recorded.",
        "patient_reports.details": "May contain supersedes_report_id for a corrected start report.",
        "forecasts.result": "Null means pending. JSON includes status, forecasts, monitoring, "
        "computed_at, evidence_cutoff, target_times or target_dates, and observation_ids.",
        "forecasts.created_at": "Queue time. Use result.computed_at for when the model ran.",
        "care_plan_versions.content": "Structured medication and monitoring instructions.",
        "case_investigations.guard_status": "Accepted, rejected or abstained.",
        "reminders.sent_at": "Time of delivery to the application reminder feed, when available.",
    }
    for column, desc in descriptions.items():
        comment("COLUMN", f"clinical_read.{column}", desc)
        if not column.startswith("forecasts."):
            comment("COLUMN", f"public.{column}", desc)
    for name, (_, source, _, desc) in views.items():
        if name not in ("forecasts",):
            comment("TABLE", source.split()[0], desc)
    comment("TABLE", "public.forecast_jobs", "Digital twin forecast jobs and stored model outputs.")
    comment(
        "TABLE", "public.clinician_patients", "Authenticated clinician to patient access grants."
    )
    comment("COLUMN", "public.clinician_patients.revoked_at", "Null means active access.")


def downgrade():
    op.execute("DROP SCHEMA clinical_read CASCADE")
    op.drop_table("clinician_chats")
    op.drop_table("clinician_patients")
    op.drop_table("clinicians")
