# Project memory

Last updated: 2026-11-28 (Asia/Calcutta).
Current activity: Phase 0 acceptance, contracts, and dataset-feasibility review completed; Phase 1 is next. Business-domain implementation has not started.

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
- The earlier planning-only instruction is superseded for the explicitly requested NVIDIA client migration. It does not authorize starting the business phases.
- Latest request: use LangChain `ChatNVIDIA` with `mistralai/mistral-large-4-1t-a52b`, reuse the NVIDIA key stored under `OPENAI_API_KEY`, test the live connection, and use LangChain agents throughout the project.
- The user requested stopping our server and will start Uvicorn themselves. Do not restart it merely to deliver this plan.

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
| Routes present | `/docs`, `/redoc`, `/openapi.json`, `/api/v1/health`, `/api/v1/health/ready`, `/metrics/`. |
| Clients present | Shared HTTP, optional PostgreSQL engine/sessions, optional Redis asyncio client, optional Neo4j driver, optional ChatNVIDIA. Clients are reused per lifespan. |
| Errors/logs | JSON stdout, UUID request IDs, generic unexpected error messages, validation errors without submitted values, matched-route request metrics. |
| Agent/ML implementation | Shared LangChain `create_project_agent` factory and prompt scaffold. Synthetic live tool-agent loop verified. Clinical roles, durable case graphs, training pipelines and quantitative inference remain unimplemented. |
| Persistence features | No domain schemas/migrations, consent/access layer, outbox worker, episode projection, or business APIs yet. |
| Observability services | Prometheus scrape/Grafana datasource files exist; no full running-stack verification. Loki/Alloy integration and dashboards not implemented. |
| Phase 0 | Local Uvicorn baseline routes, correlation/error behavior, dependency-disabled readiness, contracts, fictional-only assumptions, and dataset access limitations verified. See [Phase 0 report](phase_reports/phase-00.md). |
| External systems/data | NVIDIA hosted text completion and synthetic LangChain tool-agent loop verified. No verified telehealth/device/notification/booking/lab connector, downloaded dataset, or trained artifact. |
| Server | Earlier Uvicorn PID 6020 was explicitly stopped. This research session did not start a server; that old PID was absent when checked. This is not a global port inventory. |
| Redis | `app/clients/redis.py` and lifespan-managed shared client added. Redis 6.4 installed in `.venv`; app connections default disabled. Two local `redis:latest` containers answer `redis-cli ping` with `PONG`, but Docker publishes no host port, so host-side client cannot connect yet. |
| PostgreSQL | Live connection verified to PostgreSQL 19.0 using provided credentials. Only existing non-template database is `postgres`; it contains `public.test`. The configured `agentic_health` database does not exist. No database objects were changed. |
| Working tree | NVIDIA migration changes are uncommitted; planning docs and new script/tests/factory may be untracked. The local `.env` model selection was changed without displaying or modifying its credential. Recheck Git on resume. |

Verified during this planning session:

```text
.\.venv\Scripts\python.exe -m pytest -q
5 passed in 10.74s

.\.venv\Scripts\python.exe -m ruff check .
All checks passed!

.\.venv\Scripts\python.exe -m pip check
No broken requirements found.
```

These are the earlier planning-session baseline results, not completed future-phase gates. The fake-key LLM initialization test does not call the provider. See the migration evidence below for newer checks; no business API/database workflow, clinical effectiveness, or quantitative model accuracy has been verified.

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

See [research_notes.md](research_notes.md) for sources and caveats. The MetaboNet website was not readable through the research tool; the paper and official study access pages were readable. Dataset access and actual feature availability remain unverified.

## Phase ledger

Statuses: `NOT_STARTED`, `IN_PROGRESS`, `BLOCKED`, `VERIFIED`. A document describing a phase does not implement it.

