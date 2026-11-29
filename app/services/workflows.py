import asyncio
import logging
from datetime import UTC, datetime, time, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import AppError, ErrorCode
from app.models.entities import (
    AuditEvent,
    CarePlan,
    CarePlanVersion,
    Episode,
    GraphOutboxEvent,
    NotificationDelivery,
    PatientReport,
    Reminder,
    ReminderAcknowledgment,
    WorkflowCase,
    WorkflowCaseDecision,
    WorkflowCaseReply,
    WorkflowJob,
)
from app.models.workflows import (
    ReminderAcknowledgeCreate,
    ReminderScheduleCreate,
    WorkflowCaseCreate,
    WorkflowCaseDecisionCreate,
    WorkflowCaseReplyCreate,
)
from app.services.graph_projection import process_graph_outbox
from app.services.workflow_graph import compile_case_workflow

logger = logging.getLogger(__name__)
JOB_LEASE = timedelta(seconds=30)


def _audit(
    session: AsyncSession,
    event_type: str,
    resource_type: str,
    resource_id: UUID,
    request_id: str,
    details: dict | None = None,
) -> None:
    session.add(
        AuditEvent(
            event_type=event_type,
            resource_type=resource_type,
            resource_id=resource_id,
            request_id=request_id,
            details=details or {},
        )
    )


def _enqueue_job(
    session: AsyncSession,
    job_type: str,
    payload: dict,
    key: str,
    available_at: datetime | None = None,
) -> WorkflowJob:
    job = WorkflowJob(
        job_type=job_type,
        payload=payload,
        idempotency_key=key,
        available_at=available_at or datetime.now(UTC),
    )
    session.add(job)
    return job


def _enqueue_graph_event(
    session: AsyncSession, episode_id: UUID, event_type: str, source_id: UUID
) -> None:
    session.add(
        GraphOutboxEvent(
            aggregate_type="episode",
            aggregate_id=episode_id,
            event_type=event_type,
            payload={"episode_id": str(episode_id), "source_id": str(source_id)},
        )
    )


async def create_case(
    session: AsyncSession, episode_id: UUID, data: WorkflowCaseCreate, request_id: str
) -> WorkflowCase:
    async with session.begin():
        if await session.scalar(select(Episode.id).where(Episode.id == episode_id)) is None:
            raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
        case_id = uuid4()
        case = WorkflowCase(
            id=case_id,
            episode_id=episode_id,
            case_type=data.case_type,
            reason=data.reason,
            question=data.question,
            status="queued",
            thread_id=f"case:{case_id}",
        )
        session.add(case)
        _enqueue_job(
            session,
            "case.start",
            {"case_id": str(case_id)},
            f"case.start:{case_id}",
        )
        _enqueue_graph_event(session, episode_id, "workflow_case.created", case_id)
        _audit(session, "workflow_case.created", "workflow_case", case_id, request_id)
        await session.flush()
    return case


async def get_case(session: AsyncSession, case_id: UUID) -> WorkflowCase:
    case = await session.scalar(select(WorkflowCase).where(WorkflowCase.id == case_id))
    if case is None:
        raise AppError(ErrorCode.NOT_FOUND, "Workflow case not found.", 404)
    case.replies = list(
        await session.scalars(
            select(WorkflowCaseReply)
            .where(WorkflowCaseReply.case_id == case_id)
            .order_by(WorkflowCaseReply.created_at)
        )
    )
    case.decisions = list(
        await session.scalars(
            select(WorkflowCaseDecision)
            .where(WorkflowCaseDecision.case_id == case_id)
            .order_by(WorkflowCaseDecision.created_at)
        )
    )
    return case


