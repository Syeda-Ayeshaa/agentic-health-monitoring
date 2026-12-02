from collections.abc import AsyncIterator

from fastapi import Depends, Request
from langchain_google_genai import ChatGoogleGenerativeAI
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.container import Clients
from app.core.errors import AppError, ErrorCode


def get_clients(request: Request) -> Clients:
    return request.app.state.clients


async def get_postgres_session(
    clients: Clients = Depends(get_clients),
) -> AsyncIterator[AsyncSession]:
    if clients.sessions is None:
        raise AppError(ErrorCode.DEPENDENCY_UNAVAILABLE, "PostgreSQL is disabled.", 503)
    async with clients.sessions() as session:
        # Services own transactions, using `async with session.begin():`.
        yield session


def get_llm(clients: Clients = Depends(get_clients)) -> ChatGoogleGenerativeAI:
    if clients.llm is None:
        raise AppError(ErrorCode.CONFIGURATION_ERROR, "LLM provider is not configured.", 503)
    return clients.llm
