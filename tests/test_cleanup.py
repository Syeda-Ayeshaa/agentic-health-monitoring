from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.models.care_plans import CarePlanContent
from app.models.observations import ObservationInput
from app.models.prescriptions import ExtractedMedication, PrescriptionExtraction
from app.services.observations import _same_payload, _timeline_report
from app.services.prescriptions import _care_plan_content
from app.services.rag import _redact_identity


def test_large_incomplete_extraction_stays_valid_and_preserves_original():
    extraction = PrescriptionExtraction(
        medications=[ExtractedMedication(medication_name="Unsupported medicine") for _ in range(30)]
    )
    before = extraction.model_dump()
    content = CarePlanContent.model_validate(_care_plan_content(extraction))
    assert len(content.unresolved_fields) == 180
    assert content.medications[0].medication_name == "Unresolved medication"
    assert extraction.model_dump() == before


def test_replay_with_changed_precision_conflicts():
    item = ObservationInput(
        source_event_id="a",
        observation_type="glucose",
        observed_at=datetime.now(UTC),
        value=100,
        unit="mg/dL",
        time_precision="exact",
    )
    existing = SimpleNamespace(**item.model_dump(exclude={"metadata"}), metadata_json={})
    assert _same_payload(existing, item)
    existing.time_precision = "unknown"
    assert not _same_payload(existing, item)


def test_report_timeline_uses_report_offset_field():
    row = SimpleNamespace(
        id=uuid4(),
        happened_at=datetime.now(UTC),
        reported_at=datetime.now(UTC),
        happened_on=None,
        report_type="note",
        original_text="Synthetic",
        details={},
        happened_offset_minutes=330,
        time_precision="exact",
    )
    result = _timeline_report(row)
    assert result["report_offset_minutes"] == 330
    assert "observed_offset_minutes" not in result


def test_partial_identity_is_removed_from_summary():
    patient = SimpleNamespace(display_name="Synthetic Devika Rao", external_ref="DEMO-123")
    assert "Devika" not in _redact_identity("Devika reported a symptom", patient)


@pytest.mark.asyncio
async def test_heartbeat_failure_cancels_work_and_schedules_retry(monkeypatch):
    import asyncio
    from datetime import timedelta

    from app.services import workflows

    cancelled = asyncio.Event()
    job = {
        "id": uuid4(),
        "job_type": "case.start",
        "payload": {"case_id": str(uuid4())},
        "attempts": 1,
        "max_attempts": 8,
        "worker_id": "test-worker",
    }
    failed = []

    async def claim(*args):
        return job

    async def work(*args):
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    async def heartbeat(*args):
        raise RuntimeError("Synthetic lost database connection")

    async def fail(*args):
        failed.append(args[1])

    monkeypatch.setattr(workflows, "JOB_LEASE", timedelta(milliseconds=3))
    monkeypatch.setattr(workflows, "claim_workflow_job", claim)
    monkeypatch.setattr(workflows, "_run_case_start", work)
    monkeypatch.setattr(workflows, "_heartbeat_job", heartbeat)
    monkeypatch.setattr(workflows, "_fail_job", fail)
    assert await asyncio.wait_for(workflows.process_one_workflow_job(None, None, "test-worker"), 2)
    assert cancelled.is_set()
    assert failed == [job]
