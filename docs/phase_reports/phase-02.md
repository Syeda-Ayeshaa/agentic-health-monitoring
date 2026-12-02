# Phase 2 — Observation ingestion foundation

> Historical verification evidence for the dated scope below. Current status, remaining work,
> and phase numbering are maintained only in [the project tracker](../tracker.md).

Date: 2026-11-28 (Asia/Calcutta)  
Status: **VERIFIED** for the user-agreed observation-ingestion foundation. This was pulled forward from the original Phase 4 scope at the user's request; the original Phase 2 care-plan workflow remains unimplemented. See the sequencing note in [project tracker](../tracker.md).

## Implemented

- Added the PostgreSQL `observations` table through Alembic revisions `faa345f9acc4` and `d881780fb1f5`, with patient/episode FKs, observation-type and positive-value checks, provenance (`source`, `source_event_id`), measurement and arrival timestamps, numeric value/unit, and uniqueness on `(patient_id, source, source_event_id)`. The follow-up migration backfills patient IDs from existing episodes.
- Added atomic batch ingestion at `POST /api/v1/episodes/{episode_id}/observations/batches` (1–1,000 entries) for `glucose`, `insulin_delivery`, and `meal` events.
- Added chronological, paginated retrieval at `GET /api/v1/episodes/{episode_id}/observations` (`limit` 1–1,000; `offset` >= 0).
- Replaying an identical source event is idempotent and reports `duplicate_count`; reusing an event ID with different content returns `409 RESOURCE_CONFLICT`. Event IDs are scoped to a patient and source. A closed or missing episode rejects ingestion.
- Timestamps must include an offset; values must be finite and positive. Accepted batches and duplicate replays create request-correlated audit rows with counts only; observation values are not copied into audit details.
- No authentication or consent API/table was added. Continue using localhost and fictional data only.

## Live API verification

Started Uvicorn on `127.0.0.1:8014` with the configured PostgreSQL database. Readiness returned `ready`. Created a fictional patient and episode through existing endpoints, then used HTTP to:

| Scenario | Observed result |
|---|---|
| Ingest observation | `201`, `created_count=1`, `duplicate_count=0` |
| Replay same event ID/payload against another episode of the same patient | `201`, `duplicate_count=1` |
| List episode observations | `200`, record returned in chronological order |
| Unknown episode batch | `404` |
| Naive timestamp / negative value | `422` |
| Reuse event ID with changed value | `409` |

Direct SQLAlchemy reads after HTTP verification found persisted observation and `observations.ingested` audit rows. Earlier acceptance calls also exercised a two-record batch and exact same-episode replay. These counts include preliminary HTTP harness attempts; all used fictional data. Uvicorn was stopped after the checks.

## Commands and repeatable request shape

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

With a patient and open episode already created, submit:

```powershell
$body = @{
  source = 'demo-cgm'
  observations = @(
    @{ source_event_id = 'demo-reading-001'; observation_type = 'glucose'; observed_at = '2026-11-28T15:00:00Z'; value = 112.5; unit = 'mg/dL' }
  )
} | ConvertTo-Json -Depth 5
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/episodes/<episode-id>/observations/batches" -ContentType 'application/json' -Body $body
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/episodes/<episode-id>/observations"
```

## Verification

- Alembic upgrade applied `faa345f9acc4` and `d881780fb1f5`; `alembic check` reported no new upgrade operations.
- Regression suite: 12 tests passed.
- Ruff check and formatting passed; `pip check` reported no broken requirements.
- OpenAPI exposes both observation routes.

## Scope still open

This is not the full Phase 4 treatment timeline: no unit conversion, device metadata/quality flags, corrected-event history, patient reports, ingestion jobs, coverage calculation, late-data reconciliation, or future-time policy was implemented. Unit semantics remain source-provided and are not clinically interpreted. Observation ingestion still lacks authentication, authorization, and consent enforcement, so it is restricted to localhost/fictional development data. The original structured care-plan and approval workflow is also still unimplemented.
