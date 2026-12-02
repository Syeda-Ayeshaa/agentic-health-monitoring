from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from neo4j.exceptions import Neo4jError, ServiceUnavailable, SessionExpired
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_postgres_session
from app.core.errors import AppError, ErrorCode
from app.models.errors import ErrorResponse
from app.models.rag import (
    ClinicianSearchRequest,
    ClinicianSearchResponse,
    EpisodeEvidencePack,
    EpisodePreVisitBrief,
    EpisodeQuestionRequest,
    EpisodeQuestionResponse,
)
from app.services.rag import (
    answer_episode_question,
    get_episode_evidence_pack,
    get_episode_pre_visit_brief,
    refresh_patient_episode_summaries,
    search_patients_episodes,
)

clinician_router = APIRouter(prefix="/clinician", tags=["Semantic search"])
episode_router = APIRouter(prefix="/episodes", tags=["Semantic search"])


@clinician_router.post(
    "/search",
    response_model=ClinicianSearchResponse,
    responses={503: {"model": ErrorResponse}},
)
async def search_clinician_patients(
    payload: ClinicianSearchRequest,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> ClinicianSearchResponse:
    clients = request.app.state.clients
    if clients.neo4j is None or clients.embeddings is None:
        raise AppError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Semantic search is unavailable.", 503)
    try:
        return await search_patients_episodes(
            session,
            clients.neo4j,
            request.app.state.settings.neo4j_database,
            clients.embeddings,
            payload.query,
            payload.limit,
            payload.observation_filter,
            payload.occurred_from,
            payload.as_of,
            payload.known_by,
        )
    except (
        Neo4jError,
        ServiceUnavailable,
        SessionExpired,
        OSError,
        RuntimeError,
        ValueError,
    ) as exc:
        raise AppError(
            ErrorCode.DEPENDENCY_UNAVAILABLE, "Search dependency is unavailable.", 503
        ) from exc


@episode_router.post(
    "/{episode_id}/search-summary/refresh",
    responses={404: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
async def refresh_episode_search_summary(
    episode_id: UUID,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
):
    clients = request.app.state.clients
    if clients.neo4j is None or clients.embeddings is None:
        raise AppError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Semantic search is unavailable.", 503)
    return await refresh_patient_episode_summaries(
        session,
        clients.neo4j,
        request.app.state.settings.neo4j_database,
        clients.embeddings,
        episode_id,
    )


@episode_router.get(
    "/{episode_id}/evidence-pack",
    response_model=EpisodeEvidencePack,
    responses={404: {"model": ErrorResponse}},
)
async def read_episode_evidence_pack(
    episode_id: UUID,
    request: Request,
    as_of: datetime | None = None,
    known_by: datetime | None = None,
    session: AsyncSession = Depends(get_postgres_session),
) -> EpisodeEvidencePack:
    clients = request.app.state.clients
    return await get_episode_evidence_pack(
        session,
        clients.neo4j,
        request.app.state.settings.neo4j_database,
        episode_id,
        as_of,
        known_by,
    )


@episode_router.post(
    "/{episode_id}/questions",
    response_model=EpisodeQuestionResponse,
    responses={404: {"model": ErrorResponse}},
)
async def ask_episode_question(
    episode_id: UUID,
    payload: EpisodeQuestionRequest,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> EpisodeQuestionResponse:
    clients = request.app.state.clients
    return await answer_episode_question(
        session,
        clients.neo4j,
        request.app.state.settings.neo4j_database,
        episode_id,
        payload.question,
        payload.as_of,
        payload.known_by,
    )


@episode_router.get(
    "/{episode_id}/pre-visit-brief",
    response_model=EpisodePreVisitBrief,
    responses={404: {"model": ErrorResponse}},
)
async def read_episode_pre_visit_brief(
    episode_id: UUID,
    request: Request,
    as_of: datetime | None = None,
    known_by: datetime | None = None,
    session: AsyncSession = Depends(get_postgres_session),
) -> EpisodePreVisitBrief:
    clients = request.app.state.clients
    return await get_episode_pre_visit_brief(
        session,
        clients.neo4j,
        request.app.state.settings.neo4j_database,
        episode_id,
        as_of,
        known_by,
    )