async def create_case_reply(
    session: AsyncSession,
    case_id: UUID,
    data: WorkflowCaseReplyCreate,
    request_id: str,
) -> tuple[WorkflowCase, WorkflowCaseReply]:
    async with session.begin():
        case = await session.scalar(
            select(WorkflowCase).where(WorkflowCase.id == case_id).with_for_update()
        )
        if case is None:
            raise AppError(ErrorCode.NOT_FOUND, "Workflow case not found.", 404)
        existing = await session.scalar(
            select(WorkflowCaseReply).where(
                WorkflowCaseReply.case_id == case_id,
                WorkflowCaseReply.client_message_id == data.client_message_id,
            )
        )
        if existing:
            if existing.message != data.message:
                raise AppError(
                    ErrorCode.RESOURCE_CONFLICT,
                    "The client message ID was already used for a different reply.",
                    409,
                )
            return case, existing
        if case.status != "waiting_patient":
            raise AppError(
                ErrorCode.RESOURCE_CONFLICT,
                "This case is not waiting for a patient reply.",
                409,
            )
        reply = WorkflowCaseReply(
            case_id=case_id,
            client_message_id=data.client_message_id,
            message=data.message,
        )
        session.add(reply)
        await session.flush()
        case.status = "reply_received"
        case.version += 1
        case.updated_at = datetime.now(UTC)
        _enqueue_job(
            session,
            "case.resume",
            {"case_id": str(case_id), "reply_id": str(reply.id)},
            f"case.resume:{reply.id}",
        )
        _enqueue_graph_event(session, case.episode_id, "workflow_case.reply_received", reply.id)
        _audit(session, "workflow_case.reply_received", "workflow_case", case_id, request_id)
        await session.flush()
    return case, reply


async def decide_case(
    session: AsyncSession,
    case_id: UUID,
    data: WorkflowCaseDecisionCreate,
    request_id: str,
) -> tuple[WorkflowCase, WorkflowCaseDecision]:
    status_by_decision = {
        "review_complete": "resolved",
        "continue_monitoring": "monitoring",
        "request_follow_up": "follow_up_requested",
    }
    async with session.begin():
        case = await session.scalar(
            select(WorkflowCase).where(WorkflowCase.id == case_id).with_for_update()
        )
        if case is None:
            raise AppError(ErrorCode.NOT_FOUND, "Workflow case not found.", 404)
        if case.status != "waiting_clinician":
            raise AppError(
                ErrorCode.RESOURCE_CONFLICT,
                "A clinician decision can only be recorded after patient follow-up is complete.",
                409,
            )
        decision = WorkflowCaseDecision(
            case_id=case_id,
            decision=data.decision,
            notes=data.notes,
            recorded_by=data.recorded_by,
        )
        session.add(decision)
        case.status = status_by_decision[data.decision]
        case.version += 1
        case.updated_at = datetime.now(UTC)
        _enqueue_graph_event(
            session, case.episode_id, "workflow_case.decision_recorded", decision.id
        )
        _audit(
            session,
            "workflow_case.decision_recorded",
            "workflow_case",
            case_id,
            request_id,
            {"decision": data.decision},
        )
        await session.flush()
    return case, decision


def _quiet_adjusted_due(data: ReminderScheduleCreate) -> datetime:
    zone = ZoneInfo(data.timezone)
    due_local = data.due_at.astimezone(zone)
    if data.quiet_hours_start is None:
        return data.due_at.astimezone(UTC)
    start = time.fromisoformat(data.quiet_hours_start)
    end = time.fromisoformat(data.quiet_hours_end)
    local_time = due_local.timetz().replace(tzinfo=None)
    if start < end:
        in_quiet = start <= local_time < end
        target_date = due_local.date()
    else:
        in_quiet = local_time >= start or local_time < end
        target_date = due_local.date() + (timedelta(days=1) if local_time >= start else timedelta())
    if not in_quiet:
        return data.due_at.astimezone(UTC)
    naive_target = datetime.combine(target_date, end)
    # A quiet-hour boundary can fall in a daylight-saving gap. Advance to the
    # first valid local minute; an ambiguous boundary uses the earlier offset.
    for minute in range(181):
        candidate = naive_target + timedelta(minutes=minute)
        aware = candidate.replace(tzinfo=zone, fold=0)
        if aware.astimezone(UTC).astimezone(zone).replace(tzinfo=None) == candidate:
            return aware.astimezone(UTC)
    raise ValueError("Could not resolve quiet-hour boundary in timezone")


