from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ErrorCode
from app.models.entities import AuditEvent, Episode, Observation
from app.models.observations import ObservationBatch


def _same_payload(existing: Observation, item) -> bool:
    return (
        existing.observation_type == item.observation_type
        and existing.observed_at == item.observed_at
        and existing.value == item.value
        and existing.unit == item.unit
    )


async def ingest_observation_batch(
    session: AsyncSession, episode_id: UUID, batch: ObservationBatch, request_id: str
) -> dict:
    created: list[Observation] = []
    created_count = 0
    duplicate_count = 0
    seen: dict[str, object] = {}
    async with session.begin():
        episode = await session.scalar(select(Episode).where(Episode.id == episode_id))
        if episode is None:
            raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
        if episode.status != "open":
            raise AppError(
                ErrorCode.RESOURCE_CONFLICT, "Cannot add observations to a closed episode.", 409
            )

        for item in batch.observations:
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
            existing = await session.scalar(
                select(Observation).where(
                    Observation.patient_id == episode.patient_id,
                    Observation.source == batch.source,
                    Observation.source_event_id == item.source_event_id,
                )
            )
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
                value=item.value,
                unit=item.unit,
            )
            session.add(observation)
            created.append(observation)
            created_count += 1
        await session.flush()
        if created:
            session.add(
                AuditEvent(
                    event_type="observations.ingested",
                    resource_type="episode",
                    resource_id=episode_id,
                    request_id=request_id,
                    details={"created_count": created_count, "duplicate_count": duplicate_count},
                )
            )
    return {
        "created_count": created_count,
        "duplicate_count": duplicate_count,
        "observations": created,
    }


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
