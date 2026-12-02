import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass

from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from neo4j import AsyncDriver
from redis.asyncio import Redis
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.clients.embeddings import EmbeddingClient
from app.clients.llm import create_llm
from app.clients.neo4j import create_neo4j_driver
from app.clients.postgres import create_postgres_engine, create_session_factory
from app.clients.redis import create_redis_client
from app.services.graph_projection import initialize_graph
from app.services.rag import initialize_rag_indexes
from app.settings import Settings


@dataclass
class Clients:
    postgres: AsyncEngine | None = None
    sessions: async_sessionmaker | None = None
    redis: Redis | None = None
    neo4j: AsyncDriver | None = None
    llm: ChatGoogleGenerativeAI | None = None
    checkpointer: AsyncPostgresSaver | None = None
    embeddings: EmbeddingClient | None = None


@asynccontextmanager
async def managed_clients(settings: Settings) -> AsyncIterator[Clients]:
    async with AsyncExitStack() as stack:
        clients = Clients(
            embeddings=EmbeddingClient(
                settings.embedding_model,
                settings.embedding_dimensions,
                settings.embedding_cache_dir,
            ),
        )
        if settings.redis_enabled:
            try:
                clients.redis = create_redis_client(settings)
                stack.push_async_callback(clients.redis.aclose)
                async with asyncio.timeout(settings.dependency_timeout_seconds):
                    await clients.redis.ping()
            except Exception as exc:
                raise RuntimeError("Redis is enabled but connection failed.") from exc
        if settings.postgres_enabled:
            try:
                clients.postgres = create_postgres_engine(settings)
                stack.push_async_callback(clients.postgres.dispose)
                clients.sessions = create_session_factory(clients.postgres)
                async with asyncio.timeout(settings.dependency_timeout_seconds):
                    async with clients.postgres.connect() as connection:
                        await connection.exec_driver_sql("SELECT 1")
                os.environ.setdefault("LANGGRAPH_STRICT_MSGPACK", "true")
                checkpointer_url = make_url(settings.postgres_url.get_secret_value())
                checkpointer_url = checkpointer_url.set(drivername="postgresql")
                async with asyncio.timeout(settings.dependency_timeout_seconds):
                    clients.checkpointer = await stack.enter_async_context(
                        AsyncPostgresSaver.from_conn_string(
                            checkpointer_url.render_as_string(hide_password=False)
                        )
                    )
                    await clients.checkpointer.setup()
            except Exception as exc:
                raise RuntimeError("PostgreSQL is enabled but connection/setup failed.") from exc
        if settings.neo4j_enabled:
            try:
                clients.neo4j = create_neo4j_driver(settings)
                stack.push_async_callback(clients.neo4j.close)
                async with asyncio.timeout(settings.dependency_timeout_seconds):
                    await clients.neo4j.verify_connectivity()
                await initialize_graph(clients.neo4j, settings.neo4j_database)
                await initialize_rag_indexes(
                    clients.neo4j, settings.neo4j_database, settings.embedding_dimensions
                )
            except Exception as exc:
                raise RuntimeError("Neo4j is enabled but connection failed.") from exc
        if settings.gemini_api_key.get_secret_value():
            clients.llm = create_llm(settings)
        yield clients
