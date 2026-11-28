# Project memory

Last updated: 2026-11-28 (Asia/Calcutta).
Current activity: Phase 2 observation-ingestion foundation implemented and verified; original Phase 2 care-plan workflow remains unimplemented and should be rescheduled before prescription extraction.

## Read this first on every resumed task

1. Read this file and [project_idea.md](project_idea.md), then the relevant phase in [development_plan.md](development_plan.md).
2. Inspect current code, Git changes, and the latest phase report before relying on any status below. Code, reproducible evidence, and the user's latest instructions outrank an outdated memory entry.
3. Separate requirements, proposed decisions, implemented code, and verified behavior. Missing evidence means unverified; it never means success.
4. Work on one phase at a time. Run that phase's actual HTTP/API and integration gates plus regression checks before advancing.
5. At the end of a work session update the snapshot and ledger, append a dated history entry, and link test evidence. At a verified milestone or plan change, archive an immutable copy under `docs/snapshots/` with a unique dated filename. Never overwrite an older snapshot.

Memory reduces context loss; it is not a guarantee against mistakes. Re-verify uncertain facts.

## User instructions that persist

- Stack: Python, FastAPI, PostgreSQL, Neo4j, LangChain and LangGraph; TCN and CatBoost implement the two quantitative models in the idea.
- Keep `main.py` and `settings.py` inside `app/` only; no root aliases or duplicate configuration modules.
- Preserve API versioning, reusable lifespan-managed clients, `models/`, `services/agents/prompts.py`, and `services/ml_models/`.
- Use structured professional logging, clear error codes/messages, Prometheus metrics, and Grafana monitoring. Grafana log viewing also requires log storage/shipping.
- Docker packaging is the final implementation phase.
- Test the actual implemented code and APIs after every phase; pass its gates before moving to the next phase.
- Maintain this file with the plan, implemented steps, and a current-state snapshot.
- Phases 0 and 1 were explicitly authorized and are complete. The user subsequently requested Phase 2 implementation, clarified event-ID-based observation deduplication, and authorized live endpoint testing.
- Latest request: use LangChain `ChatNVIDIA` with `mistralai/mistral-large-4-1t-a52b`, reuse the NVIDIA key stored under `OPENAI_API_KEY`, test the live connection, and use LangChain agents throughout the project.
- The user requested stopping our server and will start Uvicorn themselves. Do not restart it merely to deliver this plan.
- Latest Phase 1 scope correction: do not add authentication, users, tenants, clinician assignments, or a consent API/table. Keep this implementation local-only with fictional data. Implement patient/episode APIs and basic audit events; authentication/consent requirements must be settled before real patient data or external clinical integrations.

## Product scope

Source of requirements: [project_idea.md](project_idea.md).
First pathway: type 1 diabetes with CGM and recorded insulin. The episode twin retains plans, evidence, patient reports, forecasts, questions, decisions, and follow-through. Three agent roles investigate evidence, ask focused questions, and coordinate approved care. Clinicians own treatment decisions and clinical review conditions. Quantitative forecasts: TCN +30/+60-minute glucose; CatBoost next-week TIR.

Fictional episodes demonstrate workflow. Held-out research data evaluate forecasting. Clinical usefulness requires a distinct clinician evaluation; none has occurred.

## Current-state snapshot: inspected 2026-11-28

Repository baseline commit inspected: `25489c8` (`base structure`). This identifies the inspected baseline, not a future implementation commit.

