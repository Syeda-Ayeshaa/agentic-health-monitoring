from neo4j import AsyncDriver, AsyncGraphDatabase

from app.settings import Settings


def create_neo4j_driver(settings: Settings) -> AsyncDriver:
    return AsyncGraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_username, settings.neo4j_password.get_secret_value()),
        connection_timeout=settings.dependency_timeout_seconds,
        connection_acquisition_timeout=settings.dependency_timeout_seconds,
    )
