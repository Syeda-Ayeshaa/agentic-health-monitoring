# Project tracker

Updated: 2026-12-04 (Asia/Calcutta). Source: current working tree, including the cleanup and verification below.

This is the **only current roadmap, progress ledger, blocker list, and resumption file**.
Read [project_idea.md](project_idea.md) for product requirements, [research_notes.md](research_notes.md)
for dated research, and [phase_reports/](phase_reports/) for historical verification evidence.
Reports describe their dated scope; their old phase numbers, next steps, database heads, and
test counts do not override this tracker. Git history replaces duplicate memory snapshots.

## How much is done

Phases 0–8, 10, and 12–15 are verified for the local demo. Phase 11 serving and full API startup are verified with the local model bundle. A fresh TimesFM download remains open.

| Phase | Deliverable | Status | Evidence and remaining boundary |
|---|---|---|---|
| 0 | Baseline, contracts, data feasibility | VERIFIED | [Report](phase_reports/phase-00.md). Dataset access was documented as unavailable, not completed. |
| 1 | Patients, episodes, write audit | VERIFIED | [Report](phase_reports/phase-01.md). No authentication/consent by user direction. |
| 2 | Observation ingestion foundation | VERIFIED | [Report](phase_reports/phase-02.md). Patient/source/event deduplication; extended in Phase 5. |
| 3 | Care-plan draft, approval, versions | VERIFIED | [Report](phase_reports/phase-03.md). Approver is a supplied demo reference. |
| 4 | Prescription extraction into a draft | VERIFIED | [Report](phase_reports/phase-04.md). Synthetic provider smoke flow; synchronous extraction and broader accuracy checks remain open. |
| 5 | Reports, observations, timeline, corrections | VERIFIED | [Report](phase_reports/phase-05.md). Raw units retained; coverage counts are not completeness estimates. |
| 6 | Graph projection and deterministic twin | VERIFIED | [Report](phase_reports/phase-06.md). Current aggregates and sampled evidence, not historical assessment reconstruction or treatment comparison. |
| 7 | Durable cases, waits, recurring reminders | VERIFIED | [Report](phase_reports/phase-07.md). Explicit approved schedules activate automatically; delivery is simulated. No extraction job handler. |
| 8 | Hybrid discovery, evidence packs, Q&A | VERIFIED | [Report](phase_reports/phase-08.md). Typed filters, decisions/metadata, four-query fictional relevance check, image HTTP flow and local recovery/restart checks pass. Small fixture only; no clinical or scale claim. |
| 9 | Clinician chat/dashboard | IN_PROGRESS | Authenticated chat API and shared data agent implemented and verified. Next, build the chat UI and evidence cards. |
| 10 | Data preparation and model comparison | VERIFIED | Prepared cohorts, participant splits and matched offline comparisons. |
| 11 | Model exports and FastAPI inference | IN_PROGRESS | Full API startup, separate worker and real inference verified in Phase 15. A fresh TimesFM download remains open. |
| 12 | Longitudinal monitoring and replay | VERIFIED | Personal bands, trends, persistence signals, cutoffs/versions, late-data/corrections and policy-routed `evidence_review` cases verified on local PostgreSQL; clinical alert validation remains open. |
| 13 | Investigator and Patient Follow-up Agent | VERIFIED | Split read-only tools (RAG/PG/Graph/Twin/ML/Brief), inline `[uuid]` citation guards, `case_investigations` table (`c2d4e6f8a0b1`), `WorkflowCase` trigger/resume wiring, `investigate_episode` orchestrator tool wrapper, and `/cases/{id}/{investigations,evidence,questions,review-summary}` verified. Full suite **73/73 passed** (`RUN_INTEGRATION_TESTS=1`) and `scripts.check_llm` passed on `gemini-3.5-flash-lite`. |
| 14 | Medication reminders, course review and episode closure | VERIFIED | [Phase 14 report](phase_reports/phase-14.md). Simulated reminders are available through an opt-in feed. Approved finite courses open clinician review cases. Episode and case completion are audited. |
| 15 | Integrated acceptance and operations | VERIFIED | Full fictional HTTP journey with live Gemini, separate workers and real model artifacts. Local monitoring, alert receiver, outage and restart checks passed. |
| 16 | Docker and clean-machine verification | IN_PROGRESS | The API-only image and Compose service work with existing databases. Workers and a full clean setup remain separate. |

