# Agentic Health Monitoring

Python 3.11+ / FastAPI backend for patient episodes, care plans, observations,
durable reminders, and patient/episode search using PostgreSQL and Neo4j.

Read [docs/tracker.md](docs/tracker.md) for the single current roadmap, progress,
blockers, and next implementation steps. [Product requirements](docs/project_idea.md),
[dated research](docs/research_notes.md), and [historical verification reports](docs/phase_reports/)
provide supporting detail; they do not maintain parallel progress checklists.

## Local development (PowerShell)

```powershell
uv sync --locked --extra dev --python 3.13
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# Supported pure-Python fallback for Windows hosts blocking SQLAlchemy's native extension.
$env:DISABLE_SQLALCHEMY_CEXT = "1"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --loop app.core.asyncio_compat:create_selector_event_loop
```

Swagger: http://127.0.0.1:8000/docs. OpenAPI: `/openapi.json`. ReDoc: `/redoc`.
Use `.\.venv\Scripts\Activate.ps1` to activate the environment interactively.

```text
app/
  api/v1/             # Versioned routes
  api/dependencies.py # Inject shared clients and per-request DB sessions
  clients/            # PostgreSQL, Neo4j, HTTP and optional LLM clients
  core/               # Logging, metrics, middleware and error handlers
  models/             # API schemas and SQLAlchemy entities
  services/
    agents/prompts.py  # Shared agent and extraction prompts
    workflow_graph.py # Durable patient-reply wait
    ml_models/        # Placeholder for future forecast models
  main.py             # App factory and startup/shutdown lifecycle
  settings.py         # Environment configuration
.env                  # Local configuration, ignored by Git
observability/        # Prometheus scrape and Grafana datasource configuration
tests/
```

## Clients and services

Clients are created once per application worker in the FastAPI lifespan and closed
on shutdown, including partial startup failures. Use `get_clients`,
`get_postgres_session`, and `get_llm` dependencies rather than
constructing clients in service methods. PostgreSQL sessions are per request;
services own transactions with `async with session.begin():`.

