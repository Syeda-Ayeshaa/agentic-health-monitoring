# Project tracker

Updated: 2026-12-02 (Asia/Calcutta). Source reviewed: `dfb7cb1`.

This is the **only current roadmap, progress ledger, blocker list, and resumption file**.
Read [project_idea.md](project_idea.md) for product requirements, [research_notes.md](research_notes.md)
for dated research, and [phase_reports/](phase_reports/) for historical verification evidence.
Reports describe their dated scope; their old phase numbers, next steps, database heads, and
test counts do not override this tracker. Git history replaces duplicate memory snapshots.

## How much is done

**8 of 17 phases have historical verification for the localhost fictional-data scope;
Phase 8 is partly implemented; 8 later phases have not started.** That is 47% of phases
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
| 8 | Hybrid discovery, evidence packs, Q&A | IN_PROGRESS | [Report](phase_reports/phase-08.md). Core live smoke flow recorded; correctness gaps and retrieval/recovery evaluation below remain. |
| 9 | Clinician search/dashboard | NOT_STARTED | No frontend source in this repository. Finish Phase 8 first. |
| 10 | Research pipeline and forecast baselines | NOT_STARTED | Blocked by authorized dataset/sample/dictionary access. |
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
| [clients/](../app/clients/) | HTTP, SQLAlchemy/asyncpg, Neo4j, optional Redis, Gemini, local FastEmbed, PostgreSQL LangGraph saver. |
| [entities.py](../app/models/entities.py), [migrations/](../migrations/versions/) | PostgreSQL records and 12 linear migrations. Repository head: `c4a9e71d3f20`; live DB revision was not checked in this review. |
| [care_plans.py](../app/services/care_plans.py), [prescriptions.py](../app/services/prescriptions.py) | Locked approval/version transactions, audit/outbox, bounded file intake, JSON validation and draft creation. |
| [observations.py](../app/services/observations.py) | Atomic batches/replay receipts, reports, corrections, timeline and counts. |
| [graph_projection.py](../app/services/graph_projection.py) | At-least-once outbox projection, retries, project-scoped rebuild, PostgreSQL-derived twin. |
| [reminder_schedules.py](../app/services/reminder_schedules.py), [reminder_time.py](../app/services/reminder_time.py) | Explicit daily/weekly schedules, 14-day expansion, 7-day refresh, DST and quiet hours. |
| [workflows.py](../app/services/workflows.py), [workflow_graph.py](../app/services/workflow_graph.py) | Leased jobs/heartbeats/retry, one patient-reply interrupt, clinician decisions, simulated delivery and acknowledgments. |
| [rag.py](../app/services/rag.py), [rag schemas](../app/models/rag.py) | Name matching plus Neo4j vector/full-text rank fusion, deterministic summaries, evidence packs, lexical Q&A, pre-visit briefs. |
| [agents/](../app/services/agents/), [ml_models/](../app/services/ml_models/) | Shared LangChain factory/extraction prompt; ML package is a placeholder. |
| [scripts/](../scripts/), [tests/](../tests/), [observability/](../observability/) | Explicit provider probe, projector, worker; 36 test functions; scrape/datasource configuration only. |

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
Episode Q&A ranks stored content with lexical/synonym overlap and can fall back to the
current indexed summary; it is not a clinical reasoning agent. The current evidence-pack
sources cover plans, observations, and patient reports, not the complete future case,
reply, decision, prescription and forecast evidence model.

## Review and verification on 2026-12-02

Reviewed tracked application, routes, models, services, tests, scripts, migrations,
dependency/configuration files, README, and every docs Markdown file. Repeated snapshot
content was compared by normalized lines to inspect all unique historical material.
Ignored secrets, stored prescriptions, downloaded model caches, Git internals and external
software are outside the source review. No application code was changed for this cleanup.

| Check | Result |
|---|---|
| Historical latest full suite | Phase 8 report records 34 passes on 2026-11-30; current source contains 36 test functions. Historical count was not silently updated. |
| Documented `.venv` commands | Cannot run: `.venv/Scripts/python.exe` is absent here. |
| `python -m pytest -q` | Python 3.13.5: six collection errors, missing LangChain/Gemini, Neo4j and LangGraph packages; asyncio pytest configuration also unavailable. No full-suite pass claimed. |
| `python -m pytest -q tests/test_care_plans.py tests/test_observations.py tests/test_twin.py` | 10 passed; two warnings about missing asyncio pytest configuration. These exercise schemas, not live persistence. |
| Ruff | Unavailable in the current interpreter. |
| Static/document checks | Parsed all 83 tracked Python files; confirmed 12 migrations have one chain/head; checked local links and control characters in all 14 remaining Markdown files (README plus 13 docs); `git diff --check` passed. |
| Live HTTP, worker, databases, embeddings, Gemini | Not rerun; no server or external service was started. |

Restore an isolated project environment using [README.md](../README.md) before implementing
Phase 8. The lock snapshot includes an editable Git reference to an older revision.
Treat it as an environment capture, not a proven clean installation; remove the obsolete
editable checkout entry when regenerating it for reproducibility.

## Next implementation: finish Phase 8

The items below are code-review findings and unpassed gates, not fixes delivered by this
documentation change. Add reproducing tests before correcting behavior. Do not begin
Phase 9 until the agreed Phase 8 gates are resolved and reported.

