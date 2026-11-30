# Project memory

Last updated: 2026-11-30 (Asia/Calcutta).
Current activity: Phases 0-6 are verified for localhost fictional-data use. Phase 7 automatic plan-driven reminder generation is implemented and verified; next is Phase 8 hybrid patient/episode discovery and Neo4j-vector RAG, then Phase 9 dashboard integration.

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
- Provider selection updated 2026-11-29: use LangChain `ChatGoogleGenerativeAI` with `gemini-3.5-flash-lite`; read `GEMINI_API_KEY` from `.env`. Prior NVIDIA integration is historical and has been removed from runtime dependencies.
- The user requested stopping our server and will start Uvicorn themselves. Do not restart it merely to deliver this plan.
- Latest Phase 1 scope correction: do not add authentication, users, tenants, clinician assignments, or a consent API/table. Keep this implementation local-only with fictional data. Implement patient/episode APIs and basic audit events; authentication/consent requirements must be settled before real patient data or external clinical integrations.
- Revised product implementation order: Phase 3 clinician-entered care-plan drafts/approval/versioning; Phase 4 prescription upload into an unapproved draft; Phase 5 observation ingestion and reports; Phase 6 Neo4j digital twin; Phase 7 durable reminders/cases/workers (verified); Phase 8 hybrid patient/episode discovery with Neo4j vector + full-text indexes, grounded patient/episode summaries, time-aware evidence packs, and search APIs; Phase 9 local clinician dashboard integration; Phase 10 research pipeline/baselines; Phase 11 TCN; Phase 12 CatBoost; Phase 13 Evidence Investigator and Patient Follow-up Agent; Phase 14 care coordination; Phase 15 integrated acceptance/operational readiness; Phase 16 Docker. Phase 2 observation batch API was implemented ahead of its natural product-flow position and was extended in Phase 5. Neo4j vector capability and embedding provider must be checked/evaluated in Phase 8; names and identifiers are searched lexically and are excluded from embeddings.

## Product scope

Source of requirements: [project_idea.md](project_idea.md).
First pathway: type 1 diabetes with CGM and recorded insulin. The episode twin retains plans, evidence, patient reports, forecasts, questions, decisions, and follow-through. Three agent roles investigate evidence, ask focused questions, and coordinate approved care. Clinicians own treatment decisions and clinical review conditions. Quantitative forecasts: TCN +30/+60-minute glucose; CatBoost next-week TIR.

Fictional episodes demonstrate workflow. Held-out research data evaluate forecasting. Clinical usefulness requires a distinct clinician evaluation; none has occurred.

## Current-state snapshot: inspected 2026-11-29

Repository baseline commit inspected: `25489c8` (`base structure`). This identifies the inspected baseline, not a future implementation commit.