async def create_reminder(
    session: AsyncSession,
    episode_id: UUID,
    data: ReminderScheduleCreate,
    request_id: str,
) -> Reminder:
    scheduled_at = _quiet_adjusted_due(data)
    async with session.begin():
        duplicate = await session.scalar(
            select(Reminder).where(Reminder.idempotency_key == data.idempotency_key)
        )
        if duplicate:
            if (
                duplicate.episode_id == episode_id
                and duplicate.plan_version_id == data.plan_version_id
                and duplicate.instruction_index == data.instruction_index
                and duplicate.requested_due_at == data.due_at.astimezone(UTC)
                and duplicate.timezone == data.timezone
                and duplicate.quiet_hours_start == data.quiet_hours_start
                and duplicate.quiet_hours_end == data.quiet_hours_end
            ):
                return duplicate
            raise AppError(
                ErrorCode.RESOURCE_CONFLICT,
                "The reminder idempotency key was already used for a different request.",
                409,
            )
        plan_version = await session.scalar(
            select(CarePlanVersion).where(CarePlanVersion.id == data.plan_version_id)
        )
        if plan_version is None:
            raise AppError(ErrorCode.NOT_FOUND, "Care-plan version not found.", 404)
        plan = plan_version.content or {}
        reminders = plan.get("reminders") or []
        if plan_version.status not in {"approved", "superseded"}:
            raise AppError(
                ErrorCode.RESOURCE_CONFLICT,
                "Reminders can only use an approved care-plan version.",
                409,
            )
        if plan_version.effective_at is None or data.due_at < plan_version.effective_at:
            raise AppError(
                ErrorCode.RESOURCE_CONFLICT,
                "The reminder time is outside the approved plan's effective period.",
                409,
            )
        if plan_version.effective_until and data.due_at >= plan_version.effective_until:
            raise AppError(
                ErrorCode.RESOURCE_CONFLICT,
                "The reminder time is outside the approved plan's effective period.",
                409,
            )
        if data.instruction_index >= len(reminders):
            raise AppError(ErrorCode.VALIDATION_ERROR, "Reminder instruction not found.", 422)
        instruction = reminders[data.instruction_index]
        if not instruction.get("schedule") or instruction.get("unresolved_fields"):
            raise AppError(
                ErrorCode.RESOURCE_CONFLICT,
                "This reminder instruction has no complete approved schedule.",
                409,
            )
        plan = await session.scalar(
            select(Episode.id)
            .join(CarePlan, CarePlan.episode_id == Episode.id)
            .join(CarePlanVersion, CarePlanVersion.care_plan_id == CarePlan.id)
            .where(CarePlanVersion.id == data.plan_version_id, Episode.id == episode_id)
        )
        if plan is None:
            raise AppError(ErrorCode.NOT_FOUND, "Care plan does not belong to this episode.", 404)
        reminder_id = uuid4()
        reminder = Reminder(
            id=reminder_id,
            episode_id=episode_id,
            plan_version_id=data.plan_version_id,
            instruction_index=data.instruction_index,
            instruction=instruction["instruction"],
            source_schedule=instruction["schedule"],
            requested_due_at=data.due_at.astimezone(UTC),
            scheduled_at=scheduled_at,
            timezone=data.timezone,
            quiet_hours_start=data.quiet_hours_start,
            quiet_hours_end=data.quiet_hours_end,
            idempotency_key=data.idempotency_key,
        )
        session.add(reminder)
        _enqueue_job(
            session,
            "reminder.deliver",
            {"reminder_id": str(reminder_id)},
            f"reminder.deliver:{reminder_id}",
            scheduled_at,
        )
        _enqueue_graph_event(session, episode_id, "reminder.scheduled", reminder_id)
        _audit(session, "reminder.scheduled", "reminder", reminder_id, request_id)
        await session.flush()
    return reminder


async def list_episode_reminders(session: AsyncSession, episode_id: UUID) -> list[Reminder]:
    if await session.scalar(select(Episode.id).where(Episode.id == episode_id)) is None:
        raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
    return list(
        await session.scalars(
            select(Reminder)
            .where(Reminder.episode_id == episode_id)
            .order_by(Reminder.scheduled_at)
        )
    )


