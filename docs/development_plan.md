# Development plan: patient digital twin and agentic follow-up

Plan v7 - 2026-11-30 (Asia/Calcutta). Phases 0-7 are verified for localhost fictional-data use. Phase 7's approval-triggered automatic reminders are complete. Phase 8 hybrid patient/episode search and RAG is implemented and its core HTTP flow is verified; its broader retrieval evaluation and safety matrix remain in progress. Phase 8 must pass its remaining gates before Phase 9 begins. Phases 9-16 remain as below.

Requirements: [project_idea.md](project_idea.md). Evidence and sources: [research_notes.md](research_notes.md).
Progress and resumption instructions: [memory.md](memory.md).

Provider update (2026-11-29): Gemini 3.5 Flash-Lite through LangChain `ChatGoogleGenerativeAI` is the shared model; `GEMINI_API_KEY` is read from `.env`. Synthetic text/tool-agent checks passed. Phase 4 validates JSON locally because Gemini rejected the full nested Pydantic schema as too complex. Earlier NVIDIA migration evidence is historical only.

The first deliverable is a backend demonstration using fictional patient episodes and research-data forecasting. The existing telehealth app is described in the idea, but its source and integration contracts have not been supplied. Real connectors therefore require contract discovery; a simulator can demonstrate behavior but cannot prove that a real integration works.

## Working agreement: finish and test one phase before the next

Every phase follows this sequence:

1. Confirm its scope, endpoint contracts, acceptance scenarios, required services, and test data. Define measurable gates before implementation.
2. Implement only that phase and necessary prerequisites, including migrations, error codes, logs, and metrics for its behavior.
3. Run focused automated tests and integration tests against real PostgreSQL/Neo4j where that phase uses them. Test doubles support failure injection, not proof of database integration.
4. Start the API locally and call its actual HTTP endpoints using curl, PowerShell, or a saved HTTP collection. Verify responses, authorization, persistence, and worker effects. Restart relevant processes to verify durable state. Swagger visibility or TestClient alone is insufficient.
5. Run the existing regression suite. Record commands, environment, sanitized request/response examples, database checks, failures, fixes, and results under `docs/phase_reports/phase-NN.md`.
6. Mark the phase `VERIFIED` in memory only when its gates pass. Update the current snapshot, append history, and archive a milestone memory snapshot under `docs/snapshots/`. A partially tested phase stays `IN_PROGRESS` or `BLOCKED`; do not start its successor.

At each checkpoint, show the user what was implemented and how to repeat the live API test before continuing. Fix failing gates within the current phase. A missing service, provider credential, dataset, or connector is recorded as a blocker, never a fabricated pass. Optional experiments do not block unrelated work within the current phase, but cannot be represented as completed requirements.

The sequence below is the current implementation order. All paths shown for future endpoints are contracts to refine, not existing routes. All business endpoints have prefix `/api/v1`.

**User-directed sequencing update (2026-11-28):** Phase 2 delivered the first observation-ingestion foundation early. After reviewing the complete product flow, the user set Phase 3 to clinician-entered care-plan versioning, Phase 4 to prescription extraction into an unapproved draft, and Phase 5 to the full observation/timeline scope. Phases 0–3 are now implemented and verified. The remaining phase numbers below follow that journey; the complete observation/timeline work still extends beyond Phase 2.

## Architecture to implement

Use a modular FastAPI application and separate worker processes from the same repository. Keep `app/main.py` and `app/settings.py` as the only application entry/configuration modules.