`VERIFIED` above preserves the limited historical acceptance claim; it does not assert
that all original aspirations were implemented or that live services were retested today.
`BLOCKED` is used when a phase is attempted and cannot proceed; a prerequisite blocker is
listed explicitly even when its phase remains `NOT_STARTED`.

## Code map and actual behavior

| Files | Responsibility |
|---|---|
| [main.py](../app/main.py), [settings.py](../app/settings.py) | FastAPI factory, lifespan, configuration, metrics and error registration. |
| [api/v1/](../app/api/v1/), [dependencies.py](../app/api/dependencies.py) | Versioned routes; shared client injection and request-scoped SQL sessions. |
| [clients/](../app/clients/) | SQLAlchemy/asyncpg, Neo4j, optional Redis, Gemini, local FastEmbed, PostgreSQL LangGraph saver. |
| [entities.py](../app/models/entities.py), [migrations/](../migrations/versions/) | PostgreSQL records and 15 linear migrations. Repository/live head: `c2d4e6f8a0b1`. |
| [care_plans.py](../app/services/care_plans.py), [prescriptions.py](../app/services/prescriptions.py) | Locked approval/version transactions, audit/outbox, bounded file intake, JSON validation and draft creation. |
| [observations.py](../app/services/observations.py) | Atomic batches/replay receipts, reports, corrections, timeline and counts. |
| [graph_projection.py](../app/services/graph_projection.py) | At-least-once outbox projection, retries, project-scoped rebuild, PostgreSQL-derived twin. |
| [reminder_schedules.py](../app/services/reminder_schedules.py), [reminder_time.py](../app/services/reminder_time.py) | Explicit daily/weekly schedules, 14-day expansion, 7-day refresh, DST and quiet hours. |
| [workflows.py](../app/services/workflows.py), [workflow_graph.py](../app/services/workflow_graph.py) | Leased jobs/heartbeats/retry, one patient-reply interrupt, clinician decisions, simulated delivery and acknowledgments. |
| [rag.py](../app/services/rag.py), [rag schemas](../app/models/rag.py) | Name matching plus Neo4j vector/full-text rank fusion, deterministic summaries, evidence packs, lexical Q&A, pre-visit briefs. |
| [agents/](../app/services/agents/), [ml_models/](../app/services/ml_models/) | Shared LangChain factory/extraction prompt; ML package is a placeholder. |
| [scripts/](../scripts/), [tests/](../tests/), [observability/](../observability/) | Explicit provider probe, projector, worker; unit and opt-in live integration tests; scrape/datasource configuration only. |

PostgreSQL owns source facts and transactions. Domain writes enqueue graph work in the same
transaction; the separate worker refreshes Neo4j and embeddings. Neo4j is rebuildable.
Redis exists as an optional client but is not the job queue. The twin reads SQL facts and
shows graph freshness. Search requires Neo4j and embeddings. FastEmbed loads lazily on CPU
using MiniLM, 384 dimensions; initial model acquisition may require network access.

Gemini is configured as `gemini-3.5-flash-lite` through `ChatGoogleGenerativeAI`; the key
comes from ignored local configuration. No hosted model request runs at API startup.
PDFs are parsed locally: page text or individual scanned-page PNGs go to the provider.
Extraction checks the presence of quote/page anchors, not whether every quote is truly in
the document. Only clinician approval activates a plan. Reminders never infer clock times
from free text, and acknowledgments remain patient reports, not device delivery proof.

