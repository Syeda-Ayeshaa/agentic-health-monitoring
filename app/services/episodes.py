from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ErrorCode
from app.models.entities import AuditEvent, Episode, GraphOutboxEvent, Patient
from app.models.episodes import EpisodeCreate
from app.services.patients import get_patient


async def create_episode(session: AsyncSession, data: EpisodeCreate, request_id: str) -> Episode:
    async with session.begin():
        patient_exists = await session.scalar(
            select(Patient.id).where(Patient.id == data.patient_id)
        )
        if patient_exists is None:
            raise AppError(ErrorCode.NOT_FOUND, "Patient not found.", 404)
        episode = Episode(
            patient_id=data.patient_id,
            opened_at=data.opened_at or datetime.now(UTC),
        )
        session.add(episode)
        await session.flush()
        session.add(
            AuditEvent(
                event_type="episode.created",
                resource_type="episode",
                resource_id=episode.id,
                request_id=request_id,
                details={},
            )
        )
        session.add(
            GraphOutboxEvent(
                aggregate_type="episode",
                aggregate_id=episode.id,
                event_type="episode.upsert",
                payload={"episode_id": str(episode.id)},
            )
        )
    return episode


async def get_episode(session: AsyncSession, episode_id: UUID) -> Episode:
    episode = await session.scalar(select(Episode).where(Episode.id == episode_id))
    if episode is None:
        raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
    return episode


async def list_patient_episodes(
    session: AsyncSession, patient_id: UUID, limit: int = 50, offset: int = 0
) -> list[Episode]:
    await get_patient(session, patient_id)
    result = await session.scalars(
        select(Episode)
        .where(Episode.patient_id == patient_id)
        .order_by(Episode.opened_at.desc(), Episode.id)
        .limit(limit)
        .offset(offset)
    )
    return list(result)
