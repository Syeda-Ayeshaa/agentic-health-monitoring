# Project tracker

Updated: 2026-12-02 (Asia/Calcutta). Source: current working tree, including the cleanup and verification below.

This is the **only current roadmap, progress ledger, blocker list, and resumption file**.
Read [project_idea.md](project_idea.md) for product requirements, [research_notes.md](research_notes.md)
for dated research, and [phase_reports/](phase_reports/) for historical verification evidence.
Reports describe their dated scope; their old phase numbers, next steps, database heads, and
test counts do not override this tracker. Git history replaces duplicate memory snapshots.

## How much is done

**9 of 17 phases have verification for the localhost fictional-data scope;
Phase 10 exploration is in progress; 7 later phases have not started.** That is 53% of phases
verified, not 47% of engineering effort or production readiness. Forecasting, the three
clinical agent roles, the clinician UI, and real integration work are still substantial.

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
| 9 | Clinician search/dashboard | NOT_STARTED | Deferred by user direction until backend data/ML work. No frontend source in this repository. |
| 10 | Research pipeline and forecast baselines | IN_PROGRESS | Local raw Loop and harmonized Parquet files acquired; read-only exploration notebooks underway. Transformations, provenance reconciliation, baseline evaluation and forecast APIs remain. |
| 11 | TCN +30/+60-minute forecasts | NOT_STARTED | Depends on Phase 10; no training/serving code or model artifact. |
| 12 | CatBoost next-week TIR | NOT_STARTED | Depends on Phase 10 and eligible consecutive weeks. |
| 13 | Investigator and Patient Follow-up Agent | NOT_STARTED | Factory and a wait graph exist; these clinical reasoning roles do not. |
| 14 | Coordination and appointment recovery | NOT_STARTED | No booking/lab connector or coordination agent; contracts missing. |
| 15 | Integrated acceptance and operations | NOT_STARTED | Full journey, model lifecycle, monitoring stack and load/recovery evidence pending. |
| 16 | Docker and clean-machine verification | NOT_STARTED | No Dockerfile/Compose; packaging remains last. |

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
| [entities.py](../app/models/entities.py), [migrations/](../migrations/versions/) | PostgreSQL records and 13 linear migrations. Repository/live head: `e9a1b3c5d7f0`; migration and drift check verified. |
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

## Next implementation: Phase 10; Phase 9 deferred

By user direction, finish backend data/ML before the clinician dashboard. Research notebooks
live in `machine-learning/` and use the main `.venv` with the `research` extra.
No cleaning, imputation, split assignment or training is applied by the exploration notebook.
Phase 9 is deferred. The Phase 8
local fictional-data scope is accepted; wider relevance cohorts, sustained load, full service
shutdown/restart and crash-during-work matrices remain Phase 15 operations acceptance.
Historical case reconstruction remains explicitly unavailable. No real clinical deployment,
provider extraction accuracy or clean-machine acceptance is inferred.

Then proceed through the existing phase definitions below:

| Phase | Implementation steps remaining |
|---|---|
| 9 | Build clinician search/results UI; episode evidence/twin/brief views; uncertainty/freshness and source navigation; verify the browser-to-worker flow. |
| 10 | Audit acquired local datasets and their provenance/units/missingness/licenses; define subject/time splits, leakage checks and persistence baselines. |
| 11 | Implement TCN +30/+60-minute forecasts, naive baselines, abstention/coverage, versioned inference and cohort/latency evaluation. Requires Phase 10. |
| 12 | Implement eligible-week features and CatBoost next-week TIR; compare last-week baseline; verify no next-week leakage and serving parity. Requires Phase 10. |
| 13 | Add evidence Investigator and Patient Follow-up roles; typed evidence-linked actions, bounded multi-turn follow-up, policy-driven escalation and clinician review. |
| 14 | Add coordination, lab/appointment adapters, confirmed/idempotent booking recovery, explicit episode completion/outcomes and sandbox verification. Requires connector/policy inputs. |
| 15 | Integrate the whole fictional journey; model promotion/rollback, retained assessment provenance, real observability/alerts and measured load/outage/restart acceptance. |
| 16 | Package pinned API/worker/services with Docker/Compose, secrets/volumes/health checks; prove clean-machine install, backup/restore and rollback. Packaging remains last. |

