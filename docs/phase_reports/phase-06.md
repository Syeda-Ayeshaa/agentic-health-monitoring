# Phase 6 — Neo4j digital twin projection

> Historical verification evidence for the dated scope below. Current status, remaining work,
> and phase numbering are maintained only in [the project tracker](../tracker.md).

Date: 2026-11-29 (Asia/Calcutta)
Status: VERIFIED for localhost and synthetic data.

## PostgreSQL and Neo4j responsibilities

PostgreSQL remains authoritative for patient/episode records, plan versions, source documents, full observations, patient reports, correction history, and projection events. Neo4j stores the connected relationship view and compact observation summaries. Observation/report text and bulk measurements are not copied into the graph. The API assembles sourced facts from PostgreSQL and reports graph freshness alongside them.

## Implemented

- Added a transactional `graph_outbox_events` table. Patient, episode, care-plan, prescription, observation, report, and correction writes enqueue graph work in their PostgreSQL transaction.
- Added stable-ID constraints and idempotent Neo4j `MERGE` projection for patients, episodes, plans and versions, prescription documents, observation references, and patient reports.
- Added outbox claim leases, `SKIP LOCKED`, retry counts, sanitized error type, and a terminal dead-letter state. Event processing is at-least-once; graph updates reconstruct an episode from PostgreSQL and are safe to repeat.
- Added bounded per-episode graph observation references (latest 100) and PostgreSQL-aggregated count/range/mean properties by type and unit. Original values and units remain separate.
- Added project-scoped rebuild that clears only nodes bearing the app's projection marker, reconstructs from PostgreSQL, and marks outbox work reconciled. It does not clear unrelated graph nodes.
- Added `GET /api/v1/episodes/{episode_id}/twin`. The deterministic response includes the plan-version list/current version IDs, per-type observation counts, per-type/unit min/max/mean/time range, report/correction counts, up to 100 source-linked observations and reports each, an `as_of` timestamp, and graph status/lag.
- Configured local `.env` with the user's Neo4j endpoint and credentials. Credentials are not recorded in this report.
- Added `scripts.project_graph` for draining the outbox and `scripts.project_graph --rebuild` for reconciliation/rebuild.

## Live verification

Neo4j connectivity and FastAPI readiness both returned success against local PostgreSQL and the running Neo4j container. An HTTP flow created a synthetic patient, episode, draft plan, two glucose events, and a date-only symptom report. Before projection the twin returned `stale` with pending events. After running the projection command, it returned `current`, zero pending events, correct plan and report facts, glucose count 2, min 114, max 126, mean 120, and three source evidence entries. A direct Neo4j query verified the episode relationship set and its compact JSON summary.

The worker was run twice without creating duplicate IDs. A full rebuild was run twice. For the local dataset, graph label counts matched PostgreSQL rows and each label's node count matched its distinct ID count. An injected projection failure set an outbox event to `failed`; the next real Neo4j run retried it and marked it processed at attempt 2. An unknown episode twin request returned 404. The API process was stopped after testing.

## Database migrations and checks

- `ce712a90b4f1`: transactional graph outbox.
- `d5a2b7190e64`: claim lease timestamp.
- `e5c041b27d93`: terminal dead-letter status constraint.
- `alembic current`: `e5c041b27d93 (head)`.
- `alembic check`: no drift.
- `pytest -q`: **27 passed**.
- `ruff check .`, `ruff format --check .`, `pip check`, and `git diff --check`: passed.

## Limits

The graph projector is manually invoked until Phase 7's durable worker exists. Graph lag is visible and PostgreSQL response facts remain available during graph outage. Observation and report reference lists are samples capped at 100 each; exact aggregate counts and summaries are computed from all PostgreSQL records. This is not a clinical interpretation, historical assessment snapshot, treatment comparison, or policy engine. The project remains local and fictional-data only because authentication/consent boundaries have not been added.
