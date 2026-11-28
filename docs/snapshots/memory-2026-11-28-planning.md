# Archived planning snapshot

Captured 2026-11-28 (Asia/Calcutta) from `docs/memory.md`. Relative links are adjusted for this archive directory. Historical status only; consult the current memory before work.

# Project memory

Last updated: 2026-11-28 (Asia/Calcutta).
Current activity: research and planning only. No business implementation started.

## Read this first on every resumed task

1. Read this file and [project_idea.md](../project_idea.md), then the relevant phase in [development_plan.md](../development_plan.md).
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
- Latest request: research and plan; **do not code yet**.
- The user requested stopping our server and will start Uvicorn themselves. Do not restart it merely to deliver this plan.

## Product scope

Source of requirements: [project_idea.md](../project_idea.md).
First pathway: type 1 diabetes with CGM and recorded insulin. The episode twin retains plans, evidence, patient reports, forecasts, questions, decisions, and follow-through. Three agent roles investigate evidence, ask focused questions, and coordinate approved care. Clinicians own treatment decisions and clinical review conditions. Quantitative forecasts: TCN +30/+60-minute glucose; CatBoost next-week TIR.

Fictional episodes demonstrate workflow. Held-out research data evaluate forecasting. Clinical usefulness requires a distinct clinician evaluation; none has occurred.

## Current-state snapshot: inspected 2026-11-28

Repository baseline commit inspected: `25489c8` (`base structure`). This identifies the inspected baseline, not a future implementation commit.

| Item | Evidence/status |
|---|---|
| Environment | Windows/PowerShell; repository `.venv` exists; dependency definitions in `pyproject.toml`; installed version snapshot in `requirements.lock.txt`. |
| Application | `app/main.py` app factory; `app/settings.py`; no root `main.py`. |
| Routes present | `/docs`, `/redoc`, `/openapi.json`, `/api/v1/health`, `/api/v1/health/ready`, `/metrics/`. |
| Clients present | Shared HTTP, optional PostgreSQL engine/sessions, optional Neo4j driver, optional ChatOpenAI; lifespan initialization/cleanup. |
| Errors/logs | JSON stdout, UUID request IDs, generic unexpected error messages, validation errors without submitted values, matched-route request metrics. |
| Agent/ML implementation | Prompt scaffold and package placeholders only. No business graphs, training pipelines, trained models, or inference feature implemented. |
| Persistence features | No domain schemas/migrations, consent/access layer, outbox worker, episode projection, or business APIs yet. |
| Observability services | Prometheus scrape/Grafana datasource files exist; no full running-stack verification. Loki/Alloy integration and dashboards not implemented. |
| External systems/data | No verified telehealth connector, device feed, notification/booking/lab connector, downloaded dataset, or trained artifact. |
| Server | Earlier Uvicorn PID 6020 was explicitly stopped. This research session did not start a server; that old PID was absent when checked. This is not a global port inventory. |
| Working tree on initial inspection | `docs/` untracked; existing scaffold committed. No secrets were inspected for planning. Recheck Git on resume. |

Verified during this planning session:

```text
.\.venv\Scripts\python.exe -m pytest -q
5 passed in 10.74s

.\.venv\Scripts\python.exe -m ruff check .
All checks passed!

.\.venv\Scripts\python.exe -m pip check
No broken requirements found.
```

These are baseline tests, not completed future-phase gates. The current tests use TestClient and test doubles; no live business HTTP endpoint, real database workflow, paid provider call, clinical effectiveness, or model accuracy was verified in this planning session. The fake-key LLM initialization test does not call the provider.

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

See [research_notes.md](../research_notes.md) for sources and caveats. The MetaboNet website was not readable through the research tool; the paper and official study access pages were readable. Dataset access and actual feature availability remain unverified.

## Phase ledger

Statuses: `NOT_STARTED`, `IN_PROGRESS`, `BLOCKED`, `VERIFIED`. A document describing a phase does not implement it.

| Phase | Deliverable | Status | Verification evidence |
|---|---|---|---|
| 0 | Baseline acceptance, contracts, dataset feasibility | NOT_STARTED | Baseline automated checks above are preliminary only; live acceptance/contracts/data audit pending. |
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

Current next step is review of the plan, not coding. On implementation authorization, begin Phase 0. Settle identity/integration contracts and clinical policy ownership before their dependent features. Resolve dataset access and coverage before training. Do not select medical thresholds, fabricate credentials, accept dataset terms on someone's behalf, or claim a real connector works based on its simulator.

Per-phase evidence will live in `docs/phase_reports/phase-NN.md` once that phase is actually executed. Store only sanitized fixtures and reports; no patient data, raw research archives, secrets, or credentials in memory or Git.

## Append-only milestone history

- 2026-11-28: Prior session created the base FastAPI scaffold and environment; later removed the duplicate root entry point and stopped its Uvicorn process at the user's request.
- 2026-11-28: Read the project idea and inspected the committed scaffold. Researched primary dataset/framework/model/monitoring references. Re-ran baseline tests (5 passed), lint, and dependency checks. Created the development plan, research notes, memory ledger, and initial snapshot. Application code unchanged; no future phase marked complete. Initial archive: [memory-2026-11-28-planning.md](../snapshots/memory-2026-11-28-planning.md).