| Item | Evidence/status |
|---|---|
| Environment | Windows/PowerShell; repository `.venv` exists; dependency definitions in `pyproject.toml`; installed version snapshot in `requirements.lock.txt`. |
| Application | `app/main.py` app factory; `app/settings.py`; no root `main.py`. |
| Routes present | `/docs`, `/redoc`, `/openapi.json`, health/readiness/metrics, patient/episode routes, and episode observation batch-ingest/list routes under `/api/v1`. See [Phase 2 report](phase_reports/phase-02.md). |
| Clients present | Shared HTTP, optional PostgreSQL engine/sessions, optional Redis asyncio client, optional Neo4j driver, optional ChatNVIDIA. Clients are reused per lifespan. |
| Errors/logs | JSON stdout, UUID request IDs, generic unexpected error messages, validation errors without submitted values, matched-route request metrics. |
| Agent/ML implementation | Shared LangChain `create_project_agent` factory and prompt scaffold. Synthetic live tool-agent loop verified. Clinical roles, durable case graphs, training pipelines and quantitative inference remain unimplemented. |
| Persistence features | Alembic head `d881780fb1f5`; PostgreSQL `patients`, `episodes`, `observations`, and `audit_events`; patient/episode/observation APIs. Event ID uniqueness is patient/source scoped. No authentication/authorization or consent API/table by user direction. No outbox worker or graph projection yet. |
| Observability services | Prometheus scrape/Grafana datasource files exist; no full running-stack verification. Loki/Alloy integration and dashboards not implemented. |
| Phase 0 | Local Uvicorn baseline routes, correlation/error behavior, dependency-disabled readiness, contracts, fictional-only assumptions, and dataset access limitations verified. See [Phase 0 report](phase_reports/phase-00.md). |
| Phase 1 | PostgreSQL patient/episode schema and live APIs verified at Alembic head `faa8c008cbcf`; no auth or consent by user direction. See [Phase 1 report](phase_reports/phase-01.md). |
| External systems/data | NVIDIA hosted text completion and synthetic LangChain tool-agent loop verified. No verified telehealth/device/notification/booking/lab connector, downloaded dataset, or trained artifact. |
| Server | Phase acceptance Uvicorn processes were started on localhost and stopped after HTTP checks. No dev server should be assumed running. |
| Redis | `app/clients/redis.py` and lifespan-managed shared client added. Redis 6.4 installed in `.venv`; app connections default disabled. Two local `redis:latest` containers answer `redis-cli ping` with `PONG`, but Docker publishes no host port, so host-side client cannot connect yet. |
| PostgreSQL | PostgreSQL 19.0 reachable using provided local credentials. Dedicated `agentic_health` database created and migrated to `faa8c008cbcf`; existing `postgres.public.test` was left untouched. `.env` enables PG and uses `agentic_health`. |
| Working tree | Phase 0/1 code and docs are in the working tree, alongside prior NVIDIA and Redis work. Recheck `git status` before further changes. `.env` is ignored and must not be printed. |

Historical scaffold baseline (before Phases 0–1):

```text
.\.venv\Scripts\python.exe -m pytest -q
5 passed in 10.74s

.\.venv\Scripts\python.exe -m ruff check .
All checks passed!

.\.venv\Scripts\python.exe -m pip check
No broken requirements found.
```

These are historical baseline results, not Phase 0/1 gates. The fake-key LLM initialization test does not call the provider. See the Phase 0 and Phase 1 reports for later checks; no clinical effectiveness or quantitative model accuracy has been verified.

Latest migration verification (2026-11-28): 8 tests passed in 15.44s after removal of unused OpenAI packages; final regression results are recorded in [the migration report](phase_reports/nvidia-client-migration.md). A live NVIDIA text request passed, and a LangChain agent invoked the harmless `connection_probe` tool exactly once and returned its marker; combined elapsed time was 6.61s. No images or patient content were sent. This does not validate image extraction, structured-output accuracy, or clinical agents. Script: `python -m scripts.check_llm` from the activated project environment.

Provider defaults: temperature 0.5, top-p 1, max completion tokens 4096, frequency/presence penalties 0, high reasoning effort, request timeout 90 seconds. Hosted URL: `https://integrate.api.nvidia.com/v1`. The model is registered locally using the integration's public API because its bundled catalog lacks this model; this prevents startup discovery requests. Secret values and reasoning content are excluded from check output. The old OpenAI client/SDK were removed from the environment and direct dependency declaration.

## Proposed architectural decisions — not implemented

