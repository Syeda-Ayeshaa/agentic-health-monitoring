import json
import logging
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.core.errors import AppError, ErrorCode
from app.core.logging import JsonFormatter
from app.main import create_app
from app.settings import Settings


def make_app():
    return create_app(
        Settings(
            _env_file=None,
            environment="test",
            postgres_enabled=False,
            neo4j_enabled=False,
            gemini_api_key="",
        )
    )


def test_docs_health_and_metrics():
    with TestClient(make_app()) as client:
        assert client.get("/docs").status_code == 200
        assert client.get("/openapi.json").json()["info"]["version"] == "0.1.0"
        assert client.get("/api/v1/health").json()["status"] == "ok"
        ready = client.get("/api/v1/health/ready").json()
        assert ready["dependencies"] == {
            "postgres": "disabled",
            "neo4j": "disabled",
            "redis": "disabled",
        }
        metrics = client.get("/metrics/")
        assert metrics.status_code == 200
        assert "http_requests_total" in metrics.text


def test_error_contract_and_request_correlation():
    app = make_app()

    @app.get("/test/validation")
    async def validation(count: int):
        return {"count": count}

    @app.get("/test/error")
    async def error():
        raise RuntimeError("secret-password")

    @app.get("/test/domain")
    async def domain():
        raise AppError(ErrorCode.DEPENDENCY_UNAVAILABLE, "Service unavailable.", 503)

    with TestClient(app) as client:
        request_id = str(uuid4())
        response = client.get("/missing/private-value", headers={"X-Request-ID": request_id})
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"
        assert response.json()["request_id"] == response.headers["x-request-id"] == request_id
        response = client.get("/test/validation?count=secret-password")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"
        assert "secret-password" not in response.text
        response = client.get("/test/error", headers={"X-Request-ID": "invalid"})
        assert response.status_code == 500
        UUID(response.headers["x-request-id"])
        assert response.json()["error"]["code"] == "INTERNAL_ERROR"
        assert "secret-password" not in response.text
        assert client.get("/test/domain").status_code == 503
        assert "private-value" not in client.get("/metrics/").text


def test_readiness_dependency_failure():
    app = make_app()
    with TestClient(app) as client:
        app.state.clients.neo4j = AsyncMock()
        app.state.clients.neo4j.verify_connectivity.side_effect = RuntimeError("secret")
        response = client.get("/api/v1/health/ready")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
        assert "secret" not in response.text


def test_logs_omit_exception_messages():
    try:
        raise ValueError("secret-password")
    except ValueError:
        import sys

        record = logging.LogRecord(
            "test", logging.ERROR, "", 0, "Request failed", (), sys.exc_info()
        )
    payload = JsonFormatter().format(record)
    assert "secret-password" not in payload
    assert json.loads(payload)["exception_type"] == "ValueError"


def test_llm_initialization_does_not_call_provider():
    app = create_app(
        Settings(
            _env_file=None,
            environment="test",
            postgres_enabled=False,
            neo4j_enabled=False,
            gemini_api_key="sk-local-test-only",
        )
    )
    with TestClient(app) as client:
        assert app.state.clients.llm is not None
        assert client.get("/api/v1/health").status_code == 200
    assert app.state.clients.llm is not None


def test_app_settings_are_isolated_between_app_instances():
    first_settings = Settings(_env_file=None, environment="test", app_name="First")
    second_settings = Settings(_env_file=None, environment="test", app_name="Second")
    first_app = create_app(first_settings)
    second_app = create_app(second_settings)

    assert first_app.state.settings is first_settings
    assert second_app.state.settings is second_settings
    assert first_app.title == "First"
    assert second_app.title == "Second"
