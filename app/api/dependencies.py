from collections.abc import AsyncIterator

from fastapi import Depends, Request
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from redis.asyncio import Redis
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


def get_neo4j_driver(clients: Clients = Depends(get_clients)):
    if clients.neo4j is None:
        raise AppError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Neo4j is disabled.", 503)
    return clients.neo4j


def get_redis_client(clients: Clients = Depends(get_clients)) -> Redis:
    if clients.redis is None:
        raise AppError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Redis is disabled.", 503)
    return clients.redis


def get_llm(clients: Clients = Depends(get_clients)) -> ChatGoogleGenerativeAI:
    if clients.llm is None:
        raise AppError(ErrorCode.CONFIGURATION_ERROR, "LLM provider is not configured.", 503)
    return clients.llm


def get_checkpointer(clients: Clients = Depends(get_clients)) -> AsyncPostgresSaver:
    if clients.checkpointer is None:
        raise AppError(ErrorCode.DEPENDENCY_UNAVAILABLE, "PostgreSQL is disabled.", 503)
    return clients.checkpointer
