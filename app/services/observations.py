from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ErrorCode
from app.models.entities import (
    AuditEvent,
    Episode,
    GraphOutboxEvent,
    IngestionJob,
    Observation,
    ObservationCorrection,
    PatientReport,
)
from app.models.observations import ObservationBatch, PatientReportCreate
from app.models.observations import ObservationCorrection as CorrectionInput
from app.services.episodes import require_open_episode
from app.services.forecast import queue_forecasts


def _same_payload(existing: Observation, item) -> bool:
    return (
        existing.observation_type == item.observation_type
        and existing.observed_at == item.observed_at
        and existing.value == item.value
        and existing.unit == item.unit
        and existing.source_device == item.source_device
        and existing.quality_flags == item.quality_flags
        and existing.metadata_json == item.metadata
        and existing.time_precision == item.time_precision
    )


def _reject_future(value: datetime, *, label: str = "observed_at") -> None:
    if value.astimezone(UTC) > datetime.now(UTC) + timedelta(minutes=5):
        raise AppError(
            ErrorCode.VALIDATION_ERROR, f"{label} cannot be more than 5 minutes ahead.", 422
        )


async def ingest_observation_batch(
    session: AsyncSession, episode_id: UUID, batch: ObservationBatch, request_id: str
) -> dict:
    created: list[Observation] = []
    created_count = 0
    duplicate_count = 0
    seen: dict[str, object] = {}
    signals = set()
    async with session.begin():
        episode = await session.scalar(
            select(Episode).where(Episode.id == episode_id).with_for_update()
        )
        if episode is None:
            raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
        if episode.status != "open":
            raise AppError(
                ErrorCode.RESOURCE_CONFLICT, "Cannot add observations to a closed episode.", 409
            )

        existing_by_id = {
            row.source_event_id: row
            for row in await session.scalars(
                select(Observation).where(
                    Observation.patient_id == episode.patient_id,
                    Observation.source == batch.source,
                    Observation.source_event_id.in_(
                        [item.source_event_id for item in batch.observations]
                    ),
                )
            )
        }
        for item in batch.observations:
            _reject_future(item.observed_at)
            previous = seen.get(item.source_event_id)
            if previous is not None:
                if previous != item:
                    raise AppError(
                        ErrorCode.RESOURCE_CONFLICT,
                        "A source event ID occurs more than once with different observation data.",
                        409,
                    )
                duplicate_count += 1
                continue
            seen[item.source_event_id] = item
            existing = existing_by_id.get(item.source_event_id)
            if existing is not None:
                if not _same_payload(existing, item):
                    raise AppError(
                        ErrorCode.RESOURCE_CONFLICT,
                        "This source event ID was already used for different observation data.",
                        409,
                    )
                duplicate_count += 1
                created.append(existing)
                continue
            observation = Observation(
                episode_id=episode_id,
                patient_id=episode.patient_id,
                source=batch.source,
                source_event_id=item.source_event_id,
                observation_type=item.observation_type,
                observed_at=item.observed_at,
                observed_offset_minutes=int(item.observed_at.utcoffset().total_seconds() / 60),
                time_precision=item.time_precision,
                value=item.value,
                unit=item.unit,
                source_device=item.source_device,
                quality_flags=item.quality_flags,
                metadata_json=item.metadata,
            )
            session.add(observation)
            created.append(observation)
            created_count += 1
            signals.add(observation.observation_type)
        job_id = uuid4()
        session.add(
            IngestionJob(
                id=job_id,
                episode_id=episode_id,
                source=batch.source,
                received_count=len(batch.observations),
                created_count=created_count,
                duplicate_count=duplicate_count,
                request_id=request_id,
            )
        )
        await session.flush()
        session.add(
            AuditEvent(
                event_type="observations.ingested",
                resource_type="episode",
                resource_id=episode_id,
                request_id=request_id,
                details={"created_count": created_count, "duplicate_count": duplicate_count},
            )
        )
        if created_count:
            queue_forecasts(session, episode_id, signals, request_id)
            session.add(
                GraphOutboxEvent(
                    aggregate_type="episode",
                    aggregate_id=episode_id,
                    event_type="episode.evidence_changed",
                    payload={"episode_id": str(episode_id)},
                )
            )
    return {
        "ingestion_job_id": job_id,
        "received_count": len(batch.observations),
        "created_count": created_count,
        "duplicate_count": duplicate_count,
        "observations": created,
    }


async def get_ingestion_job(session: AsyncSession, job_id: UUID) -> IngestionJob:
    job = await session.get(IngestionJob, job_id)
    if job is None:
        raise AppError(ErrorCode.NOT_FOUND, "Ingestion job not found.", 404)
    return job


async def list_episode_observations(
    session: AsyncSession, episode_id: UUID, limit: int = 100, offset: int = 0
) -> list[Observation]:
    episode_exists = await session.scalar(select(Episode.id).where(Episode.id == episode_id))
    if episode_exists is None:
        raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
    result = await session.scalars(
        select(Observation)
        .where(Observation.episode_id == episode_id)
        .order_by(Observation.observed_at, Observation.id)
        .limit(limit)
        .offset(offset)
    )
    return list(result)