| Phase | Deliverable | Status | Verification evidence |
|---|---|---|---|
| 0 | Baseline acceptance, contracts, dataset feasibility | VERIFIED | [Phase 0 report](phase_reports/phase-00.md): live Uvicorn checks passed; 10 tests, Ruff and pip check passed. Dataset sample/dictionary access is explicitly blocked pending authorized access; this blocks forecasting phases only. |
| 1 | PostgreSQL domain, access, consent, audit | NOT_STARTED | None |
| 2 | Clinician-entered versioned care plans | NOT_STARTED | None |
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

Phase 0 is verified for the local fictional-data baseline. Phase 1 is next; the existing PostgreSQL server has no `agentic_health` database, so Phase 1 needs a dedicated empty project database before migration/role tests. The selected development assumption is fictional records and local execution only; no real patient data or clinical use. Identity issuer/tenant mapping and clinician policy ownership remain open inputs. Dataset archive/dictionary access remains a scoped blocker for Phases 9–11. Redis is a reusable lifespan-managed client, but host port publishing and selecting one of the two containers are still needed for live app connectivity. No business schema/API has been implemented yet. All future agents must reuse the shared NVIDIA model through the LangChain factory. Do not select medical thresholds, fabricate credentials, accept dataset terms on someone's behalf, or claim a real connector works based on its simulator.

Per-phase evidence will live in `docs/phase_reports/phase-NN.md` once that phase is actually executed. Store only sanitized fixtures and reports; no patient data, raw research archives, secrets, or credentials in memory or Git.

## Append-only milestone history

- 2026-11-28: Prior session created the base FastAPI scaffold and environment; later removed the duplicate root entry point and stopped its Uvicorn process at the user's request.
- 2026-11-28: Read the project idea and inspected the committed scaffold. Researched primary dataset/framework/model/monitoring references. Re-ran baseline tests (5 passed), lint, and dependency checks. Created the development plan, research notes, memory ledger, and initial snapshot. Application code unchanged; no future phase marked complete. Initial archive: [memory-2026-11-28-planning.md](snapshots/memory-2026-11-28-planning.md).
- 2026-11-28: User explicitly authorized NVIDIA migration. Replaced ChatOpenAI with shared ChatNVIDIA, added LangChain agent factory and an explicit synthetic connection/tool check, updated local model configuration, dependencies, tests and README. Initial tests exposed startup discovery for the unknown-to-package model; fixed by registering its documented hosted endpoint locally. Live text and one-tool agent checks passed after sandbox network escalation. Business phases remain NOT_STARTED. Evidence: [migration report](phase_reports/nvidia-client-migration.md). Archive: [NVIDIA migration snapshot](snapshots/memory-2026-11-28-nvidia-migration.md).
- 2026-11-28: Added redis-py 6.4 async dependency, shared Redis client to lifespan-managed `Clients`, FastAPI Redis dependency, and Redis readiness check. Both local Redis containers returned PONG inside Docker; neither publishes port 6379 to the host, so application-level Redis connection test is blocked. Verified PostgreSQL 19.0 with supplied credentials; only non-template DB is `postgres`, with existing `public.test`; configured `agentic_health` DB is absent. No database changes. Final verification: 9 pytest tests passed, Ruff passed, and `pip check` passed. No business phase advanced. Archive: [Redis/PostgreSQL snapshot](snapshots/memory-2026-11-28-redis-postgres.md); Docker port exposure is the remaining setup requirement.
- 2026-11-28: Completed Phase 0 only. Defined local fictional-data assumptions, domain vocabulary, actor boundaries, error/status conventions, and adapter interfaces; reviewed current MetaboNet/Jaeb access pages and recorded unavailable sample/dictionary as a scoped forecasting blocker. Live Uvicorn checks passed for docs, OpenAPI, health/readiness, metrics, request ID behavior, and generic 404; dependencies reported disabled. Added settings-isolation regression test. Final gates: 10 pytest passed, Ruff passed, pip check passed. Phase 1 remains unimplemented. Report: [Phase 0](phase_reports/phase-00.md); archive: [Phase 0 snapshot](snapshots/memory-2026-11-28-phase-00.md).