| Priority | Finding and code evidence | Required outcome |
|---|---|---|
| P1 | `get_episode_evidence_pack` filters SQL facts by time but fetches the latest active summary without a cutoff. `answer_episode_question` can return it when no source matches. | Historical packs, fallback answers and briefs must not expose later facts. Build the summary from eligible sources or select a valid historical revision; cite every returned assertion. |
| P1 | `correct_observation` mutates current values; the pack never consults `ObservationCorrection`. | Reconstruct values/timestamps as known at `known_by`, including corrections that move an event across `as_of`. |
| P1 | `get_episode_pre_visit_brief` selects only currently `approved` plans and current case statuses, although older versions become `superseded`. | Select the effective historical plan and reconstruct case state, or explicitly mark unsupported historical case reconstruction. Preserve `happened_on` in report evidence as well as precision. |
| P1 | Search does `semantic_query = ... or query` after stripping identity tokens. Full-name stripping also misses partial-name mentions in summaries. | Identity-only queries stay lexical; never re-embed the original identity query. Test partial names, typo names and identifiers. Do not promise general de-identification from exact-string substitution. |
| P1 | Search returns Neo4j summary/source IDs after verifying patient/episode existence, without validating every source against SQL ownership/current eligibility. | Validate source existence, episode scope, cutoff and revision before returning claims; handle stale/deleted/cross-episode IDs. |
| P2 | `ClinicianSearchRequest` accepts only `query` and `limit`; no structured time/measurement filters or validated search-intent parsing. | Add the agreed structured filters and bounded intent handling; no generated SQL/Cypher. Prove combined identity/symptom/time/value searches. |
| P2 | Search has no relevance threshold or explicit ambiguity response; nearest vectors can produce unrelated matches. Response freshness is only `ready/empty` plus generation time. | Define no-match/ambiguity behavior; expose index freshness, gaps, conflicts, coverage/window and truncation. Preserve source/summary/embedding versions. |
| P2 | Summary writes are multiple Neo4j autocommit statements, deactivating old summaries before activating replacements. Rebuild retains `SearchSummary` nodes. | Verify atomic refresh, concurrent/duplicate refresh, active revision uniqueness, failure recovery and stale/orphan summary reconciliation. |
| P2 | Evidence-pack queries are unbounded; identity search loads every patient; index initialization runs on searches and refreshes. | Establish bounded retrieval/pagination and measured latency; move index setup out of the query path where appropriate. |
| P2 | `tests/test_rag.py` contains only redaction and tokenization tests. | Add repeatable integration fixtures and the evaluation matrix below. |

Acceptance work, in order:

1. Restore dependencies and capture a fresh full-suite/lint baseline without changing shared Python.
2. Fix historical evidence/summary/citation isolation first, with delayed/corrected reports and observations, superseded plans, date-only evidence and current-vs-historical cases.
3. Complete search filters, identity handling, no-match/ambiguity and explicit freshness/gap metadata.
4. Create labeled fictional multi-patient/multi-episode fixtures. Measure patient and episode Recall@k/MRR against lexical/structured retrieval; also report source correctness, unsupported answers, cutoffs and latency. Freeze pass thresholds before reporting results.
5. Exercise injection text, cross-episode leakage, empty/ambiguous queries, overlap/conflicts, duplicate refresh, embedding failure/retry, stale rebuild/deletion, DB/Neo4j outage and worker restart recovery.
6. Run the real HTTP search -> selected episode -> evidence/brief flow against PostgreSQL/Neo4j and the worker. Record reproducible sanitized evidence in the Phase 8 report, then update this tracker.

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
- **Projection lifecycle:** worker transitions to waiting/sent states do not all enqueue graph changes. Verify freshness against SQL for worker-driven changes in the workflow/operations acceptance work.
- **Episode continuity:** closed status exists in persistence, but no episode-close/outcome API is present. Include explicit completion/outcome transitions in Phase 14/15.

## Standing constraints and blockers

- Keep Python/FastAPI, PostgreSQL, Neo4j, LangChain/LangGraph, and the two selected quantitative models. Keep application entry/configuration inside `app/`; reuse lifespan clients and the shared agent factory. Preserve typed API errors, request IDs, safe JSON logs and bounded metrics.
- Localhost and fictional records only. Authentication/users/tenants/consent APIs were excluded by user direction. Revisit identity, clinician scope, consent and audit before real records or external clinical deployment. Supplied actor references are not authentication.
- Dataset archive, dictionary, verified units/missingness, release/license manifest, eligible weeks, participant overlap, compute and promotion thresholds are unresolved. No acquired dataset or trained model artifact is tracked. Do not guess unit conversions or accept access terms on the user's behalf.
- Existing telehealth, device, notification, appointment and lab contracts/sandboxes have not been supplied. Simulated delivery does not prove a connector works. Clinical review/urgency rules and question/action templates need an owner.
- Preserve measured/reported/approved/predicted facts, event vs arrival time, original offset/precision, correction history and evidence cutoffs. Missing evidence is unknown. Only clinician approval activates plans; booking changes need patient confirmation and must preserve the old booking until replacement is confirmed.
- Redis is optional and has no demonstrated runtime requirement here. Earlier local container port limitations are historical, not a current machine inventory.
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
- 2026-12-02: reviewed source and all docs, consolidated competing plans/memory into this tracker, removed 15 repeated snapshots, retained dated evidence reports, and recorded implementation gaps and current environment limits. No feature phase advanced.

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