Set `POSTGRES_ENABLED=true` and/or `NEO4J_ENABLED=true` only after configuring and
starting those databases. Enabled databases must connect successfully at startup.
Apply schema changes before starting the API or worker:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m scripts.run_worker
```

The worker runs PostgreSQL-leased jobs, persists LangGraph checkpoints, and drains
the Neo4j projection outbox when Neo4j is enabled. Run it in a separate terminal.
On Windows use the selector-loop Uvicorn command above for psycopg async support.
`/api/v1/health` checks the API; `/api/v1/health/ready` checks enabled databases
with bounded timeouts. Disabled databases are explicitly reported as disabled.
Set `GEMINI_API_KEY` for the shared LangChain `ChatGoogleGenerativeAI` model.
Provider/model options are defined in `app/settings.py` and `.env.example`.
No model calls run at startup.
All project agents use `app.services.agents.factory.create_project_agent`, which
uses LangChain's `create_agent` on the shared model and accepts tools, a prompt,
and an optional LangGraph checkpointer. Phase 7 adds a patient-reply workflow
persisted with a PostgreSQL LangGraph checkpointer and resumed by the separate worker.

Run the explicit synthetic connection/tool-agent check (makes hosted model calls):

```powershell
.\.venv\Scripts\python.exe -m scripts.check_llm
```

It prints pass/fail metadata without keys, provider error bodies, or reasoning content.
Phase 1 persists patients and episodes in PostgreSQL. Set `POSTGRES_ENABLED=true` and configure
`POSTGRES_URL`, then apply the migration with `python -m alembic upgrade head`. The API includes
`POST /api/v1/patients`, `GET /api/v1/patients/{patient_id}`, `POST /api/v1/episodes`,
`GET /api/v1/episodes/{episode_id}`, and `GET /api/v1/patients/{patient_id}/episodes`.
These endpoints have no authentication by user direction and are for localhost-only fictional
development data. They are not suitable for real patient records or deployment.

## Clinician chat API

### Run only the API in Docker

Copy your local `.env` to `.env.docker` and keep the database credentials and
ports. On Docker Desktop, replace `localhost` with `host.docker.internal` in
`POSTGRES_URL`, `NEO4J_URI`, and `REDIS_URL` when those services run on the host.
Use `API_ENV_FILE` to point to a different runtime environment file.

```powershell
docker compose -p ahm-api up -d --build --wait
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/ready
```

Compose starts just the API and keeps its local files in a named volume.
Apply migrations to the existing PostgreSQL database before starting the API.
For an explicit migration using the API image, run
`docker compose -p ahm-api run --rm api alembic upgrade head`.
Set `API_PORT` to use a different host port. The workers run separately.

### Authenticate and use the clinician API

Apply `alembic upgrade head` before starting the API. The clinician migration
requires permission to create the PostgreSQL reader role. Use the API with
`ENVIRONMENT=production` for clinician traffic. This exposes the authenticated
assistant and health routes and excludes the legacy development CRUD routes.

Use the trusted administration CLI to issue a token and grant access to an
already existing patient. The token is printed once and is stored only as a hash.

```powershell
.\.venv\Scripts\python.exe -m scripts.manage_clinician create demo-doctor --timezone Asia/Kolkata
.\.venv\Scripts\python.exe -m scripts.manage_clinician grant demo-doctor --patient PATIENT_UUID
```

Send `Authorization: Bearer <token>` to `POST /api/v1/assistant/query` with
`{"question":"List my assigned patients"}`. Pass the returned `session_id` for
follow-ups. `GET /api/v1/assistant/chats` lists chats and
`GET /api/v1/assistant/chats/{session_id}` returns the displayed transcript.
Use `GET /api/v1/assistant/records/{view}/{id}` for source records. A grant
revoked since a chat used a cohort makes the affected transcript unavailable.

Both assistant agents use the Data Agent's live PostgreSQL catalog and
clinician-scoped views. Neo4j reads are bounded episode traversals and their
node IDs are checked against PostgreSQL. Forecast history is available to both
agents. An explicit authenticated
`POST /api/v1/assistant/episodes/{episode_id}/forecasts/{signal}` queues a fresh
run for the existing forecast worker. Keep the bearer token on the application
server or a trusted client and use TLS outside loopback development.

Run `python -m scripts.check_clinician_chat --base-url http://127.0.0.1:8000/api/v1`
against a running clinician API to exercise live tools with fictional data.

## Logging and monitoring

Application logs are JSON on stdout with UTC timestamps, severity, logger and
request ID. Access events include method, matched route, status and duration.
`X-Request-ID` accepts UUIDs and generates one otherwise; it is echoed on responses.
Request bodies, headers, query strings, raw URL paths and exception messages are
excluded from built-in request/error logs. Custom service logs must follow the same
privacy discipline. Exception types are recorded; sanitized stack diagnostics can
be added when an operational need and suitable redaction policy are established.

Prometheus **collects metrics**; Grafana **visualizes metrics and logs**. The API
exports request counts and latency histograms at `/metrics/`, with matched route
labels to avoid unbounded cardinality. Use one Uvicorn worker per process with the
current in-process registry. Multi-worker aggregation needs additional configuration.

Native local Prometheus can use `observability/prometheus.yml`. Point Grafana's
provisioning directory at `observability/grafana/provisioning`, or add a Prometheus
datasource manually at `http://localhost:9090`. Example dashboard queries:

```promql
sum by (route) (rate(http_requests_total[5m]))
sum(rate(http_requests_total{status_code=~"5.."}[5m]))
histogram_quantile(0.95, sum by (le, route) (rate(http_request_duration_seconds_bucket[5m])))
```

The local Phase 15 monitoring stack includes Prometheus, Grafana, Loki, Alloy,
and Alertmanager. The API remains on the host. Start the stack with
`docker compose -p phase15-ops -f observability/local-compose.yml up -d`.
Run the API on loopback port 8000 and write its JSON logs as UTF-8 to
`var/phase15-logs/api.jsonl` for Alloy. Grafana provisions the Health service
operations dashboard. Alertmanager forwards to a local test receiver on port
9089. The separate `/metrics/queues` scrape reports due jobs and the age of the
oldest due job. Keep both scrapes and the monitoring stack private.

