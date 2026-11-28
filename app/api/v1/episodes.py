from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_postgres_session
from app.models.episodes import EpisodeCreate, EpisodeResponse
from app.models.errors import ErrorResponse
from app.services.episodes import create_episode, get_episode

router = APIRouter(prefix="/episodes", tags=["Episodes"])


@router.post(
    "",
    response_model=EpisodeResponse,
    status_code=status.HTTP_201_CREATED,
    responses={404: {"model": ErrorResponse}},
)
async def create_episode_endpoint(
    payload: EpisodeCreate,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> EpisodeResponse:
    return await create_episode(session, payload, request.state.request_id)


@router.get(
    "/{episode_id}", response_model=EpisodeResponse, responses={404: {"model": ErrorResponse}}
)
async def read_episode(
    episode_id: UUID,
    session: AsyncSession = Depends(get_postgres_session),
) -> EpisodeResponse:
    return await get_episode(session, episode_id)