| Component | Responsibility and boundary |
|---|---|
| PostgreSQL | Authoritative patients, care-plan versions, episodes, observations, patient reports, consent, cases, actions, audit, forecasts, jobs, and outbox events. |
| Neo4j | Rebuildable relationship projection for episode evidence and follow-up dependencies; never an independent authority for clinical instructions. |
| Document/artifact storage | Access-controlled files outside the web root, checksums and metadata in PostgreSQL. Local adapter initially; durable object-store adapter when deployment requires it. |
| LangChain + hosted multimodal model | Draft extraction and bounded interpretation with typed output and source references. No authority to approve treatment or bypass service rules. |
| LangGraph | Three roles sharing a durable case state: Evidence Investigator, Patient Follow-up Agent, Care Coordination Agent. Persisted waits and resumptions. |
| Patient/episode discovery and RAG | Neo4j vector + full-text search, graph expansion, and PostgreSQL exact/source retrieval for ranked patient/episode discovery, time-aware evidence packs, and generated source-linked summaries. Names/IDs use lexical fields, not embeddings. |
| Worker + scheduler | PostgreSQL-backed leased jobs, retries, due dates, outbox dispatch, and recovery. A checkpoint is not a timer or a work queue. |
| PyTorch TCN / CatBoost | Separately versioned numerical forecasts; offline training and bounded inference execution outside the API event loop. |
| Observability | JSON logs, Prometheus metrics, Grafana, Loki and Alloy; operational alerts and clinical case escalation remain separate. |

