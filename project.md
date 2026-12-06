# Agentic Health Monitoring

## What the project does

This repository is the AI and monitoring backend for an existing medical application. The host application already handles patient records, appointments, and prescriptions. This project adds a record of what happens between visits. It brings a patient's measurements, reports, care plan, reminders, and follow-up decisions together around a **care episode**. Clinicians can ask questions about the records they have permission to see and open the evidence behind the answer. Patients can report what happened, respond to follow-up questions, and receive scheduled reminders through an application feed.

An episode is a period of monitoring for one patient. A person may have several episodes over time. Within an episode, the backend distinguishes what a device measured, what the patient said, what the clinician approved, and what a model predicted. For example, a prescription date, the date a patient says they started taking a medicine, and the date a sleep change was measured are three different facts. The system can put them on the same timeline while preserving their sources and the precision of each date.

The working product in this repository is a FastAPI backend. The clinician chat and patient workflows have API contracts and local demonstrations. The clinician dashboard, patient app screens, host sign-in integration, appointment integration, and live device connections are outside the implemented surface here. The repository uses fictional records for integration demonstrations and research data for model experiments and replay.

### Who uses it and what they experience

| User | Journey |
|---|---|
| **Patient** | A monitoring episode is opened. The patient can upload a prescription, submit symptom or treatment-start reports, correct a prior report, subscribe to the reminder feed, and answer a follow-up question. Measurements can be submitted alongside those reports by an ingestion client. A reminder indicates that an approved instruction is due. Acknowledging one does not establish that a dose was taken. |
| **Clinician** | Reviews machine-extracted instructions against the prescription, fixes unresolved fields, and approves a plan version. Reviews measurements, the patient’s original words, forecast history, and cases needing a decision. Can ask an open-ended question in chat, follow its citations, and reopen the conversation. Records the final follow-up decision or closes the episode with an outcome. |
| **Developer or operator** | Runs the API, databases, and workers, loads fictional fixtures or replays held-out observations, inspects API and queue health, and checks logs or rebuilds the graph projection. A trusted CLI creates clinician credentials and manages patient grants for local operation. |

### A complete episode, from upload to review

1. **Open the episode.** Create or select a patient and open a monitoring episode. PostgreSQL assigns permanent IDs. The graph projection eventually links the patient to the episode using those same IDs.
2. **Review the prescription.** An upload produces an extraction with supporting quotes and a draft care plan. A clinician checks both, fills in the actual schedule and other missing details, and approves a version with an effective time. Drafts and ambiguous OCR never activate reminders by themselves.
3. **Record what happened.** A patient can say when they started treatment, report symptoms, or correct a prior start date. Device or replay clients submit timestamped observations. The backend retains the timing, units, source, quality flags, and correction history needed to interpret the record later.
4. **Track the episode.** The digital twin shows recent evidence, coverage, current plan versions, personal trends, and available model assessments. A separate worker computes assessments as eligible data arrives. If a configured workflow condition is met, it can open a review case linked to the evidence.
5. **Follow up.** An evidence investigator can propose a missing fact and a focused question. A durable case can wait for a reply across restarts. The patient’s reply is stored verbatim and can receive a separate, cited interpretation. The clinician reviews the evidence and records the decision. Recurring reminders stop at the end of their approved schedule. A course review can prompt a clinician to decide whether a new plan should be approved.
6. **Ask and revisit.** In one chat a clinician can ask for their patient list, look for a symptom report on a date, compare readings across open episodes, or investigate one episode in depth. Responses include structured evidence for the client to render. Reopening the chat restores its saved turns and cards, subject to current access.
7. **Close the episode.** Closure records the outcome and cancels active schedules and unsent reminders. The episode retains its history for subsequent review.

## Technical implementation

```mermaid
flowchart LR
    Host[Medical app or local demo] --> API[FastAPI]
    API --> PG[(PostgreSQL)]
    API --> Graph[(Neo4j)]
    API --> Gemini[Gemini]
    API --> Redis[(Redis connection and health)]
    PG --> Workflow[Workflow and graph worker]
    Workflow --> PG
    Workflow --> Graph
    Workflow --> Gemini
    PG --> Forecast[Forecast worker]
    Forecast --> Runtime[Local model runtime]
    Forecast --> PG
    API --> Metrics[Prometheus metrics]
    API --> Logs[JSON logs]
    Workflow --> Logs
    Forecast --> Logs
    Logs --> Loki[Alloy and Loki]
    Metrics --> Grafana
    Loki --> Grafana
```

### Technology and purpose