### Phase 15 acceptance

Apply migrations and start the API, workflow worker, and forecast worker. Set
the Gemini key and use synthetic data throughout. Run:

```powershell
.\.venv\Scripts\python.exe -m scripts.check_phase15 path/to/fictional-prescription.png
```

Use a clearly fictional, legible PNG with one medication. The check saves
fictional records and waits for a real reminder to become due. It checks report
correction history, forecast provenance, case routing, a cited clinician
answer, patient reply interpretation, clinician completion, and episode closure.
The recorded live run used `LLM_MODEL=gemini-3.5-flash` and
`LLM_REASONING_EFFORT=low` on the API and workflow worker.

`FORECAST_MODEL_BUNDLE` selects a trusted local directory with a manifest and
its model files. Restart the forecast worker to roll back to a previous bundle.
Existing assessments retain their original model versions. The assessment
`/outcome` subroute matches later same-series readings to an issued forecast,
and `/twin/signals/{signal}/evaluation` reports bounded coverage and error by
model version. Historical replays with targets already past at issue time are
excluded from prospective error measurements.

## Errors and checks

Errors use `{"error":{"code":"NOT_FOUND","message":"Resource not found.","details":[]},"request_id":"..."}`.
Codes include `VALIDATION_ERROR` (422), `NOT_FOUND` (404), `HTTP_ERROR` (original
HTTP status), `DEPENDENCY_UNAVAILABLE` (503), `CONFIGURATION_ERROR` (503 for
unconfigured LLM), `RESOURCE_CONFLICT` (409), and `INTERNAL_ERROR` (500). Raise `AppError` with a safe public
message for expected service failures. Unexpected exceptions return a generic
message. Validation errors omit submitted values.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
```

`uv.lock` is the dependency source for reproducible installation; `uv sync --locked --extra dev`
installs the local checkout. After deliberately changing dependencies, run `uv lock` and
`uv sync --locked --extra dev`. The obsolete editable Git snapshot was removed.

Enable the isolated local-service regression tests explicitly:

```powershell
$env:RUN_INTEGRATION_TESTS = "1"
$env:HF_HUB_OFFLINE = "1" # After the first embedding model download.
.\.venv\Scripts\python.exe -m pytest -q
```

These tests create and drop unique `cleanup_test_*` PostgreSQL schemas, create fictional
Neo4j records with unique IDs, and remove only their own graph records. They require working
PostgreSQL, Neo4j and Redis URLs in `.env` and permission to create SQL schemas. The real
384-dimensional local embedding model is exercised; prescription provider responses are
synthetic. No hosted Gemini request is made by the test suite.

Redis reads `REDIS_URL` from `.env`. Match its port to the running Redis service (the current
local container publishes port 32768); the example defaults to the standard port 6379.
Graph constraints/indexes initialize at process startup. The retry-backoff migration must
be applied before running the updated API or worker.

Evidence packs use SQL facts and reconstruct corrected observations at `known_by` before
applying `as_of`. They return at most 500 records per source type with explicit truncation
warnings. Historical briefs omit case states with an explicit warning because historical
workflow-state reconstruction is not implemented. Q&A abstains without matching eligible
citations. Care-plan/reminder list routes accept bounded `limit` and `offset` parameters.
Identity candidate discovery is bounded; truncation is reported. Search narratives are
regenerated from SQL eligibility checks rather than trusting indexed prose.


### Research notebooks

Use the **main project environment** for `machine-learning/`:

```powershell
uv sync --locked --extra dev --extra research
.\.venv\Scripts\python.exe machine-learning\run_notebooks.py
```

In VS Code select the repository `.venv` Python kernel. `01_data_exploration.ipynb`
streams the supplied files and retains audit tables/plots; `explore_data.py` contains
its read-only audit helpers. `02_model_choices.ipynb` explains model alternatives.
No cleaning, imputation or model fitting runs. Full-column scans may take several minutes.
Dataset files remain in ignored `data/`; notebook outputs contain aggregate research diagnostics.
