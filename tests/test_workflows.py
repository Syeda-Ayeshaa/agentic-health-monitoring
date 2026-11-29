from datetime import UTC
from zoneinfo import ZoneInfo

import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command
from pydantic import ValidationError

from app.models.workflows import ReminderScheduleCreate
from app.services.workflow_graph import compile_case_workflow
from app.services.workflows import _quiet_adjusted_due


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
    adjusted = _quiet_adjusted_due(payload)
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
    gap_adjusted = _quiet_adjusted_due(dst_gap)
    local_adjusted = gap_adjusted.astimezone(ZoneInfo("America/New_York"))
    assert local_adjusted.isoformat() == "2026-03-08T03:00:00-04:00"
    assert adjusted.tzinfo == UTC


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