| Technology | Why it is here |
|---|---|
| **Python, FastAPI, Starlette, Uvicorn** | Async HTTP API, dependency injection, multipart uploads, ASGI middleware, and generated OpenAPI with Swagger and ReDoc. `pyproject.toml` supports Python 3.11 and later. The Windows startup guide uses 3.13 and the API image uses 3.12. |
| **Pydantic and pydantic-settings** | Typed request, response, tool, and model-output contracts. Environment-driven settings validate limits and hold credentials as `SecretStr`. |
| **SQLAlchemy async, asyncpg, Alembic** | Relational models, connection pooling, transactions, and repeatable PostgreSQL schema revisions. The app uses asyncpg for domain data. |
| **psycopg and `langgraph-checkpoint-postgres`** | A separate async PostgreSQL client for LangGraph checkpoints. The Windows selector event loop is configured for psycopg compatibility. |
| **Neo4j async driver and Cypher** | Traverses episode relationships and indexes searchable summaries. Neo4j stores both graph relationships and embeddings. |
| **redis-py asyncio client** | Optional Redis connectivity with `REDIS_URL`, socket timeouts, health checks, and lifecycle management. Redis currently has no application cache or queue consumers. |
| **LangChain, LangGraph, Google Gemini** | LangChain exposes typed Python tools to a shared `ChatGoogleGenerativeAI` model. LangGraph drives agent execution and persists the separate case pause/resume workflow. Gemini also handles prescription extraction via a direct multimodal call. |
| **SQLGlot** | Parses model-generated PostgreSQL queries into an expression tree, applies an allowlist, and regenerates SQL before execution under a restricted role. |
| **FastEmbed and ONNX Runtime** | CPU sentence embeddings without importing the forecast runtime. The default model is `sentence-transformers/all-MiniLM-L6-v2` with 384 dimensions. |
| **python-multipart and PyMuPDF** | Upload handling and PDF parsing. Text-bearing pages contribute text and scanned pages are rendered to images for Gemini. |
| **PyTorch, Transformers, Hugging Face Hub** | Neural model experimentation, TorchScript export and inference, and provision of a pinned pretrained TimesFM checkpoint. These run in the model environment. |
| **NumPy, pandas, PyArrow, Matplotlib, Jupyter** | Numerical arrays, dataset preparation and Parquet I/O, evaluation plots, and executed notebooks. `nbclient`, `nbformat`, and `ipykernel` support notebook execution. `striprtf` supports research metadata inspection. |
| **uv and setuptools** | uv locks and installs environments from `uv.lock`. setuptools packages the `app` code. Development and research dependencies are optional extras. |
| **pytest, pytest-asyncio, HTTPX, Ruff** | Async tests, in-process HTTP tests, and lint checks for errors, imports, and Python modernization. |
| **Docker, Compose, Prometheus, Grafana, Loki, Alloy, Alertmanager** | An isolated API image and a separate local operations stack for request rates, queue backlog, logs, and operational alerts. |

### How an HTTP request moves through the code

`app/main.py` builds the app, attaches middleware and error handlers, loads the applicable `/api/v1` router, and opens clients in the FastAPI lifespan. `app/clients/container.py` shares clients within a process and closes initialized resources in reverse order, including after partial startup failures. Enabled services are checked during startup. The checkpointer sets up its own tables. Neo4j initializes graph constraints and search indexes. Gemini is configured if a key is present, with configurable model, token cap, reasoning level, and timeout. Startup constructs the client without sending a model request.

Routes in `app/api/v1/` validate payloads and obtain clients and sessions from FastAPI dependencies. Services in `app/services/` own domain logic and transaction boundaries. API models in `app/models/` define response shapes separately from the SQLAlchemy entities. I/O uses async clients, `async with` sessions, and awaited model calls. The embedding client and forecast worker use `asyncio.to_thread` for CPU or blocking runtime work. The workflow worker runs the domain-job and graph loops in an `asyncio.TaskGroup`, so a patient wait does not tie up a web request or stop graph processing.