RAG summaries are source-derived strings, not GenAI-authored clinical narratives.
Episode Q&A ranks eligible SQL evidence with lexical/synonym overlap and abstains without
matching citations; it is not a clinical reasoning agent. Summaries use the same cutoff-aware
SQL evidence. Historical case states are explicitly unavailable, rather than inferred from
current state. The current evidence-pack
sources cover plans, observations, and patient reports, not the complete future case,
reply, decision, prescription and forecast evidence model.

## Cleanup and verification on 2026-12-02

The requested ponytail cleanup is implemented without replacing the API/service/client
architecture. Source facts and audit history remain in PostgreSQL; graph records remain derived.

- Prescription conversion validates `CarePlanContent` before persistence, accepts the bounded
  unresolved fields produced by full-sized extractions, and preserves the original extraction.
  PDF handles close explicitly. The unreachable normalization branch is removed.
- Historical evidence reconstructs observations before later corrections, then applies occurrence
  cutoffs. Superseded plan versions are selected as they were known/effective. Date-only reports
  retain their date. Summaries/answers do not fall back to later indexed facts. Historical case
  state is omitted with a warning until a real transition history is implemented.
- Graph episode replacements and summary switches are atomic. Writes use batched Cypher;
  replies/decisions are fetched together. A PostgreSQL maintenance lock serializes outbox draining
  with rebuilds. Rebuild acknowledges only events captured before it starts and removes stale
  project summary nodes. New events remain pending. Failed projections use scheduled backoff.
- Workflow completion/failure/heartbeat verify the worker and attempt. Heartbeat loss cancels
  in-flight work. Worker-driven case/reminder transitions enqueue graph updates. Clinician decision
  IDs are assigned before outbox serialization. Simulated delivery and acknowledgment stay idempotent.
- Ingestion prefetches existing observation IDs once and rejects precision-changing replays.
  Care-plan listing uses bounded queries; plan/reminder lists accept `limit`/`offset`. Evidence
  returns at most 500 records per type with truncation warnings; patient summaries cap episodes.
  Identity candidate retrieval is bounded and reports truncation. This is a prefilter, not a claim
  of exhaustive fuzzy matching or general de-identification.
- Index/constraint setup runs at startup, outside requests and idle worker polling. Summary IDs
  include source IDs, model, dimensions and summary version; unchanged vectors are reused.
  Patient-wide summary refreshes serialize. Search validates source eligibility and regenerates
  returned claims from SQL instead of trusting graph prose. Index and returned-summary times are separate.
- Removed unused shared HTTP plumbing/dependency getters, ignored LLM temperature/top-p options,
  trivial wrappers and duplicated DST resolution. Fixed report-offset and SQL date annotations.
  Shared observation statistics serve graph/twin reads. Redis remains configured through `.env`.
- `uv.lock` replaces the obsolete editable Git environment snapshot. README uses locked `uv` setup
  and documents the Windows SQLAlchemy fallback, migration order and opt-in service tests.

| Check | Result |
|---|---|
| Environment | `uv` project `.venv`, Python 3.13.5, `uv sync --locked --extra dev` completed. |
| Regression suite | **58 passed** with `RUN_INTEGRATION_TESTS=1` and cached local embeddings (62.59 seconds). Includes 17 isolated live integration tests; no skips or warnings. |
| Lint/format | Ruff checks and formatting pass; no suppression of the reported code issues. |
| Migrations | `alembic upgrade head` applied retry-backoff migration `e9a1b3c5d7f0`; `alembic check` reports no schema drift. |
| SQL isolation | Live tests create/drop unique `cleanup_test_*` schemas; development source records are preserved. |
| Recovery/concurrency | Stale claims, concurrent claims/summary refresh, graph rollback, summary rollback, retry delay and rebuild event capture have regression checks. |
| HTTP/services | A real Uvicorn socket on localhost returned 200 for readiness, summary refresh, semantic search, cited Q&A and twin; PostgreSQL, Neo4j and Redis reported `ok`, twin graph `current`. Temporary server stopped afterwards. |
| Embeddings/checkpointer | Real cached MiniLM 384-dimensional inference and PostgreSQL checkpoint start/persist/cleanup exercised through the API integration test. |
| Prescription provider | Deterministic synthetic provider used for upload-to-persisted-draft regression; no new hosted Gemini or clinical extraction accuracy evaluation claimed. |
| Performance | Query-count regressions prove one observation-prefetch lookup per batch and three fixed queries for paginated latest-plan listing. No load/latency improvement claim from a smoke run. |