Existing Phase 8 routes: `POST /api/v1/clinician/search`,
`POST /api/v1/episodes/{episode_id}/search-summary/refresh`,
`GET /api/v1/episodes/{episode_id}/evidence-pack`,
`POST /api/v1/episodes/{episode_id}/questions`, and
`GET /api/v1/episodes/{episode_id}/pre-visit-brief`.
The evidence-pack route is episode-scoped; the old planned `/cases/{id}/evidence-pack`
contract was not implemented.

## Carryover work outside Phase 8

- **Prescription reliability:** async extraction was deferred to Phase 7 in old docs but never implemented. The job-type constraint/dispatcher supports case and reminder jobs only. Add durable document extraction/status/retries as an explicit follow-up before claiming resilient intake. Test blurred/conflicting/incomplete/multipage/injection fixtures and quote/page validity; one synthetic smoke flow is not an accuracy evaluation.
- **Treatment interpretation:** the twin reports counts/ranges/means, not before/during/after comparisons tied to reported start, overlapping changes or preserved assessment snapshots. Implement descriptive windows and retained assessment provenance with the Phase 13/15 evidence work. Never infer causation.
- **Workflow completeness:** one patient reply followed by clinician review is implemented. Adaptive multi-turn questions, unanswered/opt-out policies, deadlines/escalation and real notification delivery are not. Allocate these to Phase 13/14 with explicit policy inputs.
- **Projection lifecycle:** worker-driven waiting/sent/failure transitions now enqueue graph changes. Broader real-outage/restart acceptance remains in Phase 8/15.
- **Episode continuity:** closed status exists in persistence, but no episode-close/outcome API is present. Include explicit completion/outcome transitions in Phase 14/15.

## Standing constraints and blockers

- Keep Python/FastAPI, PostgreSQL, Neo4j, LangChain/LangGraph, and the two selected quantitative models. Keep application entry/configuration inside `app/`; reuse lifespan clients and the shared agent factory. Preserve typed API errors, request IDs, safe JSON logs and bounded metrics.
- Localhost and fictional records only. Authentication/users/tenants/consent APIs were excluded by user direction. Revisit identity, clinician scope, consent and audit before real records or external clinical deployment. Supplied actor references are not authentication.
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

## Remaining phase contracts

These are future implementation and acceptance requirements, not existing endpoints.
All business routes use `/api/v1`; refine schemas before implementation.

## Phase 9 — Clinician search and dynamic dashboard integration

**Goal:** let the clinician use Phase 8 discovery directly in the product UI: enter a natural-language or name/identifier search, inspect ranked patient/episode matches, choose an episode, and have the dashboard load its current twin, timeline, evidence brief, unresolved work, and forecast status.

**Implement:** first inspect whether a frontend exists and its integration contract. If none exists in this repository, add a small local clinician dashboard as a separate frontend module or record the required source/repository as a blocker rather than claiming API output is a dynamic dashboard. Add search state, candidate result cards with match rationale and timestamps, ambiguity selection, episode context panel, source-linked timeline/evidence view, loading/empty/error/stale-index states, and refresh after new events. Avoid presenting generated summaries as original source records. Keep the selected patient/episode visible so the clinician can verify context.

**Actual gate:** browser/API end-to-end tests with fictional data: search by exact name, a symptom paraphrase, and combined time/measurement criteria; verify results contain the correct patient/episode, select a result, load its source-linked timeline, and see updates after a new report or observation. Test ambiguous names, no results, stale projection, API outage, keyboard/accessibility basics, and ensure changing selection cannot retain the prior patient's evidence in the view.