| Item | Evidence/status |
|---|---|
| Environment | Windows/PowerShell; repository `.venv` exists; dependency definitions in `pyproject.toml`; installed version snapshot in `requirements.lock.txt`. |
| Application | `app/main.py` app factory; `app/settings.py`; no root `main.py`. |
| Routes present | `/docs`, `/redoc`, `/openapi.json`, health/readiness/metrics, patients/episodes/observations/care-plans/prescriptions/twin and Phase 7 case/reminder routes under `/api/v1`. See the relevant phase reports. |
| Clients present | Shared HTTP, optional PostgreSQL engine/sessions, optional Redis asyncio client, optional Neo4j driver, optional Gemini `ChatGoogleGenerativeAI`, and PostgreSQL `AsyncPostgresSaver`. Lifespan-managed API/worker clients are reused and closed. |
| Errors/logs | JSON stdout, UUID request IDs, generic unexpected error messages, validation errors without submitted values, matched-route request metrics. |
| Agent/ML implementation | Shared LangChain `create_project_agent` and prompt scaffold. Phase 7 durable patient-reply graph pauses/resumes with PostgreSQL checkpoints. Clinical reasoning roles, research pipelines, and quantitative inference remain unimplemented. |
| Persistence features | Alembic head `b7c2d30f91a4`; PostgreSQL includes core clinical-demo tables plus workflow cases/replies/decisions/jobs, reminder occurrences, simulator deliveries, and acknowledgments. LangGraph owns its checkpoint tables. No authentication/authorization or consent API/table by user direction. |
| Observability services | Prometheus scrape/Grafana datasource files exist; no full running-stack verification. Loki/Alloy integration and dashboards not implemented. |
| Phase 0 | Local Uvicorn baseline routes, correlation/error behavior, dependency-disabled readiness, contracts, fictional-only assumptions, and dataset access limitations verified. See [Phase 0 report](phase_reports/phase-00.md). |
| Phase 1 | PostgreSQL patient/episode schema and live APIs verified at Alembic head `faa8c008cbcf`; no auth or consent by user direction. See [Phase 1 report](phase_reports/phase-01.md). |
| External systems/data | Gemini 3.5 Flash-Lite text completion, LangChain tool-agent loop, and fictional PDF extraction verified. No verified telehealth/device/notification/booking/lab connector, downloaded dataset, or trained artifact. |
| Server | Phase 7 Uvicorn acceptance server was stopped after live API checks. No dev server should be assumed running. |
| Redis | `app/clients/redis.py` and lifespan-managed shared client added. Redis 6.4 installed in `.venv`; app connections default disabled. Two local `redis:latest` containers answer `redis-cli ping` with `PONG`, but Docker publishes no host port, so host-side client cannot connect yet. |
| PostgreSQL | PostgreSQL 19.0 reachable using provided local credentials. Dedicated `agentic_health` database created and migrated to `faa8c008cbcf`; existing `postgres.public.test` was left untouched. `.env` enables PG and uses `agentic_health`. |
| Working tree | Phase 7 implementation/report and prior RAG planning docs may be uncommitted. Recheck `git status` before further changes. `.env` is ignored and must not be printed. |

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

Historical NVIDIA migration verification (2026-11-28): 8 tests passed in 15.44s after removal of unused OpenAI packages; final regression results are recorded in [the migration report](phase_reports/nvidia-client-migration.md). At that time, a live NVIDIA text request passed, and a LangChain agent invoked the harmless `connection_probe` tool exactly once and returned its marker; combined elapsed time was 6.61s. No images or patient content were sent. This does not validate image extraction, structured-output accuracy, or clinical agents. Script: `python -m scripts.check_llm` from the activated project environment.

Historical NVIDIA provider settings above no longer apply. Current model: `gemini-3.5-flash-lite`; max output tokens 4096, medium thinking level, 90-second request timeout. Gemini 3.5 Flash-Lite ignores temperature/top-p and uses provider defaults. `GEMINI_API_KEY` values are never written to logs or test reports.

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
| 3 | Clinician-entered care-plan draft, approval, and version lifecycle | VERIFIED | [Phase 3 report](phase_reports/phase-03.md): migration `65f0c39c00e9`; live create/read/edit/list/approve/version/active and conflict/not-found/validation paths; persistence and audit confirmed after Uvicorn restart; 15 tests, Ruff, format, pip, Alembic checks passed. |
| 4 | Prescription upload and multimodal extraction into a reviewable, unapproved plan draft | VERIFIED | [Phase 4 report](phase_reports/phase-04.md): Gemini synthetic text/tool checks passed; fictional PDF API flow persisted and read back a source-grounded draft through PostgreSQL; 22 tests and Ruff/pip/Alembic checks passed. Synchronous only; durable extraction jobs deferred to Phase 7. |
| 5 | Complete observation ingestion, patient reports, and treatment timeline | VERIFIED | [Phase 5 report](phase_reports/phase-05.md): live Uvicorn + PostgreSQL acceptance passed; 25 tests, Ruff, format, pip, and Alembic checks passed. |
| 6 | Neo4j digital twin and deterministic monitoring | VERIFIED | [Phase 6 report](phase_reports/phase-06.md): live local PostgreSQL/Neo4j projection, stale/current twin API, retry recovery, and repeated rebuild passed; 27 tests and Ruff/format/pip/Alembic checks passed. |
| 7 | Durable cases, reminders, workers, and waits | VERIFIED | Migration `c4a9e71d3f20`; live API confirmed no schedule before approval, automatic schedule activation, worker expansion and delivery, and persisted acknowledgment. 32 tests and quality/migration gates passed. Gemini upload was unavailable during this run due to network failure. |
| 8 | Hybrid patient/episode discovery, Neo4j vector RAG, grounded summaries and evidence packs | NOT_STARTED | Revised scope; verify Neo4j version/embedding choice; local fictional data only. |
| 9 | Clinician search and dynamic dashboard integration | NOT_STARTED | No frontend integration is verified yet; inspect available UI before implementation. |
| 10 | Research pipeline and baseline forecasts | NOT_STARTED | Dataset access remains a blocker. |
| 11 | TCN training, evaluation, serving | NOT_STARTED | Depends on Phase 10. |
| 12 | Weekly CatBoost training, evaluation, serving | NOT_STARTED | Depends on Phase 10. |
| 13 | Evidence Investigator and Patient Follow-up Agent | NOT_STARTED | Depends on Phase 8 retrieval and Phase 11/12 forecasts. |
| 14 | Care coordination and appointment recovery | NOT_STARTED | Existing telehealth API contracts unavailable. |
| 15 | Integrated acceptance and operational readiness | NOT_STARTED | Full fictional journey; access-policy gate before real data. |
| 16 | Docker and clean-machine verification | NOT_STARTED | Final packaging phase. |

