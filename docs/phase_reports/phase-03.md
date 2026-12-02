# Phase 3 — Clinician-entered care-plan lifecycle

> Historical verification evidence for the dated scope below. Current status, remaining work,
> and phase numbering are maintained only in [the project tracker](../tracker.md).

Date: 2026-11-28 (Asia/Calcutta)  
Status: **VERIFIED** for local fictional-data development. Care-plan entry and version approval are implemented; prescription OCR is Phase 4 and is not part of this report.

## Implemented

- Added `care_plans` and `care_plan_versions` in Alembic revision `65f0c39c00e9`, linked to episodes and stored in PostgreSQL. Versions preserve title, typed structured content, source, author reference, state, effective interval, approver reference, and approval time.
- Added medication instruction, monitoring goal, reminder instruction, review window, prerequisite, and unresolved-field schemas. Missing information remains nullable/unresolved; no medical directions are inferred.
- Added APIs:

| Method | Route | Behavior |
|---|---|---|
| `POST` | `/api/v1/episodes/{episode_id}/care-plans` | Create version 1 as a draft. |
| `GET` | `/api/v1/care-plans/{care_plan_id}` | Read the plan and complete version history. |
| `PATCH` | `/api/v1/care-plans/{care_plan_id}` | Edit only the latest draft. |
| `POST` | `/api/v1/care-plans/{care_plan_id}/versions` | Add a draft version with optimistic `expected_latest_version`. |
| `POST` | `/api/v1/care-plans/{care_plan_id}/approve` | Approve a draft with expected prior active version, approver reference, and optional effective time. |
| `GET` | `/api/v1/episodes/{episode_id}/care-plans` | List plan records and each latest version. |
| `GET` | `/api/v1/episodes/{episode_id}/care-plans/active` | Read the version effective now; returns 404 when none is active. |

- Draft edits never activate a plan. An approval is transactional and supersedes the preceding version while retaining its end time and history. Plan-row locking plus expected-version checks reject stale approvals and competing drafts with `409 RESOURCE_CONFLICT`.
- Request-correlated audit events record draft creation/edit, new-version creation, and approval with version numbers only. Medication content is not copied into audit details.
- Approval actor is a supplied local/demo `approved_by` reference. No authentication, authorization, or consent API/table was added; use localhost and fictional data only.

## Live PostgreSQL/API verification

Uvicorn ran against the configured PostgreSQL database at `127.0.0.1:8015`. Readiness reported `ready`. A fictional patient and episode were created through the API. The complete workflow was exercised:

| Scenario | Result |
|---|---|
| Create v1 draft, read plan, list episode plans | `201`, then `200`; one draft in history |
| Read active plan before approval | `404`; draft remained inactive |
| Edit v1 draft | `200`; updated fields persisted |
| Approve v1 with expected active version 0 | `200`; active endpoint returned v1 |
| Create v2 draft using expected latest version 1 | `201` |
| Attempt parallel draft while v2 remained draft | `409` |
| Approve v2 with stale expected active version 0 | `409`; active plan stayed v1 |
| Approve v2 with expected active version 1 | `200`; v1 became `superseded`, v2 `approved`, active endpoint returned v2 |
| Edit an approved plan | `409` |
| Read an unknown plan or create under unknown episode | `404` |
| Submit naive effective timestamp | `422` |

After stopping and restarting Uvicorn on the same port, the plan API returned both versions and the active endpoint still returned v2. Direct PostgreSQL reads confirmed two versions and five audit events for the exercised plan. The server was stopped after verification.

## Verification

- `alembic upgrade head`: applied `65f0c39c00e9`.
- `alembic current`: `65f0c39c00e9 (head)`.
- `alembic check`: no new upgrade operations detected.
- `pytest -q`: 15 passed, including schema validation for incomplete drafts, forbidden fields, empty patches, and timezone-aware effective times.
- Ruff check and formatting passed; `pip check` reported no broken requirements.
- `git diff --check` passed apart from repository CRLF normalization warnings.

## Scope boundary

This phase does not upload or extract prescriptions, send reminders, validate a plan against clinical policy, integrate consultation identities, authenticate the approver, or enforce consent. Future OCR must create a draft through this lifecycle and leave approval to the clinician. Plans remain for localhost fictional development until the user revisits the authentication/consent scope.