**Exit:** the clinician can discover and select the right fictional patient/episode and see the matching evidence in the UI; API and dashboard selection remain scoped, source-linked, and visibly fresh/stale. This is a local demonstration, not a clinical deployment.

## Phase 10 — Reproducible research pipeline and baseline forecasts

**Implement:** authorized release manifests and checksums, immutable raw data outside Git, schema/unit audit, feature pipeline, patient/study partitions, window eligibility, and small reproducible training/evaluation commands. Add optional research dependencies (`numpy`, `pandas`/`pyarrow`, `scikit-learn`) at this phase, not during planning. Implement latest-value and recent-trend glucose baselines plus last-valid-week TIR baseline. Add a restricted forecast request/retrieval API; clients cannot select arbitrary filesystem model paths.

**Planned APIs:** `POST /episodes/{id}/forecast-jobs`; `GET /forecast-jobs/{id}`; `GET /episodes/{id}/forecasts`. Baseline output explicitly says `baseline`, not `TCN` or `CatBoost`.

**Dataset protocol:** features use only information available at the forecast cutoff. Historical research data may lack arrival timestamps; state that limitation and test simulated delays separately. Namespace subject IDs by study, detect repeated participants where possible, split patients before generating windows, fit transforms only on training data, and avoid windows spanning partitions. For a chronological boundary purge any example whose feature or target interval overlaps the next partition. Keep a separate study untouched if access and overlap checks permit.

**Target protocol:** TCN labels are observed CGM near +30/+60 minutes under a pre-agreed matching tolerance, never fabricated future interpolation. Weekly features use a closed past window; target is the following seven days' valid-slot TIR. Missing future targets are excluded with counts. Missing meal/insulin records need masks and a documented ambiguity policy. The coverage cutoffs and input-history length are research settings to freeze after the audit, not universal clinical constants.

**Actual gate:** hand-check window boundaries and features on fixtures; prove a future-value mutation does not change earlier features; prove patient partitions do not overlap; reload dataset artifacts reproducibly; compute baseline metrics from untouched partitions. Submit eligible and ineligible histories through HTTP and verify forecast metadata or a typed abstention reason. Compare API output with offline calculations.

**Exit:** defensible sample sizes, coverage/exclusion reports, split manifests, baseline results, and numerical model-promotion thresholds frozen before final test evaluation. Without enough eligible weeks, weekly training stays blocked rather than inventing targets.

## Phase 11 — Train, evaluate, and serve the TCN

**Implement:** optional PyTorch dependency, causal dilated temporal model with an adequate receptive field, masked/missingness-aware inputs, and separate 30/60-minute outputs. Use frozen preprocessing, training-only scaling, validation-based early stopping, seeds, artifact hashes, and a model card. Start with a small CPU prototype; choose accelerators only after profiling. Add calibrated intervals only if supported by a held-out calibration protocol; otherwise return no invented confidence percentage.

**Actual gate:** verify causal behavior, input shape, no future leakage, deterministic inference on the pinned environment, and serialized artifact reload. Report MAE/RMSE in mg/dL by horizon, patient, coverage and glucose band, plus baseline differences and patient-level confidence intervals. Include clinically reviewed error analysis; low RMSE alone does not establish safe clinical use. Test insufficient/stale histories, missing optional channels, device changes, invalid artifacts, inference timeout, and concurrent requests through the forecast API.