## Open decisions / next work

Phases 0-7 are verified for localhost fictional-data use. Phase 7 activates recurring schedules from explicit clinician-confirmed plan fields after approval. Prescription intake remains a draft until approval. Gemini upload could not be re-tested in this session due to outbound network failure.

Next, Phase 8 is hybrid patient/episode discovery, Neo4j vector/full-text retrieval, source-grounded summaries, and time-aware evidence packs. Phase 9 connects search and episode selection to a clinician dashboard. Later phases are research/baseline (10), TCN (11), CatBoost (12), Evidence Investigator/Patient Follow-up Agent (13), care coordination (14), integrated acceptance/operational readiness (15), and Docker (16). Neo4j is a rebuildable relationship/search projection; PostgreSQL is authoritative. Verify Neo4j version, vector-index capability, and embedding provider before Phase 8 implementation. Names and identifiers use exact/fuzzy lexical fields and are excluded from embeddings. GenAI may draft summaries from bounded records, but each claim must cite existing source IDs; the summary is a search aid, not a new clinical fact. Agents receive scoped retrieval results, never unrestricted database access.

The app has no authentication or consent API/table by user direction and remains localhost/fictional-data only. Cross-patient search over real records requires revisiting clinician/patient access, panel scope, consent, and audit rules first. Schema head: `c4a9e71d3f20`. Neo4j credentials remain in ignored `.env`; never echo/archive secrets. Dataset archive/dictionary access remains a blocker for Phases 10?12; no units or normalized values may be guessed. Redis containers do not publish a host port. Existing telehealth/device/appointment/lab integration contracts are missing. Future agents reuse the shared Gemini/LangChain factory. Do not fabricate credentials, accept dataset terms, or claim a simulator is a real connector.

## Phase 3 implementation details — complete

**Goal:** establish the clinician-entered care-plan lifecycle before OCR. A plan begins as a draft; only an explicit approval makes it active. Phase 4 OCR will produce this same draft type and cannot approve it. Implemented and verified; see [Phase 3 report](phase_reports/phase-03.md).

