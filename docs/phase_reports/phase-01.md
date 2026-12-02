# Phase 1 — PostgreSQL patient and episode foundation

> Historical verification evidence for the dated scope below. Current status, remaining work,
> and phase numbering are maintained only in [the project tracker](../tracker.md).

Date: 2026-11-28 (Asia/Calcutta)  
Status: **VERIFIED** for the user-directed local development scope.  
Scope: patient and episode persistence plus basic write audit. As requested, no authentication, user/tenant/assignment tables, consent API, or consent table were added.

## Implemented schema

- `patients`: UUID primary key, optional unique `external_ref`, required `display_name` (120 chars), creation/update timestamps.
- `episodes`: UUID primary key, patient foreign key (`RESTRICT` on delete), `open`/`closed` status check, timezone-aware `opened_at`/`closed_at`, version and creation timestamp. A check prevents closing before opening; `patient_id` is indexed.
- `audit_events`: UUID primary key, event/resource types, resource UUID, request UUID, JSONB details and occurrence timestamp. Patient and episode creation append an event in the same transaction. User-provided clinical content is not copied into audit details.

The migration is `faa8c008cbcf` and is managed by Alembic. It was applied to a new dedicated `agentic_health` database using the configured local PostgreSQL 19 service. The existing `postgres` database and its `public.test` table were not changed. `.env` now enables PostgreSQL and points at the project database.

## Implemented APIs

| Method and path | Behavior |
|---|---|
| `POST /api/v1/patients` | Creates a patient; duplicate non-null `external_ref` returns 409. |
| `GET /api/v1/patients/{patient_id}` | Reads one patient or returns 404. |
| `POST /api/v1/episodes` | Opens an episode for an existing patient; a missing patient returns 404. Supplied timestamps must include an offset. |
| `GET /api/v1/episodes/{episode_id}` | Reads one episode or returns 404. |
| `GET /api/v1/patients/{patient_id}/episodes?limit=50&offset=0` | Lists a patient's episodes, bounded to 1–100 rows per request. |

No `/me`, auth, or consent path appears in OpenAPI. These unauthenticated routes are for localhost-only fictional development data, as recorded in the README and updated development plan.

## Live API and database checks

Uvicorn ran against the real local PostgreSQL service at `127.0.0.1:8012`. Calls made through HTTP created a fictional patient and episode, read each back, and listed the episode. After stopping and restarting Uvicorn, both records were fetched again successfully. A direct database check confirmed both rows and exactly two associated audit events.

Other live results: duplicate patient external reference `409 RESOURCE_CONFLICT`; unknown patient on episode create `404 NOT_FOUND`; naive timestamp and out-of-range page limits `422 VALIDATION_ERROR`; unknown patient lookup `404 NOT_FOUND`; readiness returned 200 with PostgreSQL healthy. Correlation headers were returned by create calls. Repeated OpenAPI inspection confirmed no authentication or consent routes.

Representative calls to repeat with the app running:

```powershell
$patient = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/patients `
  -ContentType 'application/json' `
  -Body '{"display_name":"Fictional Patient","external_ref":"demo-patient-1"}'
$patient | ConvertTo-Json

$episode = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/episodes `
  -ContentType 'application/json' `
  -Body ('{"patient_id":"' + $patient.id + '"}')
Invoke-RestMethod -Uri ("http://127.0.0.1:8000/api/v1/episodes/" + $episode.id)
```

Migration and verification commands:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m pip check
```

Results: migration head `faa8c008cbcf`; no new upgrade operations detected; 10 tests passed; Ruff passed; all 52 Python files formatted; no broken requirements.

## Scope boundary

There is no authentication or per-patient authorization. The API is not suitable for exposing to a network or storing real patient data. Consent capture is omitted in this phase per the user's direction; consent requirements must be settled before introducing real clinical data integrations. No business Phase 2 work has started.