async def acknowledge_reminder(
    session: AsyncSession,
    reminder_id: UUID,
    data: ReminderAcknowledgeCreate,
    request_id: str,
) -> tuple[Reminder, ReminderAcknowledgment]:
    async with session.begin():
        reminder = await session.scalar(
            select(Reminder).where(Reminder.id == reminder_id).with_for_update()
        )
        if reminder is None:
            raise AppError(ErrorCode.NOT_FOUND, "Reminder not found.", 404)
        prior = await session.scalar(
            select(ReminderAcknowledgment).where(ReminderAcknowledgment.reminder_id == reminder_id)
        )
        if prior:
            prior_report = await session.get(PatientReport, prior.report_id)
            original_text = data.original_text or f"Reminder acknowledgment: {data.acknowledgment}."
            if (
                prior.acknowledgment == data.acknowledgment
                and prior_report is not None
                and prior_report.original_text == original_text
            ):
                return reminder, prior
            raise AppError(
                ErrorCode.RESOURCE_CONFLICT,
                "This reminder already has a different acknowledgment.",
                409,
            )
        if reminder.status != "sent":
            raise AppError(
                ErrorCode.RESOURCE_CONFLICT,
                "Only a delivered reminder can be acknowledged.",
                409,
            )
        episode_patient = await session.scalar(
            select(Episode.patient_id).where(Episode.id == reminder.episode_id)
        )
        report = PatientReport(
            patient_id=episode_patient,
            episode_id=reminder.episode_id,
            report_type="dose_acknowledgement",
            original_text=data.original_text or f"Reminder acknowledgment: {data.acknowledgment}.",
            details={
                "source": "reminder_acknowledgment",
                "reminder_id": str(reminder_id),
                "reported_status": data.acknowledgment,
            },
            time_precision="unknown",
        )
        session.add(report)
        await session.flush()
        acknowledgment = ReminderAcknowledgment(
            reminder_id=reminder_id,
            report_id=report.id,
            acknowledgment=data.acknowledgment,
        )
        session.add(acknowledgment)
        reminder.status = "acknowledged"
        session.add(
            GraphOutboxEvent(
                aggregate_type="episode",
                aggregate_id=reminder.episode_id,
                event_type="patient_report.created",
                payload={"episode_id": str(reminder.episode_id), "report_id": str(report.id)},
            )
        )
        _audit(
            session,
            "reminder.acknowledged",
            "reminder",
            reminder_id,
            request_id,
            {"acknowledgment": data.acknowledgment, "report_id": str(report.id)},
        )
        await session.flush()
    return reminder, acknowledgment


