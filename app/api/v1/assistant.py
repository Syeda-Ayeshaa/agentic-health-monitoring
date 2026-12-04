from fastapi import APIRouter, Depends, Request

from app.api.dependencies import get_clients
from app.clients.container import Clients
from app.models.assistant import AssistantAnswer, AssistantQuery
from app.services.agents.orchestrator import query_assistant

router = APIRouter(prefix="/assistant", tags=["Assistant"])


@router.post("/query", response_model=AssistantAnswer)
async def ask_assistant(
    data: AssistantQuery, request: Request, clients: Clients = Depends(get_clients)
) -> AssistantAnswer:
    return await query_assistant(clients, request.app.state.settings.neo4j_database, data)
