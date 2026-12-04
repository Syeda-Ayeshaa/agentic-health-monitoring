import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from prometheus_client import CollectorRegistry, make_asgi_app

from app.api.queue_metrics import queue_metrics
from app.api.v1.router import clinician_router, router
from app.clients.container import managed_clients
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.observability import ObservabilityMiddleware
from app.models.errors import ErrorResponse
from app.settings import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    logger = logging.getLogger(__name__)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            async with managed_clients(settings) as clients:
                app.state.clients = clients
                logger.info("Application started")
                yield
        finally:
            logger.info("Application stopped")

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        responses={500: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    )
    app.state.settings = settings
    registry = CollectorRegistry()
    app.add_middleware(ObservabilityMiddleware, registry=registry)
    register_exception_handlers(app)
    app.include_router(clinician_router if settings.environment == "production" else router)
    app.add_api_route("/metrics/queues", queue_metrics, include_in_schema=False)
    app.mount("/metrics", make_asgi_app(registry=registry))
    return app


app = create_app()
