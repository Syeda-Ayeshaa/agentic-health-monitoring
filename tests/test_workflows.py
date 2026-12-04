import asyncio
from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command
from pydantic import ValidationError

from app.models.care_plans import CarePlanContent
from app.models.workflows import ReminderScheduleCreate
from app.services.reminder_time import adjust_for_quiet_hours, resolve_local_datetime
from app.services.workflow_graph import compile_case_workflow


def test_reminder_schedule_requires_aware_time_valid_timezone_and_paired_quiet_hours():
    base = {
        "plan_version_id": "b5b72eac-e8f6-4685-8c80-43a265e8686c",
        "instruction_index": 0,
        "due_at": "2026-11-29T16:00:00Z",
        "timezone": "Asia/Kolkata",
        "idempotency_key": "reminder-1",
    }
    assert ReminderScheduleCreate.model_validate(base).timezone == "Asia/Kolkata"
    for invalid in (
        {**base, "due_at": "2026-11-29T16:00:00"},
        {**base, "timezone": "Mars/Olympus"},
        {**base, "quiet_hours_start": "22:00"},
        {**base, "quiet_hours_start": "22:00", "quiet_hours_end": "22:00"},
    ):
        with pytest.raises(ValidationError):
            ReminderScheduleCreate.model_validate(invalid)


def test_quiet_hours_adjust_one_shot_reminder_and_resolve_dst_gap():
    payload = ReminderScheduleCreate.model_validate(
        {
            "plan_version_id": "b5b72eac-e8f6-4685-8c80-43a265e8686c",
            "instruction_index": 0,
            "due_at": "2026-11-30T03:30:00-05:00",
            "timezone": "America/New_York",
            "idempotency_key": "quiet-1",
            "quiet_hours_start": "22:00",
            "quiet_hours_end": "07:00",
        }
    )
    adjusted = adjust_for_quiet_hours(
        payload.due_at, payload.timezone, payload.quiet_hours_start, payload.quiet_hours_end
    )
    assert adjusted.astimezone(ZoneInfo("America/New_York")).isoformat() == (
        "2026-11-30T07:00:00-05:00"
    )

    dst_gap = ReminderScheduleCreate.model_validate(
        {
            "plan_version_id": "b5b72eac-e8f6-4685-8c80-43a265e8686c",
            "instruction_index": 0,
            "due_at": "2026-03-08T01:45:00-05:00",
            "timezone": "America/New_York",
            "idempotency_key": "quiet-gap-1",
            "quiet_hours_start": "22:00",
            "quiet_hours_end": "02:30",
        }
    )
    gap_adjusted = adjust_for_quiet_hours(
        dst_gap.due_at, dst_gap.timezone, dst_gap.quiet_hours_start, dst_gap.quiet_hours_end
    )
    local_adjusted = gap_adjusted.astimezone(ZoneInfo("America/New_York"))
    assert local_adjusted.isoformat() == "2026-03-08T03:00:00-04:00"
    assert adjusted.tzinfo == UTC


def test_approved_plan_schedule_requires_explicit_valid_local_times():
    plan = CarePlanContent.model_validate(
        {
            "medications": [
                {
                    "medication_name": "Fictional medication",
                    "schedule": "twice daily",
                    "reminder_schedule": {
                        "frequency": "daily",
                        "local_times": ["08:00", "20:00"],
                        "timezone": "Asia/Kolkata",
                    },
                }
            ]
        }
    )
    assert plan.medications[0].reminder_schedule.local_times == ["08:00", "20:00"]

    for schedule in (
        {"frequency": "daily", "local_times": ["morning"], "timezone": "UTC"},
        {
            "frequency": "daily",
            "local_times": ["08:00"],
            "timezone": "UTC",
            "weekdays": [0],
        },
        {"frequency": "weekly", "local_times": ["08:00"], "timezone": "UTC"},
        {
            "frequency": "daily",
            "local_times": ["08:00", "08:00"],
            "timezone": "UTC",
        },
    ):
        with pytest.raises(ValidationError):
            CarePlanContent.model_validate(
                {"medications": [{"medication_name": "Fictional", "reminder_schedule": schedule}]}
            )


def test_recurring_local_time_resolves_dst_gap_deterministically():
    resolved = resolve_local_datetime(datetime(2026, 3, 8).date(), time(2, 30), "America/New_York")
    assert resolved.astimezone(ZoneInfo("America/New_York")).isoformat() == (
        "2026-03-08T03:00:00-04:00"
    )


@pytest.mark.asyncio
async def test_case_graph_persists_interrupt_and_resumes_from_patient_reply():
    checkpointer = MemorySaver()
    graph = compile_case_workflow(checkpointer)
    config = {"configurable": {"thread_id": "case:test-thread"}}
    initial = {
        "case_id": "case-1",
        "episode_id": "episode-1",
        "question": "Did you start the plan?",
    }
    await graph.ainvoke(initial, config)
    paused = await graph.aget_state(config)
    assert paused.next == ("wait_for_patient",)
    assert paused.tasks[0].interrupts[0].value["waiting_for"] == "patient_reply"

    reply = {"reply_id": "reply-1", "message": "I started on Thursday."}
    completed = await graph.ainvoke(Command(resume=reply), config)
    assert completed["patient_reply"] == reply
    assert (await graph.aget_state(config)).next == ()


@pytest.mark.asyncio
async def test_worker_projects_while_case_job_waits_on_provider(monkeypatch):
    from app.services import workflows

    case_running = asyncio.Event()
    projected = asyncio.Event()

    async def case_job(*args):
        case_running.set()
        await asyncio.Future()

    async def project(*args):
        await case_running.wait()
        projected.set()
        return {"processed": 0}

    monkeypatch.setattr(workflows, "process_one_workflow_job", case_job)
    monkeypatch.setattr(workflows, "process_graph_outbox", project)
    worker = asyncio.create_task(workflows.run_worker(None, None, driver=object()))
    try:
        await asyncio.wait_for(projected.wait(), timeout=2)
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