| API area | Responsibilities |
|---|---|
| **Health and observability** | `/api/v1/health` reports liveness. `/api/v1/health/ready` probes enabled PostgreSQL, Neo4j, and Redis clients and reports disabled dependencies. `/metrics/` and `/metrics/queues` expose operational metrics. |
| **Patients and episodes** | Create and find patients, open and list episodes, fetch episode details, and close episodes with an outcome. |
| **Observations and reports** | Submit batches of up to 1,000 observations, retrieve an ingestion receipt, list readings and reports, apply observation corrections, and read a timeline and coverage. The batch writes measurements during the request. Forecasting and graph updates follow asynchronously. |
| **Prescriptions and care plans** | Upload PDF, JPEG, PNG, or WebP and retrieve the original file. Build a draft, edit and version plans, list plan history, and approve a specific version. |
| **Cases and reminders** | Open/list cases, post replies and decisions, read investigation/evidence/question/review views, and complete clinician review. Schedule and acknowledge reminders, set subscription, and list the subscribed feed. |
| **Semantic retrieval** | `/api/v1/clinician/search` discovers candidates. Episode routes refresh search summaries, build an evidence pack, answer bounded questions, and return a pre-visit brief. |
| **Digital twin** | Episode snapshot, per-signal history, individual forecast assessment, subsequent outcome, and evaluation by model version. |
| **Authenticated clinician assistant** | `/api/v1/assistant/query`, chat list and reopen, linked record lookup, and explicit forecast enqueue. See the [doctor chat flow](#doctor-chat-and-multi-agent-tool-calling). |

`ENVIRONMENT=production` selects the router with authenticated assistant and health endpoints. The older CRUD, case, reminder, and RAG routes are available in development/test mode for local workflows and do not share the assistant’s clinician authentication. Metrics are mounted separately from this router switch. Production mode is the name of this routing configuration. The local setup does not establish readiness for deployment with patient records.

### Record and schedule rules

- **Observations and time.** The ingestion service compares source IDs within a patient and source, treats an identical replay as a replay, and rejects a conflicting payload. UTC event and receipt times are separate. Offsets, measurement units, source/device IDs, time precision and quality flags remain available. Corrections save previous and corrected values plus a reason. Patient reports preserve original wording and can provide a date without an invented clock time. A corrected treatment-start report links to the one it supersedes.
- **Prescription and plan safety.** Uploads are bounded by size, type signatures, and a PDF page limit. The extraction prompt requests explicit source quotes and page numbers for fields. Missing, conflicting, or unsupported fields stay unresolved. The service stores the original privately under `var/prescriptions`, plus a hash and extraction/model/prompt metadata in PostgreSQL. It rechecks the episode when saving and removes a newly written file if the transaction fails. Plan versioning keeps drafts editable and approval explicit. Approval records provenance and effective time, rejects stale versions, and supersedes prior effective instructions as appropriate.
- **Reminders.** Approval materializes validated daily or weekly schedule specifications, including local time, zone, weekdays, occurrence bounds, and quiet hours. The worker expands up to 14 days ahead, refreshes after 7 days where needed, and caps one expansion at 250 occurrences. An occurrence key prevents duplicates on retries. The delivery job rechecks the plan, episode, and schedule before writing a simulated delivery. Due items appear in the subscribed feed. The system has no SMS/push integration or inferred missed-dose tracker. Finite medication courses can create a clinician review case after the end date. Extension depends on fresh clinical approval.

## Doctor chat and multi-agent tool calling

### Responsibilities and tool flow

The doctor sends a natural-language question with an optional chat session and optional episode. The main agent sees tool descriptions and chooses a sequence of calls as evidence comes back. There is no fixed intent classifier, keyword list, or catalogue of possible doctor questions. A question is answerable to the extent that the authorized views and tools contain the relevant data and the agent can finish within its budgets.

| Agent or role | Tools and responsibility |
|---|---|
| **Main clinician agent** | `ask_records`, `read_episode_twin`, `read_forecast_history`, `read_episode_graph`, and `investigate`. Resolves context, delegates focused questions, and composes the final response using validated evidence. |
| **Shared Data Agent** | Runs behind `ask_records` for either the main agent or scoped investigator. `describe_schema` reads details of visible views, `run_sql` retrieves facts via constrained SELECT, and `query_graph` retrieves bounded episode links through the authorized graph tool. Receives the clinician’s local clock for questions about yesterday or a particular date. |
| **Delegated episode investigator** | Runs behind `investigate` with a concrete episode ID and a focused question. Can use `ask_records`, `read_episode_twin`, `read_forecast_history`, and `read_episode_graph` within that episode. Returns cited findings, uncertainty or missing evidence. The main agent can investigate separate episodes independently. |
| **Durable case investigator and reply interpreter** | Used by the workflow worker for a case review and after a patient response. These are separate from chat delegation. The case investigator has fixed tools for episode evidence, evidence Q&A, graph context, twin/forecasts, a pre-visit brief, and cohort search when enabled for that context. The reply interpreter reads the original reply and episode context, summarizes it, and proposes a next step for clinical review. |

For example, the main agent can delegate “show my open episodes with a heart rate reading over 110 bpm yesterday” to the Data Agent. The Data Agent can join visible patients, episodes, and observations, convert the clinician’s date into a time window, and return matching values and source IDs. For “find my patient who reported heart pain on December 11,” it can query the original report text and the reported occurrence date. For a question about whether sleep changed after a corrected start date, the main agent can ask an investigator to compare the original report, the superseding report, and observed sleep. The model can request clarification if the year, patient identity, or meaning of “high” cannot be resolved from the question and the records.

### How the Data Agent discovers and reads the database

The clinician’s bearer token is matched against a stored SHA-256 hash. Patient grants and any selected episode determine scope. The service snapshots visible patient IDs at turn start, intersects that snapshot with active grants during reads, and rechecks access before saving a response. Chat retrieval checks ownership and membership of the saved cohort. Revoking access can hide the whole affected transcript, even if a particular response cited only some patients in that cohort. A caller-supplied clinician reference does not set identity.

The Data Agent receives live metadata from `information_schema` and PostgreSQL catalog comments (`obj_description` and `col_description`). Those comments explain fields such as observation time, report time, and model computation time. Alembic migrations maintain the `clinical_read` views and their descriptions as schema changes. The views cover patients, episodes, observations, observation corrections, reports, plan versions, prescription extraction metadata, cases, replies, decisions, accepted investigation output, reminders, and forecasts. The agent does not need prompt edits just to rediscover an updated view definition or column description. A new base table becomes available to the agent only after a scoped view exposes it.

SQLGlot accepts one SELECT or supported set operation over discovered views, permits bounded query composition such as joins, aggregation, nonrecursive CTEs, and permitted functions, and rejects unsupported expressions. It qualifies clinical views and executes regenerated SQL inside a read-only transaction with the `ahm_clinician_reader` role, a restricted search path, and a 2.5 second statement timeout. Database views enforce the caller’s grants and episode scope. Tool results are limited to 50 rows and a payload budget, with truncation signalled. Neo4j reads use fixed episode Cypher. The app checks the episode in PostgreSQL and verifies returned linked record IDs against their scoped SQL views. The model never executes arbitrary Cypher.

### Evidence, chat memory, and limits

Both chat agents return structured findings through a Pydantic schema and LangChain’s `ToolStrategy`. Tool results become `records`, `twin`, `forecast_history`, or `graph` blocks with IDs, source data, and an episode when applicable. The application validates that cited IDs resolve to blocks or source IDs returned in those blocks. The investigator can cite only blocks obtained through its own tools. The main agent can reuse validated investigator findings if its own draft fails to produce supported findings. When evidence is available but synthesis fails, the API can return records and mark the answer partial. Citation validation establishes provenance and access. It does not prove that every interpretation is clinically correct.

The response includes `session_id`, `status`, `answer`, `citations`, `blocks`, and `prompt_version`. `clinician_chats` stores the full displayed transcript as JSONB, including the returned evidence payloads. The next model turn receives up to six recent prior turns, filtered for a selected episode. A PostgreSQL advisory transaction lock prevents concurrent edits to the same chat. The bounded loop permits up to four data delegations, ten SQL executions, and two investigations per turn, with recursion and time limits at each agent invocation. Prompts treat notes and tool results as data, prohibit invented thresholds or medical advice, and distinguish observations, patient reports, and forecasts.

Agents read model results through the twin, forecast history, or SQL. They have no direct PyTorch or TimesFM tool. `POST /api/v1/assistant/episodes/{episode_id}/forecasts/{signal}` is a separate scoped operation for a client to request a fresh assessment for an open episode. It returns `202` and reports pending if the signal already has unfinished work.

These contracts let a future dashboard restore a chat and render tables, evidence links, and chronological or graph views inline. Each evidence source carries its own timestamps and meaning. The graph card represents bounded direct relationships, so a dashboard that wants deeper chronology should combine the links with SQL-backed records and their timestamps.

## Durable workflows and persisted LangGraph

1. A case is created manually or by an eligible monitoring or medication-course rule. The case and its `case.start` job live in PostgreSQL, with audit and projection events where applicable.
2. `scripts/run_worker.py` claims jobs using `FOR UPDATE SKIP LOCKED`. Workflow jobs use a 30 second renewable lease. A persisted worker ID and attempt count stop an expired owner from completing a newer claim. The worker retries failures with backoff and records terminal failures as dead-letter jobs.
3. The case start handler can run the evidence investigator and persist a `case_investigations` row with prompt/model provenance, evidence IDs, output, guard status, and reasons. It invokes a small typed LangGraph `StateGraph` under the case’s `thread_id`. The `wait_for_patient` node calls `interrupt()`, so the state goes to `AsyncPostgresSaver` and the process can exit. The case becomes `waiting_patient`.
4. A reply API call stores the original message and enqueues `case.resume`. The worker loads the checkpoint and resumes with `Command(resume=...)`. It checks existing state to recover cases where the graph progressed before the domain status updated. It can run the reply interpreter, persist its guarded summary, and set the case to `waiting_clinician`.
5. The clinician sees the case, question, raw reply, eligible sources, and recorded investigation result. The clinician decides whether to resolve it, monitor it, or request follow-up. The model’s interpretation does not apply a treatment change or make the clinician decision. Urgency interpretation is prompted to refer to an explicit rule, and the result is for review.

The older episode-only orchestrator in `app/services/agents/orchestrator.py` uses a PostgreSQL checkpoint thread keyed by clinician reference, episode, and session. It is available as a service and exercised in tests. The current `/assistant/query` route uses the authenticated main agent and `clinician_chats` instead. The current chat stores displayed turns, the durable case graph stores resumable execution, and the older orchestrator stores agent state. These are distinct persistence paths.

## Databases, caching, and retrieval

### PostgreSQL is the system of record

| Record group | Tables and purpose |
|---|---|
| People and scope | `patients`, `episodes`, `clinicians`, `clinician_patients`, `clinician_chats`. The relational links control ownership, assignment, episode boundaries, and transcript access. |
| Measured and reported evidence | `observations`, `ingestion_jobs`, `observation_corrections`, `patient_reports`. Event time, receipt time, original data, and corrections support timelines and reproducible evidence. |
| Care instructions | `care_plans`, `care_plan_versions`, `prescription_documents`. Versions retain approval and effective periods. Documents retain extraction metadata and a path to the original file. |
| Follow-up and delivery | `workflow_cases`, `workflow_jobs`, `workflow_case_replies`, `workflow_case_decisions`, `case_investigations`, `reminder_schedules`, `reminders`, `notification_deliveries`, `reminder_acknowledgments`. These record state, actions, delivery receipts, and clinician decisions. |
| Inference, projection, and audit | `forecast_jobs` stores queued requests and completed assessments. `graph_outbox_events` stores pending projection changes. `audit_events` stores domain actions with resource and request IDs. LangGraph manages separate checkpoint tables in PostgreSQL. |

PostgreSQL constraints, foreign keys, uniqueness, row locks, JSONB and indexes support flexible observations and responses without losing relational membership or stable IDs. The migration chain covers the original patient/episode foundation through timing provenance, graph retries, durable workflows, clinician views, and the turn scope snapshot. Its current repository head is `c11c1a000002`. Run schema migrations as a separate step with `alembic upgrade head`. The clinician access migration needs permission to provision the reader role and grant the application account membership.

### Neo4j is a rebuildable projection

Domain writes commit their outbox events alongside the PostgreSQL records. The graph loop processes events in batches, reads the authoritative episode, and uses Cypher with stable IDs to rebuild its projected links. The graph connects patient to episode, episode to observation/report/plan/document/case/reminder, plan to versions, document to generated plan, reminder to approved version, and case to replies and decisions. `SearchSummary` nodes are attached to patients and episodes. Relational joins and history remain available in SQL when a graph update falls behind or graph reads fail.

The outbox uses claim state, lease expiry, bounded retries with backoff, and dead-letter status. Graph writes run in transactions, with SQL locks coordinating projection and rebuild. `scripts/project_graph.py` can drain or rebuild the projection. Rebuilds target nodes owned by this application and preserve new outbox work created during the rebuild for subsequent processing. A graph relationship is evidence of a projected link. The current chat checks the corresponding SQL record before showing it.

### What is embedded and where RAG is used

The semantic discovery path builds bounded patient and episode summaries from eligible observations, original patient reports, and approved plan facts. The summaries retain source IDs and are produced from record templates. Identity tokens are reduced in text before embedding, which is not a general de-identification guarantee. Each Neo4j `SearchSummary` revision stores its text, IDs, projection/model metadata, active flag and MiniLM vector. A hash of content, source IDs, model and summary version allows unchanged vectors to be reused. The model files are cached on disk under `var/embeddings`. Raw documents and full chat transcripts are not embedded by this path.

Retrieval combines PostgreSQL identity and structured filters with Neo4j cosine vector search and full-text search. It rechecks candidate source IDs and eligibility in PostgreSQL, then regenerates evidence explanations from the qualifying records. It accounts for ambiguous name matches, measurement ranges, time windows, stale projections, and limits. This serves the explicit discovery endpoints and the case agent’s cohort search tool where that tool is enabled. The authenticated general chat uses live scoped SQL for open-ended record retrieval and text search, alongside its twin and graph tools. It does not automatically search the semantic index for every chat turn.

Evidence packs and pre-visit briefs are a related but separate SQL-backed path. They account for what was known by `known_by` and what occurred by `as_of`, restore pre-correction measurements as needed, and resolve applicable plan versions and treatment-start corrections. The evidence pack caps each source type at 500 and reports truncation. Historical case state is not reconstructed, so a historical brief omits it with a warning. The bounded episode Q&A abstains without qualifying source support.

### Caches and local storage

Redis is configured and pinged when enabled. There are currently no Redis reads or writes for chat state, data caching, locks, reminders, or model jobs. SQL provides durable jobs and locks, and Neo4j stores search vectors. The process caches settings and loaded models, reuses unchanged embeddings, and retains local model files. The API container’s named volume preserves files under `/srv/health/var`, including uploaded originals and the embedding model cache. Prescription metadata records a filesystem path, so migrating originals between host and container storage requires moving the files and reconciling existing paths.

## Machine learning and the digital twin

### Datasets and how each was used

| Dataset | Implemented use and coverage |
|---|---|
| **Human Rhythms Fitbit** | Daily resting heart-rate summary, main sleep minutes, and steps. The prepared audit reports 97,925 rows across 166 people. Separate signal-specific windows fit the sleep and steps TCNs and benchmark all three tasks. |
| **Jaeb Loop Public Study extract** | Raw CGM feeds the overnight glucose models. The preparation audit reports 1,448,214 hourly values across 850 participants. The initial target inventory has 138,341 training, 40,206 validation, and 24,033 test target nights per hour, before final matched-window restrictions. Insulin basal and bolus data were audited as context and are not features in the exported models. |
| **TOLIFE Clinical Study A v2** | Use manifest dates and quality flags, `BRI.csv` for nightly breathing rate and `PEI.csv` for session SpO₂. Audit reports 3,271 observed rows across 69 people after processing, from a release with 86 kits. Fits the respiratory hybrid and evaluates separate SpO₂ routes. Only two distinct eligible future COPD events in two people remained under the retrospective endpoint, so there is no trained COPD event classifier. |
| **BarKA-MS Fitbit and clinical CSVs** | External evaluation and clinic/home replay using participant IDs and study phases. The steps transfer comparison uses 44 held-out people and 1,945 windows. Model fitting for this comparison uses Human Rhythms. Fatigue is a milestone report, and measured HR here differs from the Fitbit resting HR summary used in the main benchmark. |
| **Cuff and additional samples** | Paired cuff readings exercise ingestion and display. This project does not fit a BP model. Tidepool, BIDMC, Dexcom and food-log samples are supplementary inventory, outside the selected model training. The generic root `train.parquet` and `test.parquet` are excluded because provenance is unconfirmed and the audit found 169 identities shared across them. These are different from the prepared research partitions. |

Raw files and `data/prepared_v2` outputs stay outside Git. `01_data_exploration.ipynb`, `explore_data.py`, `prepare_data.py`, and `coverage_report.py` inspect raw data, summarize coverage and source quality, prepare Parquet, and generate evaluation/replay inputs. Missing or conflicting points are dropped from scored targets and gaps are preserved rather than imputed. Fitbit steps require at least 960 observed minutes and positive activity. Glucose uses participant roster offsets as a fixed local-time approximation, with six complete midnight-to-06:00 hourly means and at least ten unambiguous five-minute slots per raw hour. TOLIFE breathing and SpO₂ retain their documented study-day and session semantics. The cohorts are independent. The app can display their model outputs together when the same real patient supplies their own readings for each signal.

### Training, model choice, and evidence

Human Rhythms and Loop use deterministic participant hash splits with expected proportions of 70% train, 20% validation, and 10% test. TOLIFE assigns participants to five folds and rotates the test and validation folds in research comparisons. Neural models train only on training people with scaling fit on training data. Validation participant-average MAE selects forecast models and hyperparameters, while validation F1 selects persistence models. The export run compares two learning rates over up to four epochs for the applicable neural routes. BarKA is an external steps check. The research reports include MAE, RMSE, direction, interval coverage and width where applicable, and precision, recall, accuracy, and F1 for a measurement-based persistence proxy. The proxy is whether a third reading stays on the same side of a fixed personal band as the preceding two. Overlapping windows and prior inspection of the holdouts limit what the results establish.

- **Latest reading, historical median, Kalman and local linear trend** give simple reference models. The shipped Kalman route does local-level smoothing over measurement order. The displayed personal trend calculation separately accounts for elapsed time.
- **Temporal convolutional network (TCN)** learns short temporal patterns with a compact convolution model and can output a joint six-hour glucose profile. Sleep, steps, and glucose selected it for point forecasts.
- **State-space Transformer** is a custom hybrid. It learns a stable diagonal recurrence, combines recurrent states and raw observations in a 16-dimensional representation with learned positions, and applies a two-head Transformer encoder with a residual output. The respiratory point forecast and glucose persistence use it.
- **TimesFM 2.5 (200M)** is a pretrained time-series foundation model. The zero-shot benchmark evaluates the frozen checkpoint. The later LoRA experiment freezes the backbone and adapts the point projection with rank eight using up to 8,192 training windows per task/fold and one pass. The adaptation helped some point estimates but did not replace the validation-selected routes. The export uses frozen TimesFM for sleep and SpO₂ persistence, with distinct models for their point forecasts.

| Runtime signal and dataset | Point forecast output | Persistence output |
|---|---|---|
| `heart_rate_summary` · Human Rhythms | Latest reading as the next-day reference | Latest reading |
| `sleep_summary` · Human Rhythms | TCN predicts next-day main sleep minutes | Frozen TimesFM estimates the next value used to assess persistence outside the personal band |
| `steps` · Human Rhythms | TCN predicts next-day steps | Latest reading |
| `glucose_hourly` · Loop | Joint TCN predicts six hourly values for the next overnight profile | State-space Transformer estimates values used to assess persistence |
| `breathing_rate` · TOLIFE `rf_mean` | State-space Transformer predicts the next-day breathing-rate summary | Latest reading |
| `spo2` · TOLIFE `PEI` | Kalman local level predicts the next eligible session | Frozen TimesFM estimates the next value used to assess persistence outside the personal band |

The worker serves both a **point forecast** and a **persistence estimate** for each signal. They use the same seven eligible observations but answer different questions. The point forecast predicts the target value at the signal’s horizon. The persistence model supplies a value that the monitoring logic checks against the person’s band and prior departures. For sleep, TCN predicts tomorrow’s duration while TimesFM supplies the value for that persistence check. TimesFM therefore is used by the current API, but only for sleep and SpO₂ persistence. It is not the selected point-forecast model for any current API signal. “Latest reading” and Kalman are runtime model routes too, so not every route is a trained neural network.

#### Held-out results for the exported models

| Signal | People / windows | Point MAE | Point RMSE | Persistence accuracy | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Resting heart rate | 13 / 2,270 | 1.19 bpm | 1.47 bpm | 92.8% | 88.0% | 100.0% | 0.936 |
| Sleep | 13 / 2,023 | 67.25 min | 88.52 min | 94.3% | 54.5% | 92.0% | 0.685 |
| Steps | 15 / 2,752 | 3,837.75 steps | 4,992.44 steps | 91.4% | 67.8% | 100.0% | 0.808 |
| Overnight glucose | 104 / 23,947 | 1.87 mmol/L | 2.55 mmol/L | 93.5% | 64.8% | 82.8% | 0.727 |
| Breathing rate | 7 / 73 | 0.98 breaths/min | 1.34 breaths/min | 97.3% | 89.5% | 100.0% | 0.944 |
| SpO₂ | 11 / 441 | 1.18 pp | 1.34 pp | 91.8% | 62.1% | 100.0% | 0.766 |

MAE gives each participant equal weight. RMSE pools errors across predictions and gives larger errors more weight. `pp` means percentage points. Accuracy, precision, recall, and F1 score whether a third reading continues two departures on the same side of a personal band. Accuracy includes negative examples. For example, sleep reached 94.3% accuracy while only 54.5% of predicted continuations actually occurred. The breathing-rate row represents just seven people. These are research metrics on measured signals.

The respiratory and SpO₂ rows reflect the export evaluation. The matched comparison reports pooled research folds separately. The BarKA rehabilitation comparison recorded 1,960.90 steps MAE for Kalman and 1,982.08 for TCN across 44 people and 1,945 windows. The bundle includes the BarKA Kalman route for external evaluation. See the [export metrics](models/forecast/test_metrics.csv), [matched comparison](docs/matched_model_results.md), and [fine-tuning report](docs/final_model_selection.md).

### Model serving and replay

`07_final_model_export.ipynb` trains and selects the final neural weights, plots diagnostic metrics, writes five TorchScript files and a 13-route manifest, and loads the exported routes for an offline check. The preceding notebooks cover exploration, zero-shot TimesFM, baselines, personal monitoring, matched models, and bounded fine-tuning. The two `06_timesfm*` notebooks are experiment records using the shared tuning script. The manifest specifies model name, input shape, unit and file where required. The loader takes finite inputs shaped `[batch, 7, channels]` in chronological order, with one channel for scalar signals and six for glucose. The TorchScript artifacts are tracked with the repository. The larger TimesFM directory is ignored. The runtime provisions the pinned Hugging Face checkpoint when it is first needed and caches the loaded instance per worker.

`scripts/run_forecast_worker.py` polls PostgreSQL independently of HTTP. It can use CPU or CUDA and run the model in-process or delegate via `--model-python` to a persistent subprocess that exchanges JSON over stdin/stdout. This supports a separate `pygpu`-style environment with matching Torch, Transformers and NumPy versions. It selects the bundle using `FORECAST_MODEL_BUNDLE`; selecting an older trusted bundle and restarting rolls back future inference without rewriting prior assessment versions. Custom weights are identified by artifact hashes and TimesFM by its pinned revision. Both model roles can fail independently, and an assessment can report partial or unavailable results. Worker-level inference errors have bounded retry behavior. The API image does not contain research dependencies or forecast weights, and serving the doctor’s reads does not require loading them in FastAPI.

New measurements queue signal-specific jobs in the same transaction as the ingestion. Measurement corrections can enqueue a new assessment. The worker consumes due jobs with `FOR UPDATE SKIP LOCKED`, reads eligible history, and publishes the result into `forecast_jobs`. It polls when idle, so this is asynchronous near-real-time processing with processing lag visible to the client. The checked-in replay script submits timestamped CSV observations to the real ingestion endpoint, can pace or batch events, and optionally waits for each forecast backlog to drain. There is no continuous vendor connector or public streaming event endpoint in this repository.

### What the twin actually contains

The digital twin is a longitudinal view of an episode assembled from SQL, projected relationships, and versioned assessments. It provides the current plan, evidence samples, counts and observation summaries by unit, report and correction counts, graph readiness and pending events, latest completed assessment per signal, and pending signals. An unavailable graph can still yield a SQL-backed twin.

| Twin API path relative to `/api/v1/episodes/{episode_id}` | What the response shows |
|---|---|
| `GET /twin` | Current episode view and latest completed assessment per signal. |
| `GET /twin/signals/{signal}` | Bounded history with `from`, `to`, and `limit`. The date filter applies to observation time for readings and queue time for assessments. |
| `GET /twin/assessments/{assessment_id}` | One completed assessment and exactly which inputs and model versions it used. |
| `GET /twin/assessments/{assessment_id}/outcome` | Later eligible readings and error where there is a matched target. |
| `GET /twin/signals/{signal}/evaluation` | Recent outcome coverage, MAE, and mean signed error grouped by model version. |

For inference, the worker chooses a single series consistent in source, device, and unit, excludes flagged values and coarse timestamps, and uses unambiguous daily or session observations. Glucose accepts eligible hourly readings or aggregates complete raw CGM windows using local offsets. Fewer than seven eligible measurements returns `insufficient_history`. The first seven eligible measurements establish the personal median and a band based on scaled median absolute deviation. The displayed trend updates a local level with elapsed time. The latest seven values feed the model. Same-side departures require consecutive evidence after warm-up within the signal’s gap allowance, with a seven-day allowance for SpO₂ and one day for the other signals. A predicted continuation is separately flagged when the persistence estimate stays beyond the same side of the band. The personal band is a statistical reference for that series.

Every ready assessment can identify the inputs and original observation IDs, source/device, evidence cutoff, when the record was known, computation time, target horizon, units, request ID, outputs and model versions. The target is the next day, the next six-hour overnight profile, or the next observed SpO₂ session. No numeric prediction is substituted when evidence is insufficient. A sufficiently sustained departure or predicted continuation can trigger a deduplicated `evidence_review` case if the episode is open and the worker finds an applicable approved plan. The case worker then handles the evidence and reply loop. The trigger is not a medical alert threshold or an emergency delivery channel.

For evaluation, the outcome endpoint matches later eligible readings from the original episode, source, device, signal and unit to the forecast targets. It preserves the original assessment, distinguishes observed, pending, missing, retrospective and unavailable outcomes, and calculates absolute and signed error where possible. Prospective evaluation excludes daily or overnight targets that had already begun when the forecast was issued. The signal evaluation aggregates a bounded set of outcomes by model version and avoids scoring the same observed target more than once per version. A future UI can use these contracts to show observed and forecast series separately, mark corrections and evidence cutoffs, and display current processing or model availability.

## Code quality, testing, and delivery

The code separates HTTP contracts, business rules, dependency clients, database schemas, and background processes. It uses small typed contracts at inputs and outputs, explicit session lifetimes and transaction boundaries, and predictable error envelopes with `error.code`, `message`, `details`, and `request_id`. Validation errors expose locations and types without input values. Known conflicts get explicit status codes, and unexpected failures get a generic response. The domain code uses idempotency keys for replays and schedules, constraints for identity and membership, immutable forecast results, versioned clinical plans, and recovery rules for jobs. Heavy research dependencies are isolated from the API build.

| Verification layer | What it exercises |
|---|---|
| **Unit and in-process API tests** | Input and time validation, safe errors and log fields, provider setup without a network request, tool contracts and citation validation, allowed query grammar, report/observation correction, prescription extraction mapping, and monitoring math. |
| **Local service integration** | `RUN_INTEGRATION_TESTS=1` gates tests with actual PostgreSQL, Neo4j, and Redis. Test fixtures use isolated schemas and uniquely identified graph records. Coverage includes cross-clinician scoping, chat restore/revocation, graph staleness and restart, real embeddings, job claims and retries, LangGraph checkpoints, reminder idempotency, and forecast outcomes. Provider behavior is commonly substituted in the automated suite for deterministic cases. |
| **Live acceptance scripts** | `check_llm` confirms provider/tool calls, `check_phase8` demonstrates retrieval, `check_phase15` runs a fictional episode through extraction, approval, a real forecast worker, check-in, reminder delivery and closure. `check_clinician_chat` exercises real assistant queries with assigned and out-of-scope fictional patients. These are distinct from the unit suite. |
| **Model verification** | Export notebooks retain plot and metric outputs. The serving phase compares outputs with the offline bundle on real held-out replays and exercises inference independently of the API process. |

The [tracker](docs/tracker.md) and [phase reports](docs/phase_reports/) contain historical verification. Phase 15 recorded a completed fictional episode with live Gemini, a real TCN artifact, the databases and both workers. The clinician assistant returned a cited answer, while some case investigator and reply interpreter outputs failed the citation guard in that run. The original reply remained available. The Docker smoke covered actual readiness, OpenAPI, metrics, authorized record retrieval and cross-doctor denial. These checks demonstrate local behavior on the exercised paths. The document is based on source and recorded results.

### CI/CD and Docker

There is no checked-in CI workflow, release pipeline or deployment configuration in the repository. The build inputs and manual gates are available now. They are `uv.lock`, Ruff, pytest, Alembic revision checks, the live acceptance scripts, and the Docker build/readiness check. The recorded local acceptance and Docker verification are separate from automated CI or CD. No registry publishing, remote rollout, migration pipeline, or deployment rollback is configured here.

The multi-stage Dockerfile installs locked runtime dependencies with uv and runs Uvicorn as UID/GID `10001`. `.dockerignore` allowlists the code, migration files and build inputs, keeping `.env`, datasets, local uploads and model artifacts out of the build context. `compose.yaml` starts just `api`, binds port 8000 to loopback by default, injects `.env.docker`, checks readiness, and mounts the persistent `api_data` volume. PostgreSQL, Neo4j, and Redis have separate lifecycles. Docker Desktop can reach services published on the host through `host.docker.internal`. The workflow worker, forecast worker, and monitoring stack are also started separately. The [README](README.md) covers the two API startup methods. The [Phase 11 report](docs/phase_reports/phase-11.md) covers the model worker and replay.

## Logging, request correlation, and monitoring

| Layer | Implementation |
|---|---|
| **Application logging** | Python logging writes JSON to stdout with UTC timestamp, severity, logger, message and request ID. HTTP events add method, matched route template, status, and duration. Worker events can carry job type, outcome, signal and originating request ID. The formatter reports exception types. Application access/error logs exclude request and response bodies, credentials, query strings, raw URL paths, and exception messages. |
| **Correlation and audit** | ASGI middleware accepts a valid `X-Request-ID` UUID or creates one, propagates it in a `ContextVar`, and returns it in the response and error envelope. Jobs and audit writes can preserve the originating request ID across processes. Case and assessment rows retain their relevant model and evidence provenance. This is request correlation and domain audit. There is no configured distributed tracing exporter, LangSmith tracing, or per-tool span pipeline. |
| **HTTP metrics** | `prometheus-client` exposes `http_requests_total` and `http_request_duration_seconds`. Labels use method, route template and, for the counter, status code. Route templates bound metric cardinality. The registry is per API process. |
| **Queue metrics** | `/metrics/queues` queries PostgreSQL. Publishes due job count and age of oldest due job for forecast, workflow and graph queues. These report backlog without requiring direct access to worker processes. |
| **Operations dashboard** | `observability/local-compose.yml` runs Prometheus, Alertmanager, Loki, Alloy and Grafana. Prometheus scrapes HTTP and queue metrics. Alloy tails configured `.jsonl` files under `var/phase15-logs`, drops lines that are not shaped like JSON, and forwards logs to Loki. API/worker stdout needs to reach those files for this file-based setup. Grafana provisions both data sources and panels for due jobs, HTTP 5xx rates and application logs. |
| **Ops alerts** | Prometheus rules watch for an unreachable API or queue scrape, or a queue whose oldest due job exceeds 120 seconds, with a two-minute `for` period. Alertmanager targets a local test webhook on port 9089. These infrastructure alerts are separate from episode evidence-review cases. |

The local stack binds Grafana to port 3000, Prometheus to 9090, Alertmanager to 9093, and Loki to 3100 on loopback. Prometheus can use the host configuration or the Docker configuration for its API scrape target. The Phase 15 tracker records a loopback sample of 120 requests across readiness and twin reads with eight concurrent clients, no HTTP errors, 86.8 ms median and 233.3 ms p95. The sample excludes model calls and does not establish production throughput.

## Where to find each part

| Location | Contents |
|---|---|
| [`app/api/v1/`](app/api/v1/) and [`app/models/`](app/models/) | Route entry points, HTTP payloads, state/evidence models, and SQL tables. |
| [`app/services/`](app/services/) and [`app/services/agents/`](app/services/agents/) | Episode lifecycle, readings, prescriptions, plans, search, graph projection, schedules, model jobs, case workflows, prompt templates, and clinician chat. |
| [`app/clients/`](app/clients/) and [`app/core/`](app/core/) | Database, embedding, and LLM clients, plus lifecycle, event loop compatibility, errors, request correlation and logging. |
| [`migrations/`](migrations/) | PostgreSQL schema history, indexes, constraints, and clinician-facing view definitions and comments. |
| [`machine-learning/`](machine-learning/) and [`models/forecast/`](models/forecast/) | Research scripts and executed notebooks, trained artifacts, model manifest, inference loader and metrics. |
| [`scripts/`](scripts/) and [`tests/`](tests/) | Worker entry points, seeded examples and replays, clinician administration, live acceptance, unit tests and local database integrations. |
| [`observability/`](observability/) | Local metrics, logs, Grafana, and alert configuration. |
| [`docs/tracker.md`](docs/tracker.md), [`docs/project_idea.md`](docs/project_idea.md), [`docs/research_notes.md`](docs/research_notes.md) | Current implementation tracker, original product intent, and research context. The tracker is the progress record. |