Windows application-control restrictions required `DISABLE_SQLALCHEMY_CEXT=1` for these
commands. One earlier PDF import failure passed on retry; the final suite exercises valid,
scanned and corrupt PDFs. This is local verification, not a clean-machine or release gate.

## Phase 8 acceptance on 2026-12-02

- Rerunnable `python -m scripts.seed_playground` adds three fictional patients/episodes
  with six glucose observations each; replay preserves IDs. Neo4j projected 3, failed 0.
- Search accepts explicit observation type/unit/inclusive value bounds, `occurred_from`,
  `as_of`, and `known_by`. Rejects reversed/nonfinite bounds and naive timestamps.
  Structured discovery scans at most 500 SQL episodes and reports truncation. Evidence
  packs retain their 500/type bound. Lower time bounds exclude unknown occurrence times.
  Date-only/unknown occurrence records remain labeled in the evidence pack.
- Narrative acceptance requires at least one eligible source token (with the existing
  tinnitus/ringing mapping); fuzzy names retain the frozen 0.82 ratio. Multiple returned
  patients trigger explicit selection. Rank scores are not probabilities or confidence.
  Typed filters are the intent contract; arbitrary natural language is not parsed into SQL.
- Result metadata includes index current/stale/missing, window endpoints, source counts,
  unknown-time counts, same-time/type/unit differing-value groups and coverage warnings.
  These disagreement groups are descriptive, not clinical conflict resolution.
- Frozen miniature fixture: two patients, three episodes, four positive queries (including
  tinnitus paraphrase), ambiguous names, nonsense negative and unsupported-answer negative.
  Recall@10 patient/episode 1.0, episode MRR 1.0, source-ID correctness 1.0; lexical
  substring baseline recall 0.75. No unsupported answer on the one negative. Maximum warm
  query latency 0.273 seconds, sequential Windows/Python 3.13 CPU MiniLM384/local services.
  This is a regression benchmark, not an independent statistical relevance evaluation.
- Final image-based suite: **61 passed, 3 PDF tests deselected** in 33.52 seconds; later
  metadata checks rerun separately. PNG upload persists a valid draft with a synthetic
  provider, then search/evidence/brief/Q&A and persistent checkpoint/twin checks pass.
- Recovery checks cover refused real graph connection, embedding failure then refresh,
  graph/summary rollback, stale/deleted/foreign-source index data, injection-bearing source
  text, and pending projection visible to a separate interpreter before worker recovery.
- `python -m scripts.check_phase8` starts a real localhost socket, verifies structured
  search/evidence/brief/cited answer, stops the API and repeats after restart. Both pass.
  The temporary API is stopped afterwards. Re-run after the playground seed/projection.
- SQLAlchemy 2.1.9 was rebuilt without native extensions under Windows application control.
  PDF verification remains deferred by user direction; no PDF support removal or fake pass.

## Phase 12 acceptance on 2026-12-04

