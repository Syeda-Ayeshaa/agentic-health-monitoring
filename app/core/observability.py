import logging
from time import perf_counter
from uuid import UUID, uuid4

from prometheus_client import CollectorRegistry, Counter, Histogram
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import ErrorCode, error_response
from app.core.logging import request_id_context

logger = logging.getLogger(__name__)


class ObservabilityMiddleware:
    def __init__(self, app: ASGIApp, registry: CollectorRegistry):
        self.app = app
        self.requests = Counter(
            "http_requests_total",
            "HTTP requests",
            ["method", "route", "status_code"],
            registry=registry,
        )
        self.duration = Histogram(
            "http_request_duration_seconds",
            "HTTP request duration",
            ["method", "route"],
            registry=registry,
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        try:
            request_id = str(UUID(request.headers.get("x-request-id", "")))
        except ValueError:
            request_id = str(uuid4())
        scope.setdefault("state", {})["request_id"] = request_id
        token = request_id_context.set(request_id)
        started = perf_counter()
        status = 500
        response_started = False

        async def wrapped_send(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status = message["status"]
                response_started = True
                message["headers"] = list(message.get("headers", [])) + [
                    (b"x-request-id", request_id.encode())
                ]
            await send(message)

        try:
            await self.app(scope, receive, wrapped_send)
        except Exception:
            logger.exception(
                "Unhandled request failure",
                extra={
                    "error_code": ErrorCode.INTERNAL_ERROR,
                },
            )
            if response_started:
                raise
            response = error_response(
                request, 500, ErrorCode.INTERNAL_ERROR, "An unexpected error occurred."
            )
            await response(scope, receive, wrapped_send)
        finally:
            elapsed = perf_counter() - started
            route = getattr(scope.get("route"), "path", "unmatched")
            method = scope["method"]
            if method not in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}:
                method = "OTHER"
            self.requests.labels(method, route, str(status)).inc()
            self.duration.labels(method, route).observe(elapsed)
            logger.info(
                "HTTP request completed",
                extra={
                    "method": method,
                    "route": route,
                    "status_code": status,
                    "duration_ms": round(elapsed * 1000, 2),
                },
            )
            request_id_context.reset(token)