async def claim_workflow_job(
    sessions: async_sessionmaker[AsyncSession], worker_id: str
) -> dict | None:
    now = datetime.now(UTC)
    async with sessions() as session, session.begin():
        expired_final_attempts = list(
            await session.scalars(
                select(WorkflowJob)
                .where(
                    WorkflowJob.status == "processing",
                    WorkflowJob.attempts >= WorkflowJob.max_attempts,
                    WorkflowJob.claimed_at < now - JOB_LEASE,
                )
                .with_for_update(skip_locked=True)
            )
        )
        for expired in expired_final_attempts:
            expired.status = "dead_letter"
            expired.claimed_at = None
            expired.claimed_by = None
            expired.last_error = "LeaseExpired"
            if expired.job_type.startswith("case."):
                case = await session.get(
                    WorkflowCase, UUID(expired.payload["case_id"]), with_for_update=True
                )
                if case and case.status not in {
                    "resolved",
                    "monitoring",
                    "follow_up_requested",
                }:
                    case.status = "failed"
                    case.version += 1
            elif expired.job_type == "reminder.deliver":
                reminder = await session.get(
                    Reminder,
                    UUID(expired.payload["reminder_id"]),
                    with_for_update=True,
                )
                if reminder and reminder.status not in {"sent", "acknowledged", "cancelled"}:
                    reminder.status = "failed"
        job = await session.scalar(
            select(WorkflowJob)
            .where(
                WorkflowJob.attempts < WorkflowJob.max_attempts,
                WorkflowJob.available_at <= now,
                (WorkflowJob.status == "pending")
                | (
                    (WorkflowJob.status == "processing")
                    & (WorkflowJob.claimed_at < now - JOB_LEASE)
                ),
            )
            .order_by(WorkflowJob.available_at, WorkflowJob.created_at, WorkflowJob.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is None:
            return None
        job.status = "processing"
        job.claimed_at = now
        job.claimed_by = worker_id
        job.attempts += 1
        return {
            "id": job.id,
            "job_type": job.job_type,
            "payload": job.payload,
            "attempts": job.attempts,
            "max_attempts": job.max_attempts,
        }


async def _run_case_start(
    sessions: async_sessionmaker[AsyncSession], checkpointer: AsyncPostgresSaver, case_id: UUID
) -> None:
    async with sessions() as session:
        case = await session.get(WorkflowCase, case_id)
        if case is None or case.status != "queued":
            return
        case_data = {
            "id": str(case.id),
            "episode_id": str(case.episode_id),
            "thread_id": case.thread_id,
            "question": case.question,
        }
    graph = compile_case_workflow(checkpointer)
    config = {"configurable": {"thread_id": case_data["thread_id"]}}
    snapshot = await graph.aget_state(config)
    if not snapshot.values:
        await graph.ainvoke(
            {
                "case_id": case_data["id"],
                "episode_id": case_data["episode_id"],
                "question": case_data["question"],
            },
            config,
        )
    async with sessions() as session, session.begin():
        case = await session.get(WorkflowCase, case_id, with_for_update=True)
        if case and case.status == "queued":
            case.status = "waiting_patient"
            case.version += 1
            case.updated_at = datetime.now(UTC)


async def _run_case_resume(
    sessions: async_sessionmaker[AsyncSession], checkpointer: AsyncPostgresSaver, payload: dict
) -> None:
    case_id = UUID(payload["case_id"])
    reply_id = UUID(payload["reply_id"])
    async with sessions() as session:
        case = await session.get(WorkflowCase, case_id)
        reply = await session.get(WorkflowCaseReply, reply_id)
        if case is None or reply is None:
            return
        if case.status == "waiting_clinician":
            return
        case_thread = case.thread_id
        reply_state = {"reply_id": str(reply.id), "message": reply.message}
    graph = compile_case_workflow(checkpointer)
    config = {"configurable": {"thread_id": case_thread}}
    snapshot = await graph.aget_state(config)
    if snapshot.next:
        await graph.ainvoke(Command(resume=reply_state), config)
    elif snapshot.values.get("patient_reply") is None:
        raise RuntimeError("Case workflow has no pending patient reply interrupt")
    async with sessions() as session, session.begin():
        case = await session.get(WorkflowCase, case_id, with_for_update=True)
        if case and case.status == "reply_received":
            case.status = "waiting_clinician"
            case.version += 1
            case.updated_at = datetime.now(UTC)


async def _run_reminder_delivery(
    sessions: async_sessionmaker[AsyncSession], reminder_id: UUID
) -> None:
    now = datetime.now(UTC)
    async with sessions() as session, session.begin():
        reminder = await session.get(Reminder, reminder_id, with_for_update=True)
        if reminder is None or reminder.status in {"sent", "acknowledged", "cancelled"}:
            return
        plan = await session.get(CarePlanVersion, reminder.plan_version_id)
        if (
            plan is None
            or plan.status not in {"approved", "superseded"}
            or plan.effective_at is None
            or plan.effective_at > now
            or (plan.effective_until is not None and plan.effective_until <= now)
        ):
            reminder.status = "cancelled"
            return
        stmt = (
            insert(NotificationDelivery)
            .values(reminder_id=reminder.id, channel="simulator")
            .on_conflict_do_nothing(index_elements=[NotificationDelivery.reminder_id])
        )
        await session.execute(stmt)
        reminder.status = "sent"
        reminder.sent_at = now


async def _complete_job(sessions: async_sessionmaker[AsyncSession], job_id: UUID) -> None:
    async with sessions() as session, session.begin():
        job = await session.get(WorkflowJob, job_id, with_for_update=True)
        if job:
            job.status = "succeeded"
            job.claimed_at = None
            job.claimed_by = None
            job.last_error = None
            job.completed_at = datetime.now(UTC)


async def _heartbeat_job(
    sessions: async_sessionmaker[AsyncSession], job_id: UUID, worker_id: str
) -> None:
    async with sessions() as session, session.begin():
        job = await session.get(WorkflowJob, job_id, with_for_update=True)
        if job and job.status == "processing" and job.claimed_by == worker_id:
            job.claimed_at = datetime.now(UTC)


async def _fail_job(sessions: async_sessionmaker[AsyncSession], job: dict, exc: Exception) -> None:
    now = datetime.now(UTC)
    terminal = job["attempts"] >= job["max_attempts"]
    async with sessions() as session, session.begin():
        record = await session.get(WorkflowJob, job["id"], with_for_update=True)
        if record is None:
            return
        record.status = "dead_letter" if terminal else "pending"
        record.available_at = now + timedelta(seconds=min(300, 2 ** job["attempts"]))
        record.claimed_at = None
        record.claimed_by = None
        record.last_error = type(exc).__name__[:100]
        if terminal and record.job_type.startswith("case."):
            case_id = UUID(record.payload["case_id"])
            case = await session.get(WorkflowCase, case_id, with_for_update=True)
            if case and case.status not in {"resolved", "monitoring", "follow_up_requested"}:
                case.status = "failed"
                case.version += 1
        elif terminal and record.job_type == "reminder.deliver":
            reminder = await session.get(
                Reminder, UUID(record.payload["reminder_id"]), with_for_update=True
            )
            if reminder and reminder.status not in {"sent", "acknowledged", "cancelled"}:
                reminder.status = "failed"


async def process_one_workflow_job(
    sessions: async_sessionmaker[AsyncSession],
    checkpointer: AsyncPostgresSaver,
    worker_id: str | None = None,
) -> bool:
    worker_id = worker_id or str(uuid4())
    job = await claim_workflow_job(sessions, worker_id)
    if job is None:
        return False
    logger.info(
        "Workflow job claimed",
        extra={"job_id": str(job["id"]), "job_type": job["job_type"], "attempt": job["attempts"]},
    )
    heartbeat_stop = asyncio.Event()

    async def heartbeat_loop() -> None:
        while not heartbeat_stop.is_set():
            try:
                await asyncio.wait_for(heartbeat_stop.wait(), timeout=JOB_LEASE.total_seconds() / 3)
            except TimeoutError:
                await _heartbeat_job(sessions, job["id"], worker_id)

    heartbeat_task = asyncio.create_task(heartbeat_loop())
    try:
        if job["job_type"] == "case.start":
            await _run_case_start(sessions, checkpointer, UUID(job["payload"]["case_id"]))
        elif job["job_type"] == "case.resume":
            await _run_case_resume(sessions, checkpointer, job["payload"])
        elif job["job_type"] == "reminder.deliver":
            await _run_reminder_delivery(sessions, UUID(job["payload"]["reminder_id"]))
        else:
            raise ValueError("Unsupported workflow job type")
        await _complete_job(sessions, job["id"])
        logger.info(
            "Workflow job completed",
            extra={"job_id": str(job["id"]), "job_type": job["job_type"]},
        )
    except Exception as exc:
        await _fail_job(sessions, job, exc)
        logger.warning(
            "Workflow job failed",
            extra={
                "job_id": str(job["id"]),
                "job_type": job["job_type"],
                "error_code": type(exc).__name__,
            },
        )
    finally:
        heartbeat_stop.set()
        await heartbeat_task
    return True


async def run_worker(
    sessions: async_sessionmaker[AsyncSession],
    checkpointer: AsyncPostgresSaver,
    driver=None,
    neo4j_database: str = "neo4j",
    graph_batch_size: int = 100,
    poll_seconds: float = 1.0,
    once: bool = False,
) -> None:
    worker_id = str(uuid4())
    while True:
        processed = await process_one_workflow_job(sessions, checkpointer, worker_id)
        if driver is not None:
            try:
                graph_result = await process_graph_outbox(
                    sessions, driver, neo4j_database, graph_batch_size
                )
                processed = processed or bool(graph_result["processed"] or graph_result["failed"])
            except Exception as exc:
                logger.warning(
                    "Workflow worker graph projection failed",
                    extra={"error_code": type(exc).__name__},
                )
        if once:
            return
        if not processed:
            await asyncio.sleep(poll_seconds)
