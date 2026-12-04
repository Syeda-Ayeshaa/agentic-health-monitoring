import argparse
import asyncio
import logging

from app.clients.container import managed_clients
from app.core.asyncio_compat import configure_asyncio_policy
from app.core.logging import configure_logging
from app.services.workflows import run_worker
from app.settings import get_settings

configure_asyncio_policy()


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run durable workflow and graph outbox jobs")
    parser.add_argument("--once", action="store_true", help="process current due work, then exit")
    parser.add_argument("--poll-seconds", type=float, default=1.0)
    args = parser.parse_args()
    if not 0.05 <= args.poll_seconds <= 60:
        raise SystemExit("--poll-seconds must be between 0.05 and 60")
    settings = get_settings()
    configure_logging(settings.log_level)
    if not settings.postgres_enabled:
        raise SystemExit("Enable POSTGRES_ENABLED in .env before starting the worker")
    async with managed_clients(settings) as clients:
        if clients.sessions is None or clients.checkpointer is None:
            raise SystemExit("PostgreSQL sessions and LangGraph checkpointer are required")
        logging.getLogger(__name__).info("Workflow worker started")
        try:
            await run_worker(
                clients.sessions,
                clients.checkpointer,
                driver=clients.neo4j,
                neo4j_database=settings.neo4j_database,
                graph_batch_size=settings.graph_outbox_batch_size,
                poll_seconds=args.poll_seconds,
                once=args.once,
                embeddings=clients.embeddings,
                clients=clients,
            )
        finally:
            logging.getLogger(__name__).info("Workflow worker stopped")


if __name__ == "__main__":
    asyncio.run(main())
