from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_postgres_session
from app.models.twin import EpisodeTwinResponse
from app.services.graph_projection import get_twin

router = APIRouter(prefix="/episodes", tags=["Digital twin"])


@router.get("/{episode_id}/twin", response_model=EpisodeTwinResponse)
async def read_episode_twin(
    episode_id: UUID,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> EpisodeTwinResponse:
    clients = request.app.state.clients
    return await get_twin(
        session,
        clients.neo4j,
        request.app.state.settings.neo4j_database,
        episode_id,
    )
