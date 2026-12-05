# Agentic Health Monitoring API

FastAPI backend for the medical application. PostgreSQL, Neo4j and Redis run as separate services; this repository's Docker Compose file starts only the API.

## Start the API with Docker

Create `.env.docker` from your configured `.env`. When the databases run on the Windows host, use `host.docker.internal` instead of `localhost` in `POSTGRES_URL`, `NEO4J_URI` and `REDIS_URL`.

```powershell
docker compose up -d --build --wait
```

## Start the API in a terminal

Requires Python 3.13 and [uv](https://docs.astral.sh/uv/).

```powershell
uv sync --locked --extra dev --python 3.13
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
$env:DISABLE_SQLALCHEMY_CEXT = "1"
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --loop app.core.asyncio_compat:create_selector_event_loop
```

Configure `.env` with the connection URLs and set `POSTGRES_ENABLED`, `NEO4J_ENABLED` and `REDIS_ENABLED` to `true` for services the API should connect to. Apply database migrations before startup when needed:

```powershell
uv run alembic upgrade head
```

## Other containers

PostgreSQL, Neo4j and Redis are separate from the API Compose setup. Start or manage them using your existing local containers and configure their URLs in `.env` (terminal) or `.env.docker` (API container). The background workers also run separately from the API.

API docs: http://127.0.0.1:8000/docs

Readiness: http://127.0.0.1:8000/api/v1/health/ready
