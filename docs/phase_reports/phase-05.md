# Phase 5 — Observation ingestion, patient reports, and timeline

> Historical verification evidence for the dated scope below. Current status, remaining work,
> and phase numbering are maintained only in [the project tracker](../tracker.md).

Date: 2026-11-29 (Asia/Calcutta)
Status: VERIFIED for localhost and synthetic data.

## Scope delivered

- Extended Phase 2 batch observation ingestion with source-device labels, quality flags, bounded JSON metadata, reported time precision, original event offset, and received time.
- Added synchronous ingestion receipts with received, created, and duplicate counts.
- Added patient-reported events with original wording, structured details, exact timestamp or date-only event time, and explicit precision.
- Added an episode timeline that joins device/source observations and patient reports while preserving their different evidence types. Date-only reports carry a date and are not assigned an invented instant.
- Added episode coverage counts and first/last event instants per type. No cadence or medical threshold is inferred.
- Added correction history retaining prior/corrected snapshots, correction reason, and request ID.
- Added idempotent replay by patient/source/event ID. Same-payload replay returns existing records; a payload conflict is 409. Batch persistence is transactional.
- Preserved source values and units without conversion. `normalized_value`/`normalized_unit` remain empty until the dataset's actual dictionary and unit semantics are verified.
- Added timestamp provenance columns and a check constraint through Alembic migrations `91bc8e72a40d` and `a3f18e6b0c92`.

## API surface

| Method | Route | Purpose |
|---|---|---|
| POST | `/api/v1/episodes/{episode_id}/observations/batches` | Atomically ingest a bounded batch; return records and receipt counts. |
| GET | `/api/v1/episodes/{episode_id}/observations` | List source-preserving measurements. |
| GET | `/api/v1/ingestion-jobs/{job_id}` | Read the synchronous completed receipt. |
| POST / GET | `/api/v1/episodes/{episode_id}/patient-reports` | Create/list patient statements and structured reported facts. |
| GET | `/api/v1/episodes/{episode_id}/timeline` | Merge observations and reports with basis/precision metadata. |
| GET | `/api/v1/episodes/{episode_id}/coverage` | Count observations by type over a timezone-aware window. |
| POST / GET | `/api/v1/observations/{observation_id}/corrections` | Correct a current record and inspect correction history. |

## Live end-to-end verification

Used local Uvicorn on `127.0.0.1:8019` and the real `agentic_health` PostgreSQL database. A synthetic patient and episode were created over HTTP. The acceptance flow then:

1. Ingested glucose, insulin-delivery, and meal examples with different units, source device/quality metadata, and time precision.
2. Replayed the same events and observed three duplicates and zero new rows; read the successful ingestion receipt.
3. Created exact-time and date-only patient reports. Exact event offsets (`+05:30`, `-04:00`) survived database round trips; date-only reports had no fabricated exact timestamp.
4. Read the combined five-event timeline, coverage counts, and report list.
5. Corrected a glucose value and read the current record plus one previous/corrected audit snapshot.
6. Replayed an event ID with changed content and verified HTTP 409.

The API server was stopped after acceptance. No real patient data or dataset files were used.

## Automated and schema checks

- `python -m pytest -q`: **25 passed**.
- `python -m ruff check .`: passed.
- `python -m ruff format --check .`: passed.
- `python -m pip check`: no broken requirements.
- `python -m alembic current`: `a3f18e6b0c92 (head)`.
- `python -m alembic check`: no new upgrade operations.
- `git diff --check`: passed (Git emitted only the repository's standard LF/CRLF conversion notices).

## Limits and next phase

The receipt is synchronous and does not imply a background worker, retries, or queue. Data-quality counts do not imply complete sensor coverage. Unit normalization and dataset alignment remain unverified because the project has no authorized sample/dictionary. No consent/authentication boundary has been added per the project's localhost-only development scope. Phase 6 should add an idempotent Neo4j relationship projection and deterministic episode summary; PostgreSQL remains authoritative and bulk time-series data stays in PostgreSQL.