1. Finalize a bounded plan schema for medication instructions, explicitly stated strength/unit/route/schedule/duration, monitoring goals, reminders, review windows, required tests/follow-up, source, and effective time. Missing or ambiguous instructions remain unresolved; do not infer medical directions.
2. Add versioned PostgreSQL persistence linked to an episode. Preserve who/source supplied each draft, state, version, effective time, approval time, and prior versions. Keep approval transitions transactional and audit each create/edit/approve/supersede action without copying medication details into audit logs.
3. Implement draft create, read, edit, episode history, and active-plan retrieval APIs. Proposed route family: `POST /api/v1/episodes/{episode_id}/care-plans`, `GET /api/v1/care-plans/{plan_id}`, `PATCH /api/v1/care-plans/{plan_id}`, `GET /api/v1/episodes/{episode_id}/care-plans`, and `POST /api/v1/care-plans/{plan_id}/approve`. Revise exact routes/schemas before coding.
4. Define version behavior: creating/editing a draft never changes the active plan; approving a new version applies its effective time and preserves prior history; stale or conflicting approvals return a typed 409. Supersession does not erase the old plan.
5. Keep approval identity as a supplied local/demo clinician reference only. No authentication, authorization, users, or consent API/table in this phase, by the user's standing instruction; all use remains localhost and fictional data.
6. Verification passed: live PostgreSQL-backed HTTP flows covered draft create/read/edit/list, inactive-before-approval, activation, version history, replacement approval, stale conflicts, invalid/missing fields, nonexistent episode/plan, and audit rows. Restarted Uvicorn and verified versions persisted. Alembic, 15 regression tests, Ruff, formatting, and pip checks passed.

Per-phase evidence will live in `docs/phase_reports/phase-NN.md` once that phase is actually executed. Store only sanitized fixtures and reports; no patient data, raw research archives, secrets, or credentials in memory or Git.

## Append-only milestone history

- 2026-11-28: Prior session created the base FastAPI scaffold and environment; later removed the duplicate root entry point and stopped its Uvicorn process at the user's request.
- 2026-11-28: Read the project idea and inspected the committed scaffold. Researched primary dataset/framework/model/monitoring references. Re-ran baseline tests (5 passed), lint, and dependency checks. Created the development plan, research notes, memory ledger, and initial snapshot. Application code unchanged; no future phase marked complete. Initial archive: [memory-2026-11-28-planning.md](snapshots/memory-2026-11-28-planning.md).
- 2026-11-28: User explicitly authorized NVIDIA migration. Replaced ChatOpenAI with shared ChatNVIDIA, added LangChain agent factory and an explicit synthetic connection/tool check, updated local model configuration, dependencies, tests and README. Initial tests exposed startup discovery for the unknown-to-package model; fixed by registering its documented hosted endpoint locally. Live text and one-tool agent checks passed after sandbox network escalation. Business phases remain NOT_STARTED. Evidence: [migration report](phase_reports/nvidia-client-migration.md). Archive: [NVIDIA migration snapshot](snapshots/memory-2026-11-28-nvidia-migration.md).
- 2026-11-28: Added redis-py 6.4 async dependency, shared Redis client to lifespan-managed `Clients`, FastAPI Redis dependency, and Redis readiness check. Both local Redis containers returned PONG inside Docker; neither publishes port 6379 to the host, so application-level Redis connection test is blocked. Verified PostgreSQL 19.0 with supplied credentials; only non-template DB is `postgres`, with existing `public.test`; configured `agentic_health` DB is absent. No database changes. Final verification: 9 pytest tests passed, Ruff passed, and `pip check` passed. No business phase advanced. Archive: [Redis/PostgreSQL snapshot](snapshots/memory-2026-11-28-redis-postgres.md); Docker port exposure is the remaining setup requirement.
- 2026-11-28: Completed Phase 0 only. Defined local fictional-data assumptions, domain vocabulary, actor boundaries, error/status conventions, and adapter interfaces; reviewed current MetaboNet/Jaeb access pages and recorded unavailable sample/dictionary as a scoped forecasting blocker. Live Uvicorn checks passed for docs, OpenAPI, health/readiness, metrics, request ID behavior, and generic 404; dependencies reported disabled. Added settings-isolation regression test. Final gates: 10 pytest passed, Ruff passed, pip check passed. Phase 1 remains unimplemented. Report: [Phase 0](phase_reports/phase-00.md); archive: [Phase 0 snapshot](snapshots/memory-2026-11-28-phase-00.md).
- 2026-11-28: Implemented Phase 1 at user's revised scope: no authentication or consent API/table; local-only patient/episode APIs and transactional write audit. Created the dedicated `agentic_health` database, applied Alembic revision `faa8c008cbcf`, verified actual HTTP create/read/list/conflict/validation behavior, directly confirmed audit rows, restarted Uvicorn and read records back. Final gates: 10 pytest passed, Ruff and formatting passed, pip check clean, Alembic current/check clean. Report: [Phase 1](phase_reports/phase-01.md); archive: [Phase 1 snapshot](snapshots/memory-2026-11-28-phase-01.md). No Phase 2 work started.
- 2026-11-28: Per the user's follow-up, implemented observation ingestion as Phase 2 (pulled forward from the original Phase 4), with patient/source-scoped event-ID deduplication. Migrations `faa345f9acc4` and `d881780fb1f5`; real HTTP acceptance paths verified against PostgreSQL, including cross-episode replay, changed-payload conflict, unknown episode, validation failures, and chronological listing; direct DB reads confirmed rows/audit. Regression suite 12 passed; Ruff, formatting, pip check, and Alembic check passed. Uvicorn stopped after test. The original Phase 2 care-plan workflow and broader Phase 4 timeline are still open. Report: [Phase 2](phase_reports/phase-02.md); archive: [Phase 2 snapshot](snapshots/memory-2026-11-28-phase-02.md).
- 2026-11-28: Re-read the full updated project idea and corrected the implementation flow to match the product journey. Phase 3 is clinician-entered plan draft/approval/versioning; Phase 4 OCR creates an unapproved draft from a prescription; Phase 5 completes data ingestion/reports/timeline. Remaining phases cover Neo4j, durable workflow, forecasts, agents, coordination, integration, and Docker. Phase 3 details are captured above; no code started. Original development_plan.md numbering remains historical and must be reconciled. Snapshot: [revised flow](snapshots/memory-2026-11-28-revised-flow.md).
- 2026-11-28: Implemented Phase 3 clinician-entered care plans: versioned PostgreSQL plans, structured draft content, edit/create-version/approve/history/active APIs, optimistic version conflict handling, and safe audit events. Applied `65f0c39c00e9`; live HTTP scenarios passed against PostgreSQL, with v1/v2 and five audit rows confirmed after Uvicorn restart. 15 tests passed; Ruff, formatting, pip check, Alembic current/check passed. Uvicorn stopped. Phase 4 extraction is synchronous; asynchronous jobs/retries remain in Phase 7. Report: [Phase 3](phase_reports/phase-03.md); new phase snapshot follows.