**Proposed consistency design:** domain write + outbox event commit in one PostgreSQL transaction. Workers update the graph, enqueue notifications, and trigger assessments idempotently. Use stable operation IDs, per-aggregate versions, retry budgets, leases, reconciliation, and a dead-letter/review state. Avoid a PostgreSQL/Neo4j dual write in the HTTP request. This is an architectural recommendation, informed by [PostgreSQL](https://www.postgresql.org/docs/current/ddl-rowsecurity.html) and [Neo4j transaction behavior](https://neo4j.com/docs/python-manual/current/transactions/).

Use Neo4j as the initial vector index with its graph and full-text indexes; verify the installed server version and evaluate retrieval before adding infrastructure. Do not add an independent vector database, Redis, Kafka, or unrestricted GraphRAG without measured need. Early phases use native/local or approved managed database services; Docker packaging stays at the end as requested.

## Domain rules that every phase must preserve

- A prescription draft is not an active care plan. Only a permitted clinician can approve or supersede a plan.
- Prescription issue, approval, patient-reported start, and recorded delivery are separate timestamps and facts.
- A patient acknowledgment is a report. An unanswered reminder is unconfirmed. A missing device event does not prove no dose occurred.
- Preserve measured, reported, inferred, predicted, and approved evidence types; every derived assertion cites its inputs.
- Store UTC instants plus original timezone/offset and precision. Date-only or uncertain reports must not become invented exact timestamps. Retain `event_time` and `received_at` separately.
- Keep immutable plan versions and correction history. Track both the latest corrected view and what was known at an earlier assessment cutoff.
- The twin describes observations and forecasts. Before/after comparisons do not establish causation; overlapping plan changes and confounders remain visible.
- Treatment changes, clinical review rules, prerequisites, and urgent-response policy require clinician ownership. No autonomous insulin dosing or treatment withdrawal.
- Patient/tenant authorization, active consent, current plan version, and approved action are checked at execution time as well as proposal time.
- A proposed replacement appointment does not cancel the current booking. Booking, attendance, and clinical review completion remain distinct.

The order/report/provenance separation is consistent with [FHIR MedicationRequest](https://hl7.org/fhir/R4/medicationrequest.html) and [Provenance](https://hl7.org/fhir/R4/provenance.html). FHIR mapping is a future integration contract, not a claim of conformance.

## Phase 0 — Baseline acceptance, contracts, and data feasibility

**Build/define:** inventory current scaffold; settle the domain vocabulary, actor permissions, error/status conventions, external adapter interfaces, and the fictional Meera scenario. Inspect an authorized small research-data sample and dictionary if available; verify feature units, timestamp semantics, usable consecutive weeks, release terms, and likely study holdout. Do not begin training. Capture unavailable access explicitly. Define target deployment context and clinician policy owners.

**Actual API gate:** run the current `/docs`, `/openapi.json`, `/api/v1/health`, `/api/v1/health/ready`, `/metrics/`, and unknown-route error behavior through a running Uvicorn process. Check UUID correlation headers, generic errors, dependency-disabled reporting, startup/shutdown cleanup, and settings isolation. Existing tests are useful but do not complete this phase's live gate automatically.

**Exit:** baseline report, approved development assumptions, adapter contracts, dataset feasibility result or explicit scoped blocker, and a clinical-policy decision list. Never invent a telehealth API or mark dataset access complete based on a web page.

## Phase 1 — PostgreSQL patient and episode foundation

**User-directed scope:** no authentication, users, tenants, clinician assignments, or consent endpoint in this phase. Keep the unauthenticated API bound to localhost and use fictional development records only. This simplifies the current demo; it does not provide a boundary for real patient data or deployment.

**Implement:** Alembic migrations for `patients`, `episodes`, and request-correlated `audit_events`; async SQLAlchemy transaction services; UUID identifiers; foreign keys/checks/indexes; bounded episode listing; duplicate external-reference conflict handling; and safe not-found/validation errors. Do not add an outbox until a downstream projection or worker consumes it.

**APIs:** `POST /api/v1/patients`; `GET /api/v1/patients/{patient_id}`; `POST /api/v1/episodes`; `GET /api/v1/episodes/{episode_id}`; `GET /api/v1/patients/{patient_id}/episodes?limit=50&offset=0`.

**Actual gate:** migrate an empty real PostgreSQL project database; create and fetch a patient and episode through HTTP; list episodes; verify audit rows and request IDs; reject duplicate external references, unknown patients, invalid timestamps and bad pagination; restart Uvicorn and read the same records; verify migration state and regression suite. No authorization or consent-revocation tests apply to this reduced scope.

**Exit:** reproducible schema, successful live persistence across restart, audit events for writes, and all focused plus regression checks pass. Authentication and consent requirements must be decided before any real patient data or external clinical integration is introduced.

## Phase 3 — Clinician-entered care plans and versioning — VERIFIED

**Implemented:** structured medication instructions, monitoring goals, reminder instructions, review windows, prerequisites, unresolved fields, and versioned care-plan draft/approval/supersession. Direct clinician entry established the lifecycle that Phase 4 prescription extraction will reuse. Each version records source, author reference, approver reference, approval/effective times, and prior effective interval. Approval identity is only a supplied demo reference; authentication and consent remain out of scope by user direction.

**Implemented APIs:** `POST /api/v1/episodes/{episode_id}/care-plans`; `GET /api/v1/care-plans/{care_plan_id}`; `PATCH /api/v1/care-plans/{care_plan_id}` (latest draft only); `POST /api/v1/care-plans/{care_plan_id}/versions`; `POST /api/v1/care-plans/{care_plan_id}/approve`; `GET /api/v1/episodes/{episode_id}/care-plans`; `GET /api/v1/episodes/{episode_id}/care-plans/active`.

**Actual gate:** passed live PostgreSQL-backed HTTP tests for draft create/read/edit/list, inactive-before-approval, v1 activation, v2 draft and approval, preserved superseded history, active-plan lookup, stale/parallel conflicts, invalid timestamp and missing resources. Persistence and five audit rows were confirmed after restarting Uvicorn. Fifteen tests, Ruff, format, `pip check`, and Alembic checks passed. Details: [Phase 3 report](phase_reports/phase-03.md).

**Exit:** verified for the localhost fictional-data scope. Phase 4 OCR must create an unapproved draft through this lifecycle and cannot activate it.

## Phase 4 ? Prescription image/PDF extraction and review ? VERIFIED (local fictional-data scope)

**Implemented:** Gemini 3.5 Flash-Lite is the shared LangChain provider. PDF text-layer and scanned-page extraction plus JPEG, PNG, and WebP uploads have byte/page bounds, MIME allowlist, signature checks, safe storage, and invalid-PDF handling. Source bytes are stored under `var/prescriptions/`; PostgreSQL stores SHA-256, filename/MIME, episode/plan link, model, prompt version, and extracted JSON. The prompt treats document contents as untrusted. Gemini JSON is parsed and locally validated with Pydantic; supported grounded-value response variants are normalized. A populated clinical value without quote and page evidence is nulled and marked unresolved. Upload creates only a Phase 3 version-1 draft; it cannot approve the plan. Phase 3 GET/PATCH APIs support clinician review/correction.

**Implemented APIs:** `POST /api/v1/episodes/{episode_id}/prescription-documents` (synchronous upload/extract/draft creation); `GET /api/v1/prescription-documents/{document_id}/content` (source retrieval); `GET`/`PATCH /api/v1/care-plans/{care_plan_id}` (draft review/edit through Phase 3). Response includes extraction evidence and `approval_required: true`.

**Actual gate:** applied migration `7a4e91d3c6b2`. A live Gemini text request and LangChain tool-agent check passed. A synthetic fictional PDF went through the API with PostgreSQL and Gemini: patient/episode creation succeeded; upload returned 201 with a medication, quoted/page-anchored strength, and unapproved draft; source retrieval and draft readback returned 200. Blank synthetic imagery was returned as unresolved rather than invented details. Results from the occupied, unidentified listener on port 8016 were excluded. No real patient data was sent.

**Verification:** 22 pytest tests passed; Ruff, formatting, and `pip check` passed; Alembic is at `7a4e91d3c6b2 (head)` and `alembic check` found no drift. See [Phase 4 report](phase_reports/phase-04.md).

**Limits:** extraction is synchronous. Durable extraction jobs/retry recovery are deferred to Phase 7's shared worker. A labeled matrix for blurred, conflicting, incomplete, multipage, and injection-containing documents and field-level accuracy remains untested. No auth/consent API was added; use localhost and fictional content only.

**Exit:** verified for this local demonstration path; this is not clinical validation.

## Phase 5 — Observation ingestion and an accurate treatment timeline — VERIFIED (localhost, synthetic data)

**Implemented:** extended Phase 2's PostgreSQL batch endpoint with device provenance, quality flags, bounded source metadata, explicit time precision, original timezone offset, received time, replay receipts, patient reports, timeline, coverage counts, and correction history. Batch writes are atomic: any invalid/conflicting event fails the transaction. Identical patient/source/event IDs replay idempotently; a changed payload returns `409 RESOURCE_CONFLICT`. Future timestamps beyond a five-minute clock-skew allowance are rejected. Corrections preserve previous and current snapshots plus a reason and request ID. Exact-time, date-only, approximate, and unknown patient report time are distinct; date-only reports do not receive a synthetic instant. Data values and units remain in their source representation; normalized fields remain null because the MetaboNet sample/dictionary is not yet accessible for verified mapping.

**Implemented APIs:** `POST /api/v1/episodes/{episode_id}/observations/batches`; `GET /api/v1/episodes/{episode_id}/observations`; `GET /api/v1/ingestion-jobs/{job_id}`; `POST`/`GET /api/v1/episodes/{episode_id}/patient-reports`; `GET /api/v1/episodes/{episode_id}/timeline`; `GET /api/v1/episodes/{episode_id}/coverage`; `POST`/`GET /api/v1/observations/{observation_id}/corrections`.

**Actual gate:** migrations `91bc8e72a40d` and `a3f18e6b0c92` applied to the local `agentic_health` PostgreSQL database. Live Uvicorn HTTP acceptance created a synthetic patient/episode; ingested glucose, insulin, and meal records with heterogeneous units; replayed all records as duplicates; retrieved a successful receipt; created/listed exact-time and date-only reports; read the merged timeline and coverage; corrected an observation and read its audit history; confirmed the UTC offset survived PostgreSQL persistence; and confirmed changed replay returns 409. Separate tests exercise future-time rejection. No dataset archive or real patient data was used.

**Verification:** 25 pytest tests passed; Ruff and format checks, `pip check`, `alembic current`, `alembic check`, and `git diff --check` passed. Alembic head is `a3f18e6b0c92`; no ORM/database drift remains. Live API server was stopped after testing.

**Limits:** ingestion receipts are synchronous completed-job records, not a worker/queue; retries, quarantine, and delayed integration delivery belong to later workflow work. The current API does not invent conversion factors or claim dataset compatibility; actual sample/dictionary exploration is still required before model ingestion. This phase is not authorization/consent enforcement; keep it on localhost with fictional data only. Coverage reports counts and observed span, not cadence-derived completeness. Device-specific basal/bolus semantics are preserved in source metadata and not inferred.

**Exit:** verified for the local synthetic evidence/timeline workflow. Continue with Phase 6 Neo4j projection and deterministic summaries.

## Phase 6 — Neo4j episode twin and deterministic monitoring — VERIFIED (localhost, synthetic data)

**Implemented:** PostgreSQL remains authoritative. Patient, episode, plan-version, prescription-document, observation-reference, and patient-report nodes are projected into Neo4j through a transactional PostgreSQL outbox. Unique ID constraints and `MERGE` relationships make projection repeatable. Outbox processing uses row locks with `SKIP LOCKED`, claim timestamps, bounded retries, and a dead-letter state. A failed projection leaves its source event available for retry. `scripts.project_graph` drains events; `scripts.project_graph --rebuild` reconstructs project-owned nodes from PostgreSQL without clearing unrelated Neo4j nodes. Bulk observations and report text remain in PostgreSQL; Neo4j stores compact per-unit observation summaries and bounded references. The twin endpoint calculates exact grouped counts/ranges from PostgreSQL and includes sampled source-linked evidence, plan history, correction counts, `as_of`, and explicit graph freshness. It does not infer a clinical threshold, adherence, or causation.

**Implemented API:** `GET /api/v1/episodes/{episode_id}/twin`. It returns PostgreSQL facts even when Neo4j is disabled/unavailable, with graph status `disabled`, `stale`, `current`, or `unavailable`; a stale/unavailable projection is never presented as current.

**Actual gate:** set the supplied Neo4j endpoint and credential in local `.env`; connectivity and readiness both passed. Applied migrations `ce712a90b4f1`, `d5a2b7190e64`, and `e5c041b27d93`. Live HTTP created fictional patient/episode/plan/measurements/report, showed `stale` with pending outbox records, then showed `current` after the projection command. The twin returned counts, ranges, plan state, report facts, and source IDs. Neo4j queries verified expected relationships and compact summaries. Two full rebuilds completed; node counts and unique IDs matched PostgreSQL for the local fixture set. An injected Neo4j write failure marked the event retryable, and the real projector recovered it successfully on attempt two. `/health/ready` reported PostgreSQL and Neo4j `ok`; unknown episodes returned 404. Uvicorn was stopped after testing.

**Verification:** 27 pytest tests passed; Ruff, format, `pip check`, `alembic current`, `alembic check`, and `git diff --check` passed. Alembic head: `e5c041b27d93`. See [Phase 6 report](phase_reports/phase-06.md).

**Limits:** projection is manually run until Phase 7 provides the shared durable worker; callers must not assume immediate graph freshness. The evidence list is capped at 100 observations and 100 reports; aggregate counts and summaries use all PostgreSQL rows. Device-specific units remain separate. Historical snapshots, treatment comparisons, configurable policies, and clinical interpretation are not implemented in this phase. No authentication/consent API was added; use localhost and fictional data only.

**Exit:** verified for the local projection, twin, retry, and rebuild flow. Phase 7 now supplies automatic durable workers, cases, reminders, and human waits.

## Phase 7 ? Durable cases, reminders, workers, and human waits ? VERIFIED (localhost, fictional data)

**Implemented:** PostgreSQL-backed workflow jobs with leases, retries and recovery; durable LangGraph patient-reply waits; case/reply/decision APIs; manual one-shot reminder scheduling; approval-driven recurring schedules for clinician-entered or prescription-derived plans; local notification simulation; patient-report acknowledgments; and worker-driven outbox processing. Recurrence is explicit and typed (daily/weekly, local times, IANA timezone, optional weekdays/date bounds and quiet hours). Approval activates schedules in the same transaction and creates durable expansion jobs. The worker expands a bounded 14-day horizon, refreshes it, uses deterministic DST handling, avoids duplicate occurrences, and respects plan version effective times. If schedule semantics are absent or unresolved, it records `needs_clarification` and creates no automatic occurrence. See the [Phase 7 report](phase_reports/phase-07.md).

Prescription extraction may propose text in a draft; the clinician must explicitly confirm structured schedule fields before approval. Ambiguous free text such as "twice daily" never becomes guessed clock times. A new approved version changes future occurrences from its effective time while retaining prior deliveries and acknowledgments. Missing or unresolved schedule fields remain visible as `needs_clarification` and produce no automatic reminder.

**Verification:** live PostgreSQL-backed API calls created a fictional patient, episode and care-plan draft; confirmed zero schedules before approval; approved an explicit daily schedule; and read back one active schedule. The durable expansion job created one scheduled occurrence; the worker moved it to `sent`; acknowledgment persisted a `PatientReport` and moved it to `acknowledged`. The API readiness endpoint reported PostgreSQL and Neo4j healthy. Migration `c4a9e71d3f20` is head and `alembic check` found no drift. Regression: 32 passed; Ruff, format, pip check passed. Timezone/DST behavior has unit coverage. See [Phase 7 report](phase_reports/phase-07.md).

**External provider boundary:** a live upload/extraction attempt returned `PROVIDER_UNAVAILABLE` because this environment could not connect to `generativelanguage.googleapis.com:443`. Therefore this run did not re-verify the external Gemini upload path or the exact upload-to-approval sequence. The approval and reminder path was verified through an API-created clinician plan, which uses the same approval/schedule activation service. Gemini extraction remains separately verified in the earlier Phase 4 report.

**Limits:** notification delivery remains simulated; no real messaging, appointment, or device connector is verified. Gemini upload extraction was unavailable during this verification due to outbound network failure. Authentication and consent APIs remain excluded by user direction; use localhost and fictional data only.

## Phase 8 ? Hybrid patient/episode discovery, semantic RAG, and evidence summaries ? IN PROGRESS

**Goal:** let a clinician ask in natural language for relevant patients or episodes, inspect ranked matches, then retrieve a source-grounded timeline or evidence brief. RAG must support both population-level discovery and selected-episode investigation. It is a bounded search capability, not an unrestricted agent database connection.

**Before implementation:** inspect the running Neo4j server version and supported vector-index procedures; decide embedding model, vector dimensions, storage fields, and whether embeddings run locally or through an approved provider. Add Neo4j vector and full-text indexes and a retrieval evaluation fixture. Names and identifiers are personal identifiers: search them with exact/fuzzy lexical fields, never as embedded semantic text. Keep existing PostgreSQL records authoritative; Neo4j stores rebuildable graph links and search projections. Do not create a separate vector database for the initial implementation.

**Implemented and verified so far:** selected Neo4j 2026.10.2 `SEARCH` syntax and local FastEmbed CPU model `sentence-transformers/all-MiniLM-L6-v2` (384 dimensions); created Neo4j vector/full-text indexes and source-linked summary projections; added identity-redacted deterministic patient/episode summaries, durable outbox-worker refresh and manual refresh API, hybrid semantic/full-text retrieval plus exact/fuzzy name matching, time-aware PostgreSQL evidence packs, source-cited episode questions, and pre-visit briefs. Live fictional-data HTTP tests against PostgreSQL and Neo4j verified symptom search, typo-name search, worker projection, explicit refresh, source-linked Q&A/evidence/pre-visit response, historical `as_of`/`known_by` exclusion, and rejection of timestamps without timezone offsets. Regression suite has 34 passing tests; Ruff, formatting, dependency check and Alembic current passed. See [Phase 8 report](phase_reports/phase-08.md).

**Remaining before Phase 8 is complete:** add and run a labeled retrieval fixture that measures Recall@k/MRR against a lexical baseline; test multiple episodes per patient, ambiguous/no-match results, delayed/corrected observations, stale projection rebuild/recovery, duplicate refresh, prompt injection in source text, and cross-episode isolation; test dependency outage and embedding refresh retry. Current summaries are deterministic source-derived text, not GenAI-authored narratives, and do not yet explicitly disclose every planned gap/conflict/freshness field. The question endpoint is deterministic source matching with citations, not model-generated clinical advice. Keep these limits explicit in responses and UI.

**Summary/index lifecycle:** create versioned episode and patient summaries after meaningful events: plan approval/revision, patient-reported start or symptom/barrier, observation ingestion/correction, forecast publication, clinician decision, and episode closure. Generate refresh work asynchronously through the existing outbox/worker, not inside the clinical write transaction. Each summary states the time window, what changed, supporting source IDs, relevant data coverage, missing/conflicting evidence, and current/stale status. Preserve revisions and model/prompt/embedding versions. GenAI may draft narrative text from bounded source records; backend validation checks cited source IDs and timestamps. A generated summary is a retrieval aid, not a new clinical fact or replacement for source data.

Store searchable narrative chunks and compact summary text with embeddings and source-reference metadata in Neo4j, linked to Patient, Episode, PlanVersion, WorkflowCase, and source-reference nodes. Avoid names, external patient identifiers, and unnecessary direct identifiers in vectors or chunks. Use full-text indexes for lexical phrases and vector indexes for semantic similarity. Confirm index capabilities against the installed Neo4j version before choosing syntax. Keep exact measurements, original source text, and operational state in PostgreSQL.

**Hybrid query flow:** Gemini may convert a doctor?s natural-language request into a validated search intent (name/identifier, symptom concepts, time range, optional observation criteria); it must not generate executable Cypher or SQL. Run exact/fuzzy name and identifier lookup in structured fields, semantic retrieval over narrative chunks, lexical full-text retrieval, SQL filters for exact dates/values, and Neo4j traversal to connect candidates to episodes, plans, reports, and decisions. Merge/rank candidate lists using an evaluated fusion method. Fetch source records from PostgreSQL, apply episode and ?known by? time cutoffs, and return a short patient/episode result list with match reasons, timestamps, freshness, and source references. Ask for clarification when multiple patients or episodes are plausible. After clinician selection, return the selected episode?s evidence packet/timeline; do not dump every candidate?s full chart into the model context.

**Planned APIs:** `POST /api/v1/clinician/search` for ranked patient/episode discovery; `POST /api/v1/episodes/{id}/questions` for timeline Q&A; `GET /api/v1/cases/{id}/evidence-pack`; `GET /api/v1/episodes/{id}/pre-visit-brief`; and internal/admin worker operations to refresh/reconcile summary and embedding projections. Final schemas are defined before coding. Responses are structured for a clinician dashboard and include stable patient/episode IDs, brief match rationale, evidence references, index/projection freshness, and explicit gaps/conflicts.

**Evaluation and safety gate:** use fictional multi-patient episodes with paraphrased symptoms, exact-name and typo/name searches, multiple episodes per patient, overlapping treatment, conflicting reports, delayed measurements, correction, stale graph state, no match, and ambiguous matches. Measure Recall@k/MRR for patient and episode retrieval, source-reference correctness, cutoff correctness, stale-index recovery, latency, and hallucinated unsupported claims on a labeled question set. Test prompt injection inside source narrative, cross-episode isolation, DB/provider outage, embedding refresh/retry, duplicate event handling, and deletion/rebuild behavior. Compare hybrid search against lexical/structured baseline. Verify every generated summary claim resolves to a persisted source; fail closed on missing source IDs. Live HTTP tests must prove a search result can be selected and expanded into its evidence packet.

**Limits:** this phase is localhost and fictional-data only. The standing user instruction excludes authentication and consent APIs. Population-wide clinician search over real patient records must not be enabled until patient authorization, clinician panel/role scope, consent policy, and audit requirements are revisited and tested. No model may modify a care plan or initiate an action from a search result.

**Exit:** relevant patients/episodes are findable by names/identifiers and symptom meaning through the appropriate search signal; episode selection returns time-aware, source-grounded evidence; summaries refresh idempotently and disclose staleness/gaps; dashboard-ready API tests pass; retrieval evaluation and limitations are reported. Do not start Phase 9 until the remaining Phase 8 gates above are addressed and reported.

## Phase 9 ? Clinician search and dynamic dashboard integration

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

## Error and asynchronous API conventions

Preserve the existing `error.code`, safe `message`, `details`, and `request_id` response shape. Extend it when implementing a feature: examples are `AUTHENTICATION_REQUIRED` (401), `ACCESS_DENIED` (403), `CONSENT_REQUIRED` (403), `VERSION_CONFLICT` (409), `IDEMPOTENCY_CONFLICT` (409), `INVALID_STATE_TRANSITION` (409), `SLOT_UNAVAILABLE` (409), `DOCUMENT_UNSUPPORTED` (415), and `PROVIDER_UNAVAILABLE` (503). Keep the catalog synchronized with OpenAPI and live tests. Exact code names are proposals until that phase's contract is finalized.

Long operations return 202 plus an authorized status-resource URL; include pending/running/succeeded/failed/needs-review states and stable operation IDs. For valid but insufficient forecast data, return an explicit `unavailable`/abstained result with a reason and evidence coverage, not an invented estimate or an internal server error. Never reuse HTTP 422 for an ordinary absence of forecast eligibility.

## Verification report contents

Each future `docs/phase_reports/phase-NN.md` records scope, commit or source fingerprint, environment/service versions, exact commands, live endpoints exercised, sanitized examples, expected versus actual outcomes, database/projection checks, restart/failure tests, regression results, unresolved limitations, and gate status. Link artifacts by stable relative path. Store no credentials or patient documents in reports.

Current baseline commands (run from the repository root):

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --no-access-log
```

Use a separate terminal for `curl.exe -i http://127.0.0.1:8000/api/v1/health` and other phase calls. Stop Uvicorn with Ctrl+C. Later phase commands must be written against the implementation that actually exists at that time.

## Decisions to settle before their dependent phase

| Decision | Needed before |
|---|---|
| Identity issuer, tenant model, clinician assignment and telehealth identifiers | Phase 1 |
| Clinician approval/version rules, clinical review policy and exact medication schedule semantics | Phases 3 and 5 |
| Multimodal provider, file support, evidence anchoring and permitted data handling | Phase 4 |
| CGM/device ingestion contract, units, timestamp quality and source completeness semantics | Phase 5 |
| Notification consent, quiet hours, expected reply deadlines and escalation ownership | Phase 7 |
| Appointment/lab API contracts, sandbox access, idempotency and reschedule guarantees | Phase 14 |
| Dataset access, release manifest, eligible windows, coverage rules, compute and promotion criteria | Phases 0 feasibility and 9–11 execution |
| Intended deployment jurisdiction, retention, hosting controls and any clinical evaluation protocol | Before real patient data or clinical release |

No calendar estimates are committed yet: integration access, eligible research data, and measured model performance determine the critical path. The first runnable full care-workflow milestone is Phase 14; the integrated research-forecast demonstration is Phase 15; reproducible Docker delivery is Phase 16.