async def create_patient_report(
    session: AsyncSession, episode_id: UUID, report: PatientReportCreate, request_id: str
) -> PatientReport:
    async with session.begin():
        episode = await session.scalar(
            select(Episode).where(Episode.id == episode_id).with_for_update()
        )
        if episode is None:
            raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
        if episode.status != "open":
            raise AppError(ErrorCode.RESOURCE_CONFLICT, "Episode is closed.", 409)
        details = dict(report.details)
        if prior_id := report.supersedes_report_id:
            prior = await session.get(PatientReport, prior_id)
            if (
                prior is None
                or prior.episode_id != episode_id
                or prior.report_type != "treatment_start"
            ):
                raise AppError(ErrorCode.NOT_FOUND, "Treatment start report not found.", 404)
            replaced = await session.scalar(
                select(PatientReport.id)
                .where(
                    PatientReport.episode_id == episode_id,
                    PatientReport.report_type == "treatment_start",
                    PatientReport.details["supersedes_report_id"].astext == str(prior_id),
                )
                .limit(1)
            )
            if replaced:
                raise AppError(
                    ErrorCode.RESOURCE_CONFLICT, "Treatment start already corrected.", 409
                )
            details["supersedes_report_id"] = str(prior_id)
        row = PatientReport(
            patient_id=episode.patient_id,
            episode_id=episode_id,
            report_type=report.report_type,
            original_text=report.original_text,
            details=details,
            happened_at=report.happened_at,
            happened_offset_minutes=(
                int(report.happened_at.utcoffset().total_seconds() / 60)
                if report.happened_at
                else None
            ),
            happened_on=report.happened_on,
            time_precision=report.time_precision,
        )
        session.add(row)
        await session.flush()
        session.add(
            AuditEvent(
                event_type="patient_report.created",
                resource_type="patient_report",
                resource_id=row.id,
                request_id=request_id,
                details={"report_type": report.report_type},
            )
        )
        session.add(
            GraphOutboxEvent(
                aggregate_type="episode",
                aggregate_id=episode_id,
                event_type="episode.evidence_changed",
                payload={"episode_id": str(episode_id)},
            )
        )
    return row


async def list_patient_reports(
    session: AsyncSession, episode_id: UUID, limit: int, offset: int
) -> list[PatientReport]:
    if await session.scalar(select(Episode.id).where(Episode.id == episode_id)) is None:
        raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
    rows = await session.scalars(
        select(PatientReport)
        .where(PatientReport.episode_id == episode_id)
        .order_by(PatientReport.reported_at, PatientReport.id)
        .limit(limit)
        .offset(offset)
    )
    return list(rows)


def _timeline_observation(row: Observation) -> dict:
    return {
        "id": row.id,
        "kind": "observation",
        "timeline_at": row.observed_at,
        "timeline_basis": "observed_at",
        "observed_offset_minutes": row.observed_offset_minutes,
        "time_precision": row.time_precision,
        "observation_type": row.observation_type,
        "source": row.source,
        "source_event_id": row.source_event_id,
        "source_device": row.source_device,
        "value": row.value,
        "unit": row.unit,
        "normalized_value": row.normalized_value,
        "normalized_unit": row.normalized_unit,
        "quality_flags": row.quality_flags,
        "metadata": row.metadata_json,
    }


def _timeline_report(row: PatientReport) -> dict:
    event_time = row.happened_at or (row.reported_at if row.happened_on is None else None)
    return {
        "id": row.id,
        "kind": "patient_report",
        "timeline_at": event_time,
        "timeline_basis": (
            "reported_happened_at"
            if row.happened_at
            else "reported_on"
            if row.happened_on
            else "reported_at"
        ),
        "report_type": row.report_type,
        "original_text": row.original_text,
        "details": row.details,
        "happened_on": row.happened_on,
        "report_offset_minutes": row.happened_offset_minutes,
        "report_time_precision": row.time_precision,
    }


async def get_episode_timeline(
    session: AsyncSession, episode_id: UUID, limit: int = 100, offset: int = 0
) -> list[dict]:
    if await session.scalar(select(Episode.id).where(Episode.id == episode_id)) is None:
        raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
    fetch_count = limit + offset
    observations = await session.scalars(
        select(Observation)
        .where(Observation.episode_id == episode_id)
        .order_by(Observation.observed_at.desc(), Observation.id.desc())
        .limit(fetch_count)
    )
    reports = await session.scalars(
        select(PatientReport)
        .where(PatientReport.episode_id == episode_id)
        .order_by(
            func.coalesce(PatientReport.happened_at, PatientReport.reported_at).desc(),
            PatientReport.id.desc(),
        )
        .limit(fetch_count)
    )
    events = [_timeline_observation(row) for row in observations]
    events.extend(_timeline_report(row) for row in reports)
    events.sort(
        key=lambda event: (
            event["timeline_at"] is not None,
            event["timeline_at"],
            str(event["id"]),
        ),
        reverse=True,
    )
    return events[offset : offset + limit]


