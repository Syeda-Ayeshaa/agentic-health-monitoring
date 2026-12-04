"""Pull queue metrics from the same database used by the separate workers."""

from datetime import UTC, datetime

from fastapi import Request
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Gauge, generate_latest
from sqlalchemy import func, literal, select, union_all

from app.models.entities import ForecastJob, GraphOutboxEvent, WorkflowJob


async def queue_metrics(request: Request) -> Response:
    sessions = request.app.state.clients.sessions
    if sessions is None:
        return Response(status_code=503)
    now = datetime.now(UTC)

    def backlog(name, model, pending):
        return select(literal(name), func.count(), func.min(model.available_at)).where(
            pending, model.available_at <= now
        )

    query = union_all(
        backlog("forecast", ForecastJob, ForecastJob.result.is_(None)),
        backlog("workflow", WorkflowJob, WorkflowJob.status.in_(("pending", "failed"))),
        backlog("graph", GraphOutboxEvent, GraphOutboxEvent.status.in_(("pending", "failed"))),
    )
    async with sessions() as session:
        rows = (await session.execute(query)).all()
    registry = CollectorRegistry()
    depth = Gauge(
        "health_queue_due_jobs", "Jobs due for processing or retry", ["queue"], registry=registry
    )
    delay = Gauge(
        "health_queue_oldest_due_seconds", "Age of oldest due job", ["queue"], registry=registry
    )
    for queue, count, oldest in rows:
        depth.labels(queue).set(count)
        delay.labels(queue).set((now - oldest).total_seconds() if oldest else 0)
    return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)