- `app/services/forecast.py` connects ingestion and corrections to personal baseline/MAD bands, Kalman-style trends, `observed_departure`, `predicted_continuation`, `target_times`/`target_dates`, `evidence_cutoff`, and model versions.
- `_maybe_route_review_case` routes departures to durable `evidence_review` `WorkflowCase` + `case.start` `WorkflowJob` only when an active `approved` `CarePlanVersion` exists, deduplicating open review cases per episode.
- `ruff check app tests scripts` passed. `pytest` (with `RUN_INTEGRATION_TESTS=1`, `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`, `DISABLE_SQLALCHEMY_CEXT=1`) passed **19/19** across `test_twin.py`, `test_twin_monitoring.py`, `test_observations.py`, `test_care_plans.py`, `test_phase8_filters.py`, and `test_rag.py`, including end-to-end PostgreSQL `cleanup_test_*` schema verification of replay, duplicate batches, late data, artifact corrections, and case routing.
- Phase 15 verified live `replay_twin.py`, the separate forecast worker, Neo4j projection, and full app startup.

## Next implementation

Resume Phase 9 with the clinician chat UI. Connect the authenticated assistant,
display its structured evidence cards, and restore saved chats. Follow with
Phase 16 clean-machine and deployment verification.

## Carryover work outside Phase 8

- **Prescription reliability:** async extraction was deferred to Phase 7 in old docs but never implemented. The job-type constraint/dispatcher supports case and reminder jobs only. Add durable document extraction/status/retries as an explicit follow-up before claiming resilient intake. Test blurred/conflicting/incomplete/multipage/injection fixtures and quote/page validity; one synthetic smoke flow is not an accuracy evaluation.
- **Treatment interpretation:** the twin reports counts/ranges/means, not before/during/after comparisons tied to reported start, overlapping changes or preserved assessment snapshots. Implement descriptive windows and retained assessment provenance with the Phase 13/15 evidence work. Never infer causation.
- **Workflow completeness:** one patient reply followed by clinician review is implemented. Adaptive multi-turn questions, unanswered/opt-out policies, deadlines/escalation and real notification delivery are not. Allocate these to Phase 13/14 with explicit policy inputs.
- **Projection lifecycle:** worker-driven waiting/sent/failure transitions now enqueue graph changes. Broader real-outage/restart acceptance remains in Phase 8/15.

## Standing constraints and blockers

- Keep Python/FastAPI, PostgreSQL, Neo4j, LangChain/LangGraph, and the two selected quantitative models. Keep application entry/configuration inside `app/`; reuse lifespan clients and the shared agent factory. Preserve typed API errors, request IDs, safe JSON logs and bounded metrics.
- Localhost and fictional records only. Clinician chat now uses bearer credentials and explicit patient grants. Integration with the host application's identity, consent, and audit policies remains a deployment task.
- Exact dataset release/provenance, harmonized units/missingness semantics, license manifest, full-cohort eligible weeks, cross-study participant overlap and promotion thresholds remain unresolved. Local datasets are now present in ignored `data/`; no trained model artifact exists. Do not guess unit conversions or accept access terms on the user's behalf.
- Existing telehealth, device, notification, appointment and lab contracts/sandboxes have not been supplied. Simulated delivery does not prove a connector works. Clinical review/urgency rules and question/action templates need an owner.
- Preserve measured/reported/approved/predicted facts, event vs arrival time, original offset/precision, correction history and evidence cutoffs. Missing evidence is unknown. Only clinician approval activates plans; booking changes need patient confirmation and must preserve the old booking until replacement is confirmed.
- Redis is optional application infrastructure, not the workflow queue. Local `.env` uses the verified host binding `redis://localhost:32768/0`; `.env.example` keeps the standard port.
- Do not start a server merely to report status. Future phase acceptance requires actual HTTP, database/worker effects, relevant restart/failure tests and regression checks. Docker stays last.

## Update rules

Update this file's ledger, next actions, blockers and dated check results in place. Add
sanitized verification detail to the relevant phase report, then link it here. Do not create
another memory file, parallel checklist or status snapshot. A phase advances only after
its stated gates pass; unavailable services or evidence remain explicit limitations.
Product requirement changes go in `project_idea.md`; research stays dated and sourced.
Git retains previous plans, provider choices and deleted snapshots.

