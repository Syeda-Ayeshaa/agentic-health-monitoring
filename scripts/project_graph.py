import argparse
import asyncio

from app.clients.embeddings import EmbeddingClient
from app.clients.neo4j import create_neo4j_driver
from app.clients.postgres import create_postgres_engine, create_session_factory
from app.services.graph_projection import initialize_graph, process_graph_outbox, rebuild_graph
from app.services.rag import initialize_rag_indexes
from app.settings import get_settings


async def main() -> None:
    parser = argparse.ArgumentParser(description="Project PostgreSQL episode records into Neo4j")
    parser.add_argument("--rebuild", action="store_true", help="rebuild all episode projections")
    args = parser.parse_args()
    settings = get_settings()
    if not settings.postgres_enabled or not settings.neo4j_enabled:
        raise SystemExit("Enable POSTGRES_ENABLED and NEO4J_ENABLED in .env first")
    engine = create_postgres_engine(settings)
    driver = create_neo4j_driver(settings)
    embeddings = EmbeddingClient(
        settings.embedding_model,
        settings.embedding_dimensions,
        settings.embedding_cache_dir,
    )
    try:
        await initialize_graph(driver, settings.neo4j_database)
        await initialize_rag_indexes(driver, settings.neo4j_database, embeddings.dimensions)
        sessions = create_session_factory(engine)
        if args.rebuild:
            result = await rebuild_graph(sessions, driver, settings.neo4j_database, embeddings)
        else:
            result = await process_graph_outbox(
                sessions,
                driver,
                settings.neo4j_database,
                settings.graph_outbox_batch_size,
                embeddings,
            )
        print(result)
    finally:
        await driver.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