async def get_episode_coverage(
    session: AsyncSession, episode_id: UUID, start: datetime, end: datetime
) -> dict:
    if await session.scalar(select(Episode.id).where(Episode.id == episode_id)) is None:
        raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
    if end <= start:
        raise AppError(ErrorCode.VALIDATION_ERROR, "window_end must be after window_start.", 422)
    start_utc = start.astimezone(UTC)
    end_utc = end.astimezone(UTC)
    grouped = await session.execute(
        select(
            Observation.observation_type,
            func.count(Observation.id),
            func.min(Observation.observed_at),
            func.max(Observation.observed_at),
        )
        .where(
            Observation.episode_id == episode_id,
            Observation.observed_at >= start_utc,
            Observation.observed_at < end_utc,
        )
        .group_by(Observation.observation_type)
    )
    by_type = {
        row[0]: {"count": row[1], "first_observed_at": row[2], "last_observed_at": row[3]}
        for row in grouped
    }
    report_count = await session.scalar(
        select(func.count(PatientReport.id)).where(
            PatientReport.episode_id == episode_id,
            func.coalesce(PatientReport.happened_at, PatientReport.reported_at) >= start_utc,
            func.coalesce(PatientReport.happened_at, PatientReport.reported_at) < end_utc,
        )
    )
    from app.models.observations import DataCoverageItem

    return {
        "episode_id": episode_id,
        "window_start": start,
        "window_end": end,
        "observations": [
            DataCoverageItem(
                observation_type=kind,
                count=by_type.get(kind, {}).get("count", 0),
                first_observed_at=by_type.get(kind, {}).get("first_observed_at"),
                last_observed_at=by_type.get(kind, {}).get("last_observed_at"),
            )
            for kind in ("glucose", "insulin_delivery", "meal")
        ],
        "patient_report_count": report_count or 0,
    }


def _observation_snapshot(row: Observation) -> dict:
    return {
        "observed_at": row.observed_at.isoformat(),
        "observed_offset_minutes": row.observed_offset_minutes,
        "time_precision": row.time_precision,
        "value": row.value,
        "unit": row.unit,
        "source_device": row.source_device,
        "quality_flags": row.quality_flags,
        "metadata": row.metadata_json,
        "normalized_value": row.normalized_value,
        "normalized_unit": row.normalized_unit,
    }


async def correct_observation(
    session: AsyncSession,
    observation_id: UUID,
    correction: CorrectionInput,
    request_id: str,
) -> ObservationCorrection:
    async with session.begin():
        row = await session.scalar(
            select(Observation).where(Observation.id == observation_id).with_for_update()
        )
        if row is None:
            raise AppError(ErrorCode.NOT_FOUND, "Observation not found.", 404)
        await require_open_episode(session, row.episode_id)
        if correction.observed_at:
            _reject_future(correction.observed_at)
        previous = _observation_snapshot(row)
        if correction.observed_at:
            row.observed_at = correction.observed_at
            row.observed_offset_minutes = int(
                correction.observed_at.utcoffset().total_seconds() / 60
            )
        if correction.time_precision is not None:
            row.time_precision = correction.time_precision
        row.value = correction.value
        row.unit = correction.unit
        if correction.source_device is not None:
            row.source_device = correction.source_device
        if correction.quality_flags is not None:
            row.quality_flags = sorted(set(correction.quality_flags))
        if correction.metadata is not None:
            row.metadata_json = correction.metadata
        row.normalized_value = None
        row.normalized_unit = None
        corrected = _observation_snapshot(row)
        history = ObservationCorrection(
            observation_id=row.id,
            previous=previous,
            corrected=corrected,
            reason=correction.reason,
            request_id=request_id,
        )
        session.add(history)
        queue_forecasts(session, row.episode_id, {row.observation_type}, request_id)
        await session.flush()
        session.add(
            AuditEvent(
                event_type="observation.corrected",
                resource_type="observation",
                resource_id=row.id,
                request_id=request_id,
                details={"correction_id": str(history.id)},
            )
        )
        session.add(
            GraphOutboxEvent(
                aggregate_type="episode",
                aggregate_id=row.episode_id,
                event_type="episode.evidence_changed",
                payload={"episode_id": str(row.episode_id)},
            )
        )
    return history


async def list_observation_corrections(
    session: AsyncSession, observation_id: UUID
) -> list[ObservationCorrection]:
    if await session.scalar(select(Observation.id).where(Observation.id == observation_id)) is None:
        raise AppError(ErrorCode.NOT_FOUND, "Observation not found.", 404)
    rows = await session.scalars(
        select(ObservationCorrection)
        .where(ObservationCorrection.observation_id == observation_id)
        .order_by(ObservationCorrection.corrected_at, ObservationCorrection.id)
    )
    return list(rows)


async def get_observation_statistics(session: AsyncSession, episode_id: UUID):
    return list(
        await session.execute(
            select(
                Observation.observation_type,
                Observation.unit,
                func.count(Observation.id),
                func.min(Observation.observed_at),
                func.max(Observation.observed_at),
                func.min(Observation.value),
                func.max(Observation.value),
                func.avg(Observation.value),
            )
            .where(Observation.episode_id == episode_id)
            .group_by(Observation.observation_type, Observation.unit)
        )
    )