| ID | Proposal |
|---|---|
| D01 | PostgreSQL is authoritative; Neo4j is an idempotent, rebuildable relationship projection. |
| D02 | Transactional outbox and leased PostgreSQL jobs; no initial Redis/Kafka requirement. |
| D03 | Durable PostgreSQL LangGraph checkpoints; separate scheduling and side-effect reconciliation. |
| D04 | File/artifact storage behind an adapter; metadata and access controls in PostgreSQL. |
| D05 | Manual approved-plan workflow before prescription extraction; deterministic rules before LLM decisions. |
| D06 | Raw versus corrected evidence, event versus arrival time, and historical assessment snapshots remain distinct. |
| D07 | Patient-separated, time-aware model evaluation with simple baselines and an untouched study holdout where feasible. |
| D08 | JSON logs → Alloy → Loki → Grafana; API/worker metrics → Prometheus → Grafana. |

See [research_notes.md](research_notes.md) for sources and caveats. The current MetaboNet data page is readable, but downloading requires sign-in and the dictionary was not readable. Dataset sample and actual feature availability remain unverified.

## Phase ledger

Statuses: `NOT_STARTED`, `IN_PROGRESS`, `BLOCKED`, `VERIFIED`. A document describing a phase does not implement it.

| Phase | Deliverable | Status | Verification evidence |
|---|---|---|---|
| 0 | Baseline acceptance, contracts, dataset feasibility | VERIFIED | [Phase 0 report](phase_reports/phase-00.md): live Uvicorn checks passed; 10 tests, Ruff and pip check passed. Dataset sample/dictionary access is explicitly blocked pending authorized access; this blocks forecasting phases only. |
| 1 | PostgreSQL patients, episodes, and basic audit (revised per user; no auth/consent) | VERIFIED | [Phase 1 report](phase_reports/phase-01.md): migration applied; real HTTP create/read/list, validation/conflict paths, audit rows, and persistence after Uvicorn restart passed; 10 regression tests, Ruff, formatting, pip check, Alembic check passed. |
| 2 | Observation-ingestion foundation (pulled forward from original Phase 4 at user's request; care plans deferred) | VERIFIED | [Phase 2 report](phase_reports/phase-02.md): migration `faa345f9acc4`; live HTTP ingest/replay/list/missing/validation/conflict paths and DB persistence passed; 12 tests, Ruff, formatting, pip check and Alembic check passed. |
| 3 | Image/PDF extraction and human review | NOT_STARTED | None |
| 4 | Observations and treatment timeline | NOT_STARTED | None |
| 5 | Neo4j twin and deterministic monitoring | NOT_STARTED | None |
| 6 | Durable cases, workers, reminders, waits | NOT_STARTED | None |
| 7 | Investigator and patient follow-up agents | NOT_STARTED | None |
| 8 | Coordination and appointment recovery | NOT_STARTED | None |
| 9 | Research pipeline and baseline forecasts | NOT_STARTED | None |
| 10 | TCN training, evaluation, serving | NOT_STARTED | None |
| 11 | Weekly CatBoost training, evaluation, serving | NOT_STARTED | None |
| 12 | Integrated acceptance and observability | NOT_STARTED | None |
| 13 | Docker and clean-machine verification | NOT_STARTED | None |

## Open decisions / next work

Phases 0–2 as user-scoped are verified. The user selected observations as Phase 2, pulling a subset of original Phase 4 forward; the original structured care-plan workflow remains unimplemented and needs rescheduling before extraction can activate a plan. Phase 2 remains unauthenticated with no consent API/table and must remain localhost/fictional-data only. Database schema head: `d881780fb1f5`. Dataset archive/dictionary access remains a scoped blocker for Phases 9–11. Redis containers still do not publish a host port, so live application Redis connectivity remains unavailable. Future real clinical data integrations require the user to revisit authentication and consent policy. All future agents must reuse the shared NVIDIA model through the LangChain factory. Do not select medical thresholds, fabricate credentials, accept dataset terms on someone's behalf, or claim a real connector works based on its simulator.

Per-phase evidence will live in `docs/phase_reports/phase-NN.md` once that phase is actually executed. Store only sanitized fixtures and reports; no patient data, raw research archives, secrets, or credentials in memory or Git.

## Append-only milestone history

- 2026-11-28: Prior session created the base FastAPI scaffold and environment; later removed the duplicate root entry point and stopped its Uvicorn process at the user's request.
- 2026-11-28: Read the project idea and inspected the committed scaffold. Researched primary dataset/framework/model/monitoring references. Re-ran baseline tests (5 passed), lint, and dependency checks. Created the development plan, research notes, memory ledger, and initial snapshot. Application code unchanged; no future phase marked complete. Initial archive: [memory-2026-11-28-planning.md](snapshots/memory-2026-11-28-planning.md).
- 2026-11-28: User explicitly authorized NVIDIA migration. Replaced ChatOpenAI with shared ChatNVIDIA, added LangChain agent factory and an explicit synthetic connection/tool check, updated local model configuration, dependencies, tests and README. Initial tests exposed startup discovery for the unknown-to-package model; fixed by registering its documented hosted endpoint locally. Live text and one-tool agent checks passed after sandbox network escalation. Business phases remain NOT_STARTED. Evidence: [migration report](phase_reports/nvidia-client-migration.md). Archive: [NVIDIA migration snapshot](snapshots/memory-2026-11-28-nvidia-migration.md).
- 2026-11-28: Added redis-py 6.4 async dependency, shared Redis client to lifespan-managed `Clients`, FastAPI Redis dependency, and Redis readiness check. Both local Redis containers returned PONG inside Docker; neither publishes port 6379 to the host, so application-level Redis connection test is blocked. Verified PostgreSQL 19.0 with supplied credentials; only non-template DB is `postgres`, with existing `public.test`; configured `agentic_health` DB is absent. No database changes. Final verification: 9 pytest tests passed, Ruff passed, and `pip check` passed. No business phase advanced. Archive: [Redis/PostgreSQL snapshot](snapshots/memory-2026-11-28-redis-postgres.md); Docker port exposure is the remaining setup requirement.
- 2026-11-28: Completed Phase 0 only. Defined local fictional-data assumptions, domain vocabulary, actor boundaries, error/status conventions, and adapter interfaces; reviewed current MetaboNet/Jaeb access pages and recorded unavailable sample/dictionary as a scoped forecasting blocker. Live Uvicorn checks passed for docs, OpenAPI, health/readiness, metrics, request ID behavior, and generic 404; dependencies reported disabled. Added settings-isolation regression test. Final gates: 10 pytest passed, Ruff passed, pip check passed. Phase 1 remains unimplemented. Report: [Phase 0](phase_reports/phase-00.md); archive: [Phase 0 snapshot](snapshots/memory-2026-11-28-phase-00.md).
- 2026-11-28: Implemented Phase 1 at user's revised scope: no authentication or consent API/table; local-only patient/episode APIs and transactional write audit. Created the dedicated `agentic_health` database, applied Alembic revision `faa8c008cbcf`, verified actual HTTP create/read/list/conflict/validation behavior, directly confirmed audit rows, restarted Uvicorn and read records back. Final gates: 10 pytest passed, Ruff and formatting passed, pip check clean, Alembic current/check clean. Report: [Phase 1](phase_reports/phase-01.md); archive: [Phase 1 snapshot](snapshots/memory-2026-11-28-phase-01.md). No Phase 2 work started.
- 2026-11-28: Per the user's follow-up, implemented observation ingestion as Phase 2 (pulled forward from the original Phase 4), with patient/source-scoped event-ID deduplication. Migrations `faa345f9acc4` and `d881780fb1f5`; real HTTP acceptance paths verified against PostgreSQL, including cross-episode replay, changed-payload conflict, unknown episode, validation failures, and chronological listing; direct DB reads confirmed rows/audit. Regression suite 12 passed; Ruff, formatting, pip check, and Alembic check passed. Uvicorn stopped after test. The original Phase 2 care-plan workflow and broader Phase 4 timeline are still open. Report: [Phase 2](phase_reports/phase-02.md); archive: [Phase 2 snapshot](snapshots/memory-2026-11-28-phase-02.md).