**Exit:** the pre-registered research gate passes against identical-window baselines, offline/API outputs agree within declared numeric tolerance, and p95 latency fits a recorded environment/load budget. If performance fails, keep the model unpromoted and return to experiments within this phase. No silent promotion to preserve the schedule. [TCN research](https://arxiv.org/abs/1803.01271) motivates the architecture, not assumed success.

## Phase 12 — Train, evaluate, and serve weekly CatBoost

**Implement:** past-week summaries, feature coverage, available demographics, and stable categorical delivery/device fields. Preserve an explicit unknown category and avoid treating unavailable characteristics as verified facts. Train regression for next-week observed TIR with a clear 0–1 internal and 0–100 display contract. Decide bounded-output transformation or clipping on validation data and document it. Save feature order, transforms, range version, target definition, split manifest, and model card.

**Actual gate:** manually calculate target and coverage on a fixture; verify no next-week feature leakage, no overlapping subject split, missing/unseen category behavior, and training/serving parity. Compare percentage-point MAE/RMSE with last-valid-week TIR, report performance by patient/device/cohort and label coverage, and quantify uncertainty only with a tested method. Exercise a full two-week history, an incomplete target fixture for offline evaluation, no eligible input history, and out-of-distribution categories through the API.

**Exit:** the frozen weekly research gate passes, outputs are bounded and distinguish observed from predicted TIR, and inference latency is measured. If only one cohort/device setting is supported, state that limit. [CatBoost documentation](https://catboost.ai/docs/en/concepts/faq) informs consistent categorical preprocessing.

## Phase 13 — Evidence Investigator and Patient Follow-up Agent

**Implement:** the first two LLM-assisted roles on the durable case. Investigator retrieves authorized source-linked evidence and proposes one useful missing fact. Follow-up selects an approved question, records original replies, and produces typed interpretations with uncertainty. Reuse deterministic action guards, turn limits, retry/cost budgets, template policies, and human review. Store prompt/model versions, evidence IDs, reasons, and execution metadata in an access-controlled decision record; operational logs exclude patient text. Do not store hidden model reasoning.

**Planned APIs:** `POST /cases/{id}/investigations`; `GET /cases/{id}/evidence`; `GET /cases/{id}/questions`; reply and clinician-decision APIs from Phase 7; `GET /cases/{id}/review-summary`.

**Actual gate:** run Meera's missing-start/pharmacy-delay/symptom example through real HTTP and persisted workers. Use a labeled scenario set for missing facts, conflicting replies, injection, unrelated instructions, malformed outputs, unavailable model, repeated unanswered questions, and a newly superseded plan. Repeat stochastic evaluations; record unsupported assertion rate, evidence-reference correctness, valid next-action rate, and forbidden-action attempts. Run real provider tests with fictional content in addition to deterministic adapter tests.

**Exit:** clinician summary distinguishes observations, patient words, and interpretations; unsupported claims cannot activate actions; urgent-symptom handling follows the configured clinician policy. No medical thresholds are invented by the agents.

## Phase 14 — Care coordination and appointment recovery

**Implement:** the third role uses approved actions, prerequisite status, patient availability/timezone, and appointment adapter results. Add offer expiry, slot holds where supported, acceptance versioning, cancellation and reschedule policy, and reconciliation. Use transactional local reservations plus provider idempotency/status checks; handle races with the external booking system. Track offer, booked, attended, and reviewed independently. Lab delay blocks booking only when the approved plan makes it a prerequisite.

**Planned APIs:** `POST /cases/{id}/follow-up-actions`; `POST /cases/{id}/slot-offers`; `POST /slot-offers/{id}/accept`; `POST /integrations/labs/events`; `POST /integrations/appointments/events`; `POST /cases/{id}/review-completion`.

**Actual gate:** a lab delay changes feasible options, the old booking survives while an offer is pending, acceptance confirms a replacement, and booked/attended/reviewed remain separate. Test two users accepting the last slot, expired offers, provider success followed by timeout, reordered webhooks, cancellation, missed visits, duplicated callbacks, and clinician rescission during acceptance. Verify webhook authentication and replay protection. A real provider sandbox must pass before its connector is called integrated.

**Exit:** no double booking in acceptance fixtures, no premature cancellation, explicit blocked/unknown states, and completed follow-through evidence. If the provider lacks atomic reschedule/holds, document and test the compensation policy; the LLM cannot choose it ad hoc.

## Phase 15 — Integrated episode acceptance and operational readiness

**Implement:** attach approved model versions and evidence cutoffs to the twin and case summaries. Add model registry/promotion and rollback controls, observed forecast outcomes once horizons mature, drift/coverage reporting, policy-based review routing, and end-to-end correlation. Expand sanitized structured diagnostics, operational metrics, audit retention/access, dashboards and alert rules. Configure native/local Prometheus, Grafana, Loki and Alloy here if available; final container packaging is Phase 16.

**Planned APIs:** extend `GET /episodes/{id}/twin` and review summaries with forecast source/version/status; authorized model-registry and operations endpoints only. Do not expose research training to patient-facing callers.

**Actual gate:** execute the entire fictional Meera scenario from uploaded prescription through clinician approval, observations, actual-start correction, available forecasts, sourced review, lab delay, accepted replacement, attendance and clinician review. Repeat with late data, absent forecasts, model rollback, DB/graph/provider outage, worker crash, consent withdrawal, and stale approval. Confirm before/after chronology updates without rewriting old assessments.

**Observability gate:** cause known errors/queue delays, see metric changes in Prometheus/Grafana, find a sanitized log in Loki through Alloy, and test an operational alert to a local/test receiver. Verify no patient text or identifiers in telemetry labels/logs; log failure must not block clinical record transactions. Load-test a declared hardware/data/concurrency profile and record latency, error rate and backlog recovery. Do not invent scale claims.

**Exit:** complete HTTP/database/worker evidence, regression tests green, model results separated from workflow correctness, and clinician usefulness evaluation explicitly pending unless actually performed. No supervised clinical pilot is inferred from a software demonstration.

## Phase 16 — Docker packaging and clean-machine verification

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


## Phase 10 exploration workspace (2026-12-02)

- `machine-learning/01_data_exploration.ipynb`: read-only full-column Parquet audit,
  raw Loop documentation/samples, subject overlap, sampled temporal/window diagnostics,
  plots and proposed transformation policies. No normalized dataset, imputation, partition
  assignment, training or forecast API is created by this work.
- `machine-learning/explore_data.py`: streaming audit helpers with synthetic self-checks;
  no optional Arrow Acero dependency. Main `.venv` only; nested research environment removed.
- `machine-learning/02_model_choices.ipynb`: sourced TCN/CatBoost rationale and alternative
  experiments (PatchTST, TFT, Chronos, TiDE and simpler baselines). No model downloaded/trained.
- `machine-learning/run_notebooks.py`: executes and saves notebook outputs using the exact
  main-environment interpreter. Install with `uv sync --locked --extra dev --extra research`.
  Research dependencies are optional, recorded in `pyproject.toml`/`uv.lock`; pandas 2.x
  avoids the native dependency rejected by Windows application control in pandas 3.x.
- Whole-file membership audit: 132,811,004 training rows + 22,069,548 test rows; 1,912
  distinct study/subject identities; 169 shared across supplied files (76 Loop). A new
  patient-independent protocol is needed before fitting. The publisher protocol remains distinct.
- Three selected Loop histories: 252,903 rows, median spacing 300 seconds, zero duplicate
  timestamps/conflicting glucose timestamps in this sample. Longest glucose gaps approximately
  381/118/144 hours. Sample contains 124 complete elapsed weekly blocks; an illustrative 80%
  gate yields 117 passing blocks and 109 adjacent pairs. These are not whole-cohort estimates
  or a frozen training policy. Raw/harmonized reconciliation and full temporal audit remain open.
- Validation: final execution completed all 8 code cells without errors; 2 embedded plots
  inspected; both notebook schemas valid; synthetic audit checks and Ruff pass.
  Main environment compatibility check: 139 installed packages compatible. Phase 10 remains
  IN_PROGRESS; next implement transformations only after resolving the recorded provenance gates.

- Full-column findings: Loop CGM null fractions are 11.25% (supplied train) and 7.69%
  (supplied test). Exactly four negative numeric observations were found, all HUPA-UCM
  training bolus values (minimum -3); none were corrected. These remain provenance questions.