## Milestones

- 2026-11-28: baseline through patient/episode, observation foundation and care-plan approval/versioning verified locally; Redis client added. NVIDIA migration evidence is retained as historical only.
- 2026-11-29: Gemini replaced NVIDIA; prescription draft intake, extended timeline and graph twin verified. Durable case/worker foundation and revised RAG/dashboard roadmap followed.
- 2026-11-30: approval-driven recurring reminders verified through clinician-entered plans; notifications simulated. Provider text/tool retest and PDF payload regression recorded. Phase 8 core live retrieval flow recorded; full evaluation remained open.
- 2026-12-02: consolidated competing documentation into this tracker; then restored the locked uv environment, verified/seeding the local services, and implemented the requested code cleanup with 58 passing regressions and real socket HTTP checks. No feature phase advanced; Phase 8 acceptance still remains.
- 2026-12-04: verified Phase 12 longitudinal monitoring, overnight glucose aggregation, late-data/correction handling, and policy-routed `evidence_review` case creation (19 passed with isolated PostgreSQL integration test, ruff clean). Ready for Phase 13.
- 2026-12-04: implemented and verified Phase 13 Episode Evidence Investigator, 6 split read-only tools + `investigate_episode` orchestrator tool, inline citation guards, reply structuring, `case_investigations` migration (`c2d4e6f8a0b1`), and case review APIs (23 passed, ruff clean).

## Remaining phase contracts

These are future implementation and acceptance requirements, not existing endpoints.
All business routes use `/api/v1`; refine schemas before implementation.

## Phase 9 — Clinician chat and dashboard integration

The backend now exposes authenticated chat, saved transcripts, source records,
and on-demand forecast queueing. The main agent and scoped Investigator share a
Data Agent with a live PostgreSQL schema, validated read queries and bounded
episode graph reads. Clinical resources with expired grants are hidden from chat
history. The legacy development endpoints are excluded in production mode.

The integration checks use two fictional doctors with disjoint patient grants.
They cover scoped SQL, unsafe query rejection, graph links intersected with SQL
permissions, chat replay and revocation, and queued forecasts. The API was also
tested against the actual forecast runtime, including denial of the resulting
record to the other doctor.

Live Gemini checks returned cited results for assigned patients, active episodes
with measurement filters, patient text on a specified date, missing measurement
counts, stored forecast history, and a delegated comparison of a reading with a
prediction.

**Goal:** let the clinician ask questions in one chat, discover authorized
patients or episodes, read the cited timeline and forecasts, and reopen prior
chats with their original evidence cards.

**Implement:** first inspect whether a frontend exists and its integration contract. If none exists in this repository, add a small local clinician dashboard as a separate frontend module or record the required source/repository as a blocker rather than claiming API output is a dynamic dashboard. Add search state, candidate result cards with match rationale and timestamps, ambiguity selection, episode context panel, source-linked timeline/evidence view, loading/empty/error/stale-index states, and refresh after new events. Avoid presenting generated summaries as original source records. Keep the selected patient/episode visible so the clinician can verify context.

**Actual gate:** browser/API end-to-end tests with fictional data: search by exact name, a symptom paraphrase, and combined time/measurement criteria; verify results contain the correct patient/episode, select a result, load its source-linked timeline, and see updates after a new report or observation. Test ambiguous names, no results, stale projection, API outage, keyboard/accessibility basics, and ensure changing selection cannot retain the prior patient's evidence in the view.

**Exit:** the clinician can discover and select the right fictional patient/episode and see the matching evidence in the UI; API and dashboard selection remain scoped, source-linked, and visibly fresh/stale. This is a local demonstration, not a clinical deployment.

## Phase 10 - Research data and model comparison

Completed exploration, preparation and participant-independent model comparison. See [data exploration](data_exploration.md) and [model selection](final_model_selection.md).

## Phase 11 - Model exports and FastAPI inference

