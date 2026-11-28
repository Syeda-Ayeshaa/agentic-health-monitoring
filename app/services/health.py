import asyncio
import logging

from app.clients.container import Clients
from app.settings import Settings

logger = logging.getLogger(__name__)


async def check_dependencies(clients: Clients, settings: Settings) -> dict[str, str]:
    checks = {"postgres": "disabled", "neo4j": "disabled", "redis": "disabled"}
    if clients.redis is not None:
        try:
            async with asyncio.timeout(settings.dependency_timeout_seconds):
                await clients.redis.ping()
            checks["redis"] = "ok"
        except Exception:
            logger.exception("Redis readiness check failed")
            checks["redis"] = "unavailable"
    if clients.postgres is not None:
        try:
            async with asyncio.timeout(settings.dependency_timeout_seconds):
                async with clients.postgres.connect() as connection:
                    await connection.exec_driver_sql("SELECT 1")
            checks["postgres"] = "ok"
        except Exception:
            logger.exception("PostgreSQL readiness check failed")
            checks["postgres"] = "unavailable"
    if clients.neo4j is not None:
        try:
            async with asyncio.timeout(settings.dependency_timeout_seconds):
                await clients.neo4j.verify_connectivity()
            checks["neo4j"] = "ok"
        except Exception:
            logger.exception("Neo4j readiness check failed")
            checks["neo4j"] = "unavailable"
    return checks
