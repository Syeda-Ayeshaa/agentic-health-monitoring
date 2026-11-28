from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_postgres_session
from app.core.errors import AppError, ErrorCode
from app.models.errors import ErrorResponse
from app.models.observations import (
    ObservationBatch,
    ObservationBatchResponse,
    ObservationResponse,
)
from app.services.observations import ingest_observation_batch, list_episode_observations

router = APIRouter(prefix="/episodes", tags=["Observations"])


@router.post(
    "/{episode_id}/observations/batches",
    response_model=ObservationBatchResponse,
    status_code=status.HTTP_201_CREATED,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
async def ingest_observations(
    episode_id: UUID,
    payload: ObservationBatch,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> ObservationBatchResponse:
    try:
        return await ingest_observation_batch(
            session, episode_id, payload, request.state.request_id
        )
    except IntegrityError as exc:
        raise AppError(
            ErrorCode.RESOURCE_CONFLICT,
            "An observation with this patient, source, and event ID already exists.",
            409,
        ) from exc


@router.get(
    "/{episode_id}/observations",
    response_model=list[ObservationResponse],
    responses={404: {"model": ErrorResponse}},
)
async def read_observations(
    episode_id: UUID,
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_postgres_session),
) -> list[ObservationResponse]:
    return await list_episode_observations(session, episode_id, limit, offset)
