from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from app.settings import Settings


def create_postgres_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.postgres_url.get_secret_value(),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        connect_args={"timeout": settings.dependency_timeout_seconds},
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker:
    return async_sessionmaker(engine, expire_on_commit=False)
