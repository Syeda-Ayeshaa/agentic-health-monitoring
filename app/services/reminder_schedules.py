from datetime import UTC, datetime, time, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.care_plans import RecurringReminderSchedule
from app.models.entities import (
    CarePlanVersion,
    GraphOutboxEvent,
    Reminder,
    ReminderSchedule,
    WorkflowJob,
)
from app.services.reminder_time import adjust_for_quiet_hours, resolve_local_datetime

EXPANSION_DAYS = 14
EXPANSION_REFRESH_DAYS = 7
MAX_OCCURRENCES_PER_EXPANSION = 250


def _enqueue_expand_job(
    session: AsyncSession, schedule: ReminderSchedule, available_at: datetime, run_key: str
) -> None:
    session.add(
        WorkflowJob(
            job_type="reminder.expand_schedule",
            payload={"schedule_id": str(schedule.id)},
            idempotency_key=f"reminder.expand:{schedule.id}:{run_key}",
            available_at=available_at,
        )
    )


def _display_schedule(source_schedule: str | None, spec: dict) -> str:
    if source_schedule:
        return source_schedule[:240]
    cadence = spec["frequency"]
    times = ", ".join(spec["local_times"])
    return f"{cadence} at {times} ({spec['timezone']})"[:240]


def _schedule_sources(content: dict):
    for index, medication in enumerate(content.get("medications") or []):
        name = medication.get("medication_name")
        if name and name != "Unresolved medication":
            yield (
                "medication",
                index,
                f"Medication reminder: {name}"[:500],
                medication.get("schedule"),
                medication.get("reminder_schedule"),
                medication.get("unresolved_fields") or [],
            )
    for index, reminder in enumerate(content.get("reminders") or []):
        yield (
            "plan_reminder",
            index,
            reminder.get("instruction") or "Plan reminder",
            reminder.get("schedule"),
            reminder.get("schedule_spec"),
            reminder.get("unresolved_fields") or [],
        )


async def activate_version_schedules(
    session: AsyncSession,
    episode_id: UUID,
    version: CarePlanVersion,
    effective_at: datetime,
    prior_versions: list[CarePlanVersion],
) -> list[ReminderSchedule]:
    """Persist approved schedules and enqueue bounded occurrence expansion atomically."""
    for prior in prior_versions:
        prior_schedules = list(
            await session.scalars(
                select(ReminderSchedule).where(
                    ReminderSchedule.plan_version_id == prior.id,
                    ReminderSchedule.status == "active",
                )
            )
        )
        for schedule in prior_schedules:
            schedule.active_until = effective_at
        await session.execute(
            update(Reminder)
            .where(
                Reminder.plan_version_id == prior.id,
                Reminder.status == "scheduled",
                Reminder.scheduled_at >= effective_at,
            )
            .values(status="cancelled")
        )

    created: list[ReminderSchedule] = []
    for source_type, index, instruction, source_schedule, raw_spec, unresolved in _schedule_sources(
        version.content or {}
    ):
        is_resolved = raw_spec is not None and not any(
            field in unresolved for field in ("medication_name", "schedule", "instruction")
        )
        spec = raw_spec if is_resolved else None
        schedule = ReminderSchedule(
            episode_id=episode_id,
            plan_version_id=version.id,
            source_type=source_type,
            source_index=index,
            instruction=instruction,
            source_schedule=source_schedule,
            schedule_spec=spec,
            status="active" if spec else "needs_clarification",
        )
        session.add(schedule)
        await session.flush()
        created.append(schedule)
        if spec:
            parsed = RecurringReminderSchedule.model_validate(spec)
            zone = ZoneInfo(parsed.timezone)
            start_date = parsed.start_date or effective_at.astimezone(zone).date()
            if parsed.end_date and parsed.end_date < start_date:
                schedule.status = "needs_clarification"
                schedule.schedule_spec = None
                continue
            start_at = resolve_local_datetime(start_date, time.min, parsed.timezone)
            available_at = max(effective_at, start_at)
            _enqueue_expand_job(
                session,
                schedule,
                available_at,
                run_key=start_date.isoformat(),
            )
    return created