- 2026-11-29: User selected Gemini 3.5 Flash-Lite to replace NVIDIA and authorized completion/testing of Phase 4. Replaced shared provider client/types/dependency/config, added a synthetic Gemini text/tool check, and adapted multimodal extraction to locally validated Pydantic JSON after Gemini rejected the large constrained schema. Phase 4 upload now validates files, persists source metadata and bytes, requires quote/page evidence for populated fields, and creates only an unapproved Phase 3 draft. Real synthetic Gemini connection and PDF API flow passed against PostgreSQL; source retrieval and draft readback passed. 22 tests, Ruff, formatting, pip check, Alembic current/check passed. Phase 4 report: [phase-04.md](phase_reports/phase-04.md). Durable extraction jobs and the broader fixture accuracy matrix remain explicit limits; do not claim clinical validation.
- 2026-11-29: Implemented and verified Phase 5 against local PostgreSQL using synthetic data. Added source quality/device metadata, event offset and precision persistence, synchronous ingestion receipts, patient reports, merged timeline, coverage counts, and auditable corrections. Repeated ingestion is idempotent and changed event payloads conflict. Date-only reports remain date-only; no unit normalization was guessed because the dataset sample/dictionary is still unavailable. Applied migrations `91bc8e72a40d` and `a3f18e6b0c92`. Live HTTP end-to-end checks passed; 25 tests, Ruff, format, pip, and Alembic checks passed. Report: [Phase 5](phase_reports/phase-05.md); archive: [Phase 5 snapshot](snapshots/memory-2026-11-29-phase-05.md).
- 2026-11-29: User supplied local Neo4j endpoint/credentials and authorized Phase 6 implementation. Configured ignored `.env` without exposing credentials. Added transactional graph outbox events to patient/episode/plan/prescription/observation/report/correction writes; Neo4j ID constraints and idempotent projection; claim leases, bounded retry/dead-letter states; project-scoped rebuild; and the PostgreSQL-backed deterministic twin endpoint. Neo4j holds relationships, compact aggregates, and bounded references; source details stay in PostgreSQL. Live HTTP and real database checks passed for stale-to-current state, summaries, graph links, failure/retry, unknown episode, and two rebuilds. Migrations `ce712a90b4f1`, `d5a2b7190e64`, `e5c041b27d93`; head `e5c041b27d93`. 27 tests, Ruff, format, pip, and Alembic checks passed. Report: [Phase 6](phase_reports/phase-06.md); snapshot: [Phase 6 snapshot](snapshots/memory-2026-11-29-phase-06.md). Projector is manual until Phase 7's worker.
- 2026-11-29: Reviewed the updated `project_idea.md`, which adds source-grounded patient timeline Q&A and clinician evidence packs. Revised the future roadmap: Phase 8 is a dedicated RAG foundation after Phase 7 durable cases/workers and before modeling/agents. Phases 9–11 cover dataset/baselines and both quantitative models, so Phase 12 agents can use RAG and forecast outputs. Neo4j scopes relationships and temporal/version context; PostgreSQL remains authoritative for source records and exact measurements. Deterministic graph/SQL retrieval is the baseline; semantic/vector search is conditional on measured narrative-retrieval benefit. Added source attribution, historical “known by” cutoffs, missing/conflicting-evidence behavior, isolation/injection tests, and no-action guardrails. Renumbered later phases through final Docker packaging at Phase 15. Planning/docs only; no feature code implemented or tested. See [development plan](development_plan.md) and [RAG roadmap snapshot](snapshots/memory-2026-11-29-rag-roadmap.md).

