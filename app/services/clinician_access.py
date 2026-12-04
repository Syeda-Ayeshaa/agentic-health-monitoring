"""Authenticated clinician identity and access checks for chat and its tools."""

from hashlib import sha256
from uuid import UUID

from sqlalchemy import select

from app.core.errors import AppError, ErrorCode
from app.models.entities import Clinician, ClinicianPatient, Episode
from app.services.agents.record_queries import RecordScope


def token_digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


async def authenticate_clinician(sessions, authorization: str | None) -> RecordScope:
    if not sessions:
        raise AppError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Clinical data is unavailable.", 503)
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not 32 <= len(token) <= 256:
        raise AppError(ErrorCode.HTTP_ERROR, "Clinician sign-in required.", 401)
    async with sessions() as session:
        clinician = await session.scalar(
            select(Clinician).where(
                Clinician.token_hash == token_digest(token), Clinician.disabled_at.is_(None)
            )
        )
    if clinician is None:
        raise AppError(ErrorCode.HTTP_ERROR, "Clinician sign-in required.", 401)
    return RecordScope(clinician.id, clinician.timezone)


async def visible_patients(session, scope: RecordScope) -> set[str]:
    query = (
        select(ClinicianPatient.patient_id)
        .join(Clinician)
        .where(
            Clinician.id == scope.clinician_id,
            Clinician.disabled_at.is_(None),
            ClinicianPatient.revoked_at.is_(None),
        )
    )
    if scope.episode_id:
        query = query.join(Episode, Episode.patient_id == ClinicianPatient.patient_id).where(
            Episode.id == scope.episode_id
        )
    return {str(identifier) for identifier in await session.scalars(query)}


async def require_episode(session, scope: RecordScope, episode_id: UUID) -> Episode:
    episode = await session.scalar(
        select(Episode)
        .join(ClinicianPatient, ClinicianPatient.patient_id == Episode.patient_id)
        .join(Clinician)
        .where(
            Episode.id == episode_id,
            Clinician.id == scope.clinician_id,
            Clinician.disabled_at.is_(None),
            ClinicianPatient.revoked_at.is_(None),
        )
    )
    if (
        episode is None
        or scope.episode_id not in (None, episode_id)
        or (scope.patient_ids is not None and str(episode.patient_id) not in scope.patient_ids)
    ):
        raise AppError(ErrorCode.NOT_FOUND, "Episode not available.", 404)
    return episode