async def expand_reminder_schedule(
    sessions: async_sessionmaker[AsyncSession], schedule_id: UUID, now: datetime | None = None
) -> int:
    now = now or datetime.now(UTC)
    created_count = 0
    async with sessions() as session, session.begin():
        schedule = await session.scalar(
            select(ReminderSchedule).where(ReminderSchedule.id == schedule_id).with_for_update()
        )
        if schedule is None or schedule.status != "active":
            return 0
        plan = await session.get(CarePlanVersion, schedule.plan_version_id)
        if (
            plan is None
            or plan.status not in {"approved", "superseded"}
            or plan.effective_at is None
        ):
            schedule.status = "cancelled"
            return 0
        spec = RecurringReminderSchedule.model_validate(schedule.schedule_spec)
        zone = ZoneInfo(spec.timezone)
        today = now.astimezone(zone).date()
        start_date = max(
            today,
            spec.start_date or plan.effective_at.astimezone(zone).date(),
            plan.effective_at.astimezone(zone).date(),
        )
        horizon_end = today + timedelta(days=EXPANSION_DAYS - 1)
        end_date = min(horizon_end, spec.end_date) if spec.end_date else horizon_end
        occurrence_total = 0
        day = start_date
        while day <= end_date:
            matches = spec.frequency == "daily" or day.weekday() in spec.weekdays
            if matches:
                for local_value in spec.local_times:
                    if occurrence_total >= MAX_OCCURRENCES_PER_EXPANSION:
                        break
                    local_time = time.fromisoformat(local_value)
                    due_at = resolve_local_datetime(day, local_time, spec.timezone)
                    occurrence_total += 1
                    if due_at < now or due_at < plan.effective_at:
                        continue
                    if plan.effective_until and due_at >= plan.effective_until:
                        continue
                    if schedule.active_until and due_at >= schedule.active_until:
                        continue
                    if spec.end_date and day > spec.end_date:
                        continue
                    occurrence_key = f"{day.isoformat()}T{local_time.strftime('%H:%M')}"
                    reminder_id = uuid4()
                    adjusted_due = adjust_for_quiet_hours(
                        due_at,
                        spec.timezone,
                        spec.quiet_hours_start,
                        spec.quiet_hours_end,
                    )
                    result = await session.execute(
                        insert(Reminder)
                        .values(
                            id=reminder_id,
                            episode_id=schedule.episode_id,
                            plan_version_id=schedule.plan_version_id,
                            schedule_id=schedule.id,
                            occurrence_key=occurrence_key,
                            instruction_index=schedule.source_index,
                            instruction=schedule.instruction,
                            source_schedule=_display_schedule(
                                schedule.source_schedule, spec.model_dump(mode="json")
                            ),
                            requested_due_at=due_at,
                            scheduled_at=adjusted_due,
                            timezone=spec.timezone,
                            quiet_hours_start=spec.quiet_hours_start,
                            quiet_hours_end=spec.quiet_hours_end,
                            status="scheduled",
                            idempotency_key=f"auto:{schedule.id}:{occurrence_key}",
                        )
                        .on_conflict_do_nothing(index_elements=[Reminder.idempotency_key])
                        .returning(Reminder.id)
                    )
                    if result.scalar_one_or_none() is None:
                        continue
                    created_count += 1
                    session.add(
                        WorkflowJob(
                            job_type="reminder.deliver",
                            payload={"reminder_id": str(reminder_id)},
                            idempotency_key=f"reminder.deliver:{reminder_id}",
                            available_at=adjusted_due,
                        )
                    )
                    session.add(
                        GraphOutboxEvent(
                            aggregate_type="episode",
                            aggregate_id=schedule.episode_id,
                            event_type="reminder.scheduled",
                            payload={
                                "episode_id": str(schedule.episode_id),
                                "source_id": str(reminder_id),
                            },
                        )
                    )
            day += timedelta(days=1)

        schedule.updated_at = now
        schedule_finished = bool(
            (spec.end_date and end_date >= spec.end_date)
            or (
                plan.effective_until
                and plan.effective_until <= now + timedelta(days=EXPANSION_DAYS)
            )
        )
        next_day = today + timedelta(days=EXPANSION_REFRESH_DAYS)
        if schedule_finished:
            schedule.status = "ended"
        elif spec.end_date is None or next_day <= spec.end_date:
            next_at = resolve_local_datetime(next_day, time.min, spec.timezone)
            if plan.effective_until and next_at >= plan.effective_until:
                schedule.status = "ended"
            else:
                _enqueue_expand_job(
                    session,
                    schedule,
                    next_at,
                    run_key=next_day.isoformat(),
                )
        else:
            schedule.status = "ended"
    return created_count