The independent worker, durable jobs and Digital Twin endpoints are implemented. A socket HTTP replay on real PostgreSQL verified all six signals, duplicate ingestion, episode isolation and parity for 12 outputs. The local Windows app-control policy blocked a native dependency in full app startup. A focused ASGI server exercised the real routers with the PostgreSQL dependency and graph integration disabled. The pinned TimesFM download path is implemented and the cached checkpoint was exercised. A fresh checkpoint download remains to be verified. See [setup and verification](phase_reports/phase-11.md).

## Phase 12 - Longitudinal monitoring and replay

1. Connect ingestion and replay to the episode twin. Maintain personal reference bands, measured trends and persistence signals with source references.
2. Record evidence cutoffs and model versions. Verify gaps, duplicate readings, late data and corrections.
3. Route review candidates through approved policies and durable cases. Clinical alert validation remains open.

The redefined scope uses overnight glucose profiles. Short-horizon CGM and weekly CatBoost TIR belong to the earlier plan.

## Phase 13 — Evidence Investigator and Patient Follow-up Agent

**Implement:** the first two LLM-assisted roles on the durable case. Investigator retrieves authorized source-linked evidence and proposes one useful missing fact. Follow-up selects an approved question, records original replies, and produces typed interpretations with uncertainty. Reuse deterministic action guards, turn limits, retry/cost budgets, template policies, and human review. Store prompt/model versions, evidence IDs, reasons, and execution metadata in an access-controlled decision record; operational logs exclude patient text. Do not store hidden model reasoning.

**Planned APIs:** `POST /cases/{id}/investigations`; `GET /cases/{id}/evidence`; `GET /cases/{id}/questions`; reply and clinician-decision APIs from Phase 7; `GET /cases/{id}/review-summary`.

**Actual gate:** run Meera's missing-start/pharmacy-delay/symptom example through real HTTP and persisted workers. Use a labeled scenario set for missing facts, conflicting replies, injection, unrelated instructions, malformed outputs, unavailable model, repeated unanswered questions, and a newly superseded plan. Repeat stochastic evaluations; record unsupported assertion rate, evidence-reference correctness, valid next-action rate, and forbidden-action attempts. Run real provider tests with fictional content in addition to deterministic adapter tests.

**Exit:** clinician summary distinguishes observations, patient words, and interpretations; unsupported claims cannot activate actions; urgent-symptom handling follows the configured clinician policy. No medical thresholds are invented by the agents.

## Phase 14 - Medication reminders, course review and episode closure

See the [Phase 14 report](phase_reports/phase-14.md) for the endpoint contract and integration evidence.

### Separate workstream - Main Orchestrator

`POST /api/v1/assistant/query` authenticates a clinician with a bearer token and
accepts a question, optional episode, and optional session ID. Reuse the returned
session ID for follow-ups. The main agent delegates structured queries to the
Data Agent and deeper episode analysis to the Investigator. Both use the same
clinician-scoped read layer. The API stores rendered evidence blocks and
validates proposed citations against actual tool results.

Integration tests exercised FastAPI, scripted model tool calls, rejected citations, and conversation memory across reopened PostgreSQL checkpointer connections. Phase 15 verified a live Gemini answer with citations. The clinician reference is a local demo field. Appointment and lab integrations depend on a real provider contract or sandbox.

## Phase 15 — Integrated episode acceptance and operational readiness

**Implemented:** Forecast assessments and case summaries expose the source, model version, evidence cutoff, computation time and originating request ID. The worker can switch between trusted model bundles and reports unavailable model roles independently. The outcome route matches later eligible readings without rewriting the original assessment. The signal evaluation route reports bounded coverage, absolute error and mean bias by model version. Treatment start corrections preserve both reports and reflect what was known at the requested cutoff.

**Operations:** The local stack under `observability/` scrapes HTTP and queue metrics, provisions a Grafana dashboard, ships application JSON logs through Alloy to Loki, and routes test alerts to a loopback receiver. Audit records stay in PostgreSQL. Access and retention for deployed audit data require the host application's identity and retention policy.

