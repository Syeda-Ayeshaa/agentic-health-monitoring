# Phase 7 — Durable cases, reminders, workers, and human waits

Date: 2026-11-30 (Asia/Calcutta)  
Status: VERIFIED for localhost and fictional data; reminder schedule activation is automatic after clinician approval.

## Implemented

- Added PostgreSQL tables for workflow cases, replies, decisions, leased jobs, reminder occurrences, simulator deliveries, and reminder acknowledgments. Applied Alembic revision `b7c2d30f91a4`.
- Added a LangGraph patient-reply workflow that interrupts while awaiting a reply. PostgreSQL `AsyncPostgresSaver` checkpoints use stable `case:{uuid}` thread IDs. The saver manages its own schema; Alembic ignores only its four owned tables.
- Added job claiming with `FOR UPDATE SKIP LOCKED`, 30-second leases, heartbeat updates, expired-lease recovery, bounded exponential retry, sanitized error type, and dead-letter handling.
- Added `scripts.run_worker`. It executes due case/reminder jobs and drains the existing Neo4j outbox when Neo4j is enabled.
- Added case create/read/reply/decision APIs. Replies are preserved, idempotent by client message ID, and enqueue durable graph resumption. Clinician decisions are stored separately and follow deterministic state transitions.
- Added one-shot reminder scheduling from a fully resolved instruction on an approved plan version. Scheduling requires an explicit due time and IANA timezone; optional quiet hours adjust the occurrence safely, including DST gaps. The worker rechecks that the plan is still effective before delivery.
- Added a local notification simulator with a unique delivery record per reminder. Acknowledgments are stored as `PatientReport` records and are idempotent; an unanswered reminder remains unconfirmed.
- Added a Windows Selector-loop factory for Uvicorn because psycopg async checkpoint connections do not support the default Proactor loop. Documented the API/worker commands in `README.md`.

## APIs

- `POST /api/v1/episodes/{episode_id}/cases`
- `GET /api/v1/cases/{case_id}`
- `POST /api/v1/cases/{case_id}/replies`
- `POST /api/v1/cases/{case_id}/decisions`
- `POST /api/v1/episodes/{episode_id}/reminders`
- `GET /api/v1/episodes/{episode_id}/reminders`
- `POST /api/v1/reminders/{reminder_id}/acknowledgments`

## Verification

- Live Uvicorn API calls against local PostgreSQL created a fictional patient/episode and case. A separate worker process started the case and checkpointed its patient wait. The worker exited; a reply arrived through HTTP; a new worker process resumed the same thread and moved the case to clinician review. The clinician decision and case readback passed.
- A plan reminder was scheduled by API, delivered by a separate worker through the simulator, and acknowledged through HTTP. The acknowledgment returned its linked patient-report ID; replay reused the same report. Replaying a reminder idempotency key returned the existing reminder.
- Recovery test marked a due job as processing under an expired lease. A new worker reclaimed it, delivered once, and completed it at attempt 2. Reusing a case message ID with changed text returned 409.
- `/api/v1/health/ready` and `/docs` returned 200. API process was stopped after acceptance.
- Quiet-hour tests covered cross-midnight adjustment and the New York spring DST gap. LangGraph interrupt/resume unit test passed.
- Regression suite: 30 passed. Ruff check and format check passed; `pip check` passed. Alembic current is `b7c2d30f91a4 (head)` and `alembic check` reports no new operations.

Commands:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --loop app.core.asyncio_compat:create_selector_event_loop
.\.venv\Scripts\python.exe -m scripts.run_worker
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m alembic check
```

## Limits

The notification channel is a local simulator, not a real delivery provider. Reminder occurrences are one-shot and require an explicit due time; free-text plan schedules are never parsed into a schedule. Quiet-hour policy is supplied per scheduled occurrence. Authentication and consent APIs remain out of scope by user direction; use localhost and fictional data only. The clinician/reply author fields are references, not authenticated identities. Real notifications, recurring reminders, telehealth connectors, and clinical policy evaluation were not verified.


## Scope clarification and completion (2026-11-30)

The user clarified that recurring reminders should be created automatically from explicit prescription/plan schedule fields after clinician approval. That extension is implemented and verified as summarized in the development plan above: explicit structured schedule fields, approval-triggered idempotent activation, bounded 14-day expansion jobs, timezone/DST and quiet-hour handling, plan-version supersession, and clarification state for incomplete schedules. The earlier one-shot reminder API remains supported. Phase 7 is complete for local fictional-data use; delivery is still simulated, and free-text schedule interpretation remains intentionally unsupported.
