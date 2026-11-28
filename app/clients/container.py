import asyncio
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass

from httpx import AsyncClient
from langchain_openai import ChatOpenAI
from neo4j import AsyncDriver
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.clients.llm import create_llm
from app.clients.neo4j import create_neo4j_driver
from app.clients.postgres import create_postgres_engine, create_session_factory
from app.settings import Settings


@dataclass
class Clients:
    http: AsyncClient
    postgres: AsyncEngine | None = None
    sessions: async_sessionmaker | None = None
    neo4j: AsyncDriver | None = None
    llm: ChatOpenAI | None = None


@asynccontextmanager
async def managed_clients(settings: Settings) -> AsyncIterator[Clients]:
    async with AsyncExitStack() as stack:
        http = await stack.enter_async_context(AsyncClient(timeout=30))
        clients = Clients(http=http)
        if settings.postgres_enabled:
            clients.postgres = create_postgres_engine(settings)
            stack.push_async_callback(clients.postgres.dispose)
            clients.sessions = create_session_factory(clients.postgres)
            async with asyncio.timeout(settings.dependency_timeout_seconds):
                async with clients.postgres.connect() as connection:
                    await connection.exec_driver_sql("SELECT 1")
        if settings.neo4j_enabled:
            clients.neo4j = create_neo4j_driver(settings)
            stack.push_async_callback(clients.neo4j.close)
            async with asyncio.timeout(settings.dependency_timeout_seconds):
                await clients.neo4j.verify_connectivity()
        if settings.openai_api_key.get_secret_value():
            # Reuse the managed HTTP transport; constructing the model makes no API calls.
            clients.llm = create_llm(settings, http)
        yield clients