**Acceptance entry point:** `python -m scripts.check_phase15 path/to/fictional-prescription.png` makes real HTTP calls against the API and requires both workers, configured databases, a local model runtime, and Gemini. See the README for startup. The run checks extraction, clinician approval and stale approval, start correction, insufficient history, real TCN inference, late data, investigation, cited assistant output, patient reply, clinician review, reminder delivery, and closure.

**Measured locally:** On the 16 logical CPU Windows host, 120 loopback requests with eight concurrent clients across readiness, the fictional episode twin and step history completed with zero HTTP errors, 86.8 ms median and 233.3 ms p95. The stale approval incremented Prometheus's 409 count and reached Loki through Alloy with a request ID and route template. Grafana loaded the provisioned dashboard. These numbers cover local reads without model calls. Held-out Human Rhythms sleep and TOLIFE SpO₂ replays exercise the separate model worker. Clinician usefulness and clinical validation remain pending.

**Live run:** The fictional episode reached closure using Gemini 3.5 Flash with low reasoning, PostgreSQL, Neo4j, Redis, a real TCN artifact and both standalone workers. The clinician assistant returned an accepted cited answer. The automated case investigation and reply interpretation ran against Gemini, and their citation guards rejected unsupported formatting in this run. The patient's original words remained available for the clinician's decision. The reminder appeared in the subscribed feed and disappeared after unsubscribe.

**Recovery checks:** The local forecast runtime isolated a missing artifact, selected the previous bundle and restored the original version. Restarting the forecast worker cleared 12 due jobs within 26.6 seconds of the backlog check. A refused Neo4j connection left the SQL twin available. A refused PostgreSQL connection produced readiness 503 while liveness stayed 200. An earlier extraction failure with live Gemini returned a safe 503. Prometheus detected the stopped API and Alertmanager delivered the alert to the local receiver. Both scrape targets recovered after the API restarted.

**Regression:** 77 tests passed with local integration tests enabled. Ruff and the migration head check passed.

## Phase 16 — Docker packaging and clean-machine verification

The API-only Compose service was built and run on Docker Desktop against the
existing PostgreSQL, Neo4j, and Redis services. Liveness, readiness, OpenAPI,
metrics, an authenticated record read, and cross-doctor denial passed over HTTP.
The API is published on loopback port 8000.

**Implement last:** pinned, non-root API/worker images; Compose profiles for PostgreSQL, Neo4j, API, worker/scheduler, Prometheus, Grafana, Loki, and Alloy; migrations as a controlled one-shot step; named volumes, private service networks, health checks, restart behavior, secrets injection, backup/restore and startup/shutdown instructions. Optional CPU inference/training profiles keep heavy research dependencies separate. Add an artifact store service only if the chosen adapter needs one. Use compatible explicitly selected service versions, not floating `latest` tags.

**Actual gate:** build from a clean checkout, start via documented commands, migrate once, execute Phase 15 through exposed HTTP endpoints, verify dashboards/logs, restart containers and inspect persistent state. Test secrets exclusion, database ports not publicly exposed by default, graceful drain, backup/restore, projection rebuild, and an application/model rollback. Run the final regression suite against the containerized stack.

**Exit:** another developer can reproduce the demonstration without hidden native dependencies. Distinguish local Compose readiness from production hosting, compliance, and clinical release.


## Error and asynchronous API contracts

Preserve the existing `error.code`, safe `message`, `details`, and `request_id` envelope.
Introduce feature-specific errors with their OpenAPI/tests, rather than treating proposed
authentication, consent, booking or model codes as implemented. Long operations should
return 202 with a stable status resource and bounded retry/review states. Insufficient
forecast evidence should return explicit abstention/unavailable reasons and coverage,
not invented estimates or an ordinary missing-history 422.