- 2026-11-29: Revised the roadmap after the clinician-search discussion and current research. Phase 8 now includes population-level patient/episode discovery using lexical name/ID search plus narrative semantic search, structured PostgreSQL filters, Neo4j graph traversal, Neo4j vector/full-text indexes, generated but source-validated summaries at meaningful episode events, stale-index refresh, time-aware evidence packs, and retrieval evaluation. Phase 9 explicitly adds clinician dashboard integration because no dashboard UI is currently verified. Later research/model/agent/integration/readiness/container phases shift to 10?16. Names and identifiers stay out of embeddings; real cross-patient use remains blocked until access and consent scope is revisited. No feature code changed. Research basis: [Neo4j hybrid search](https://neo4j.com/developer/genai-ecosystem/hybrid-search/), [PostgreSQL full-text search](https://www.postgresql.org/docs/current/textsearch.html), [FHIR Patient search](https://hl7.org/fhir/R4/patient.html). Updated [development plan](development_plan.md); archive: [hybrid RAG roadmap snapshot](snapshots/memory-2026-11-29-hybrid-rag-roadmap.md).

- 2026-11-29: Clarified that reminders must be generated automatically from clinician-approved prescription/plan schedules. Reopened Phase 7 because current API requires manual reminder scheduling. The Phase 7 extension now requires explicit schedule fields, no guessing from ambiguous prescription text, idempotent recurring occurrence generation, effective-version handling, timezone/DST behavior, and live API/worker tests. Phase 8 remains hybrid patient/episode search with Neo4j vector/full-text retrieval and source-grounded summaries; Phase 9 adds dashboard integration, shifting later phases through 16. No implementation started for this extension or the revised roadmap.


Phase 7 extension verified 2026-11-30: explicit daily/weekly schedules, automatic activation on approval, bounded idempotent expansion, timezone/DST and quiet hours, local simulator delivery, and persisted acknowledgment. 32 tests passed; Ruff, formatting, pip and Alembic checks passed. Gemini upload unavailable during the run. See [current memory](../memory.md) and [Phase 7 report](../phase_reports/phase-07.md).

Gemini follow-up on 2026-11-30: text-only model request and LangChain tool-agent request passed. PDF handling tests prove original PDF bytes are not sent; local text extraction or per-page PNG rendering is used. A scanned-page detection bug was corrected. Total suite now 34 passed. Details: [Phase 4 report](../phase_reports/phase-04.md).
