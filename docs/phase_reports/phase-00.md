# Phase 0 — Baseline acceptance, contracts, and data feasibility

> Historical verification evidence for the dated scope below. Current status, remaining work,
> and phase numbering are maintained only in [the project tracker](../tracker.md).

Date: 2026-11-28 (Asia/Calcutta)  
Status: **VERIFIED for the local fictional-data baseline; research-data access is an explicit scoped blocker for Phases 9–11.**  
Scope: baseline inspection and contracts only. No business schemas, migrations, patient APIs, or training code were added.

## Development assumptions and domain contract

- Initial target is a local developer demonstration using fictional patient episodes. No real patient data, clinical operation, production deployment, or clinical efficacy is implied.
- PostgreSQL is the system of record. Neo4j is a rebuildable projection. Agent output is a proposal; only an authorized clinician can approve care instructions or clinical review policy.
- Domain terms: `Patient`, `Clinician`, `Episode`, immutable `CarePlanVersion`, `Consent`, `Observation`, `PatientReport`, `Assessment`, `Case`, `Action`, and transactional `OutboxEvent`.
- Evidence kinds remain distinct: device-measured, patient-reported, clinician-ordered/approved, derived summary, and model forecast. Preserve source, actor, `event_time`, `received_at`, UTC instant, original offset/precision, and corrections. Missing data is unknown, never zero or proof of non-adherence.
- Actor boundary: patients can access their own authorized episode and submit/revoke consent and reports; assigned clinicians can review evidence and approve/supersede plans; workers receive narrowly scoped service authorization; platform operators do not receive clinical access by default. Deny access by default and recheck consent/assignment at action time. Concrete identity issuer and tenancy rules remain Phase 1 decisions.
- Baseline HTTP conventions: existing structured error envelope `{error: {code, message, details}, request_id}`, correlation via `X-Request-ID`, generic safe messages, and existing codes `VALIDATION_ERROR`, `NOT_FOUND`, `HTTP_ERROR`, `DEPENDENCY_UNAVAILABLE`, `CONFIGURATION_ERROR`, and `INTERNAL_ERROR`. Long-running operations should return `202` plus a stable operation/status resource; proposed states are `pending`, `running`, `succeeded`, `failed`, and `needs_review`. Feature-specific codes are introduced with their feature and OpenAPI contract.
- Adapter boundaries for later phases: identity/token verifier; telehealth patient/appointment import; CGM/insulin ingestion; artifact storage; hosted LangChain model; notification delivery; lab/appointment systems; forecast model registry; and Neo4j graph projection. No vendor endpoint or telehealth API is assumed. Each adapter must expose typed inputs/results, timeouts, idempotency/retry semantics, and sanitized errors before implementation against a real provider.
- Fictional Meera scenario is the acceptance narrative from [project_idea.md](../project_idea.md): clinician-approved insulin plan, CGM evidence, patient-reported actual start/symptom, sourced review, lab prerequisite, accepted appointment change, and separate booked/attended/reviewed outcomes. It remains synthetic and does not prescribe treatment.

## Unresolved ownership and policy decisions

- Identity issuer, tenant model, clinician assignment source, and telehealth identifiers: not supplied; keep a replaceable verifier/import adapter.
- Target jurisdiction, production hosting, retention, and any clinical evaluation protocol: not supplied; local fictional-data use only until specified.
- A qualified clinical owner must define review thresholds, timing, urgency/escalation policy, medication schedule semantics, and approved question/action templates. No threshold or dosing logic is selected here.
- Research release/version, permitted use, eligible population/windows, exact units and timestamp semantics, non-overlapping holdout, coverage rules, compute budget, and promotion thresholds require the feasibility audit before Phases 9–11.

## Dataset feasibility

Current official MetaboNet pages describe five-minute tabular rows and columns including CGM, insulin/basal/bolus, carbs, device/modality, date, and optional demographic/activity fields; they state feature availability varies and require signing in to browse/download. The official data-dictionary page did not expose readable contents to the research tool. No account, credential, archive, or authorized sample was available in the workspace, so exact units, missing-value semantics, consecutive eligible weeks, release terms, and participant-level holdout could not be checked. No dataset was downloaded or accepted on the user's behalf.

The current MetaboNet paper reports 3,135 subjects and 1,228 patient-years, while the prior research notes record 1,895 and 867.4 for a different public-subset/release description. These aggregate counts are not an eligible sample estimate and must not be used for sizing until matched to a versioned manifest. Loop is a possible starting cohort, but its Jaeb download form requires identifying/planned-use details and affirmative agreement to its terms. IOBP2/DCLP3 remain candidate external studies only; participant overlap and license/feature compatibility are unverified. Dataset acquisition and row-level feasibility are a blocker only for forecasting phases, not for Phase 1 persistence work.

Sources checked: [MetaboNet data](https://metabo-net.org/data), [MetaboNet data dictionary](https://metabo-net.org/data-dictionary), [MetaboNet paper](https://arxiv.org/abs/2601.11505), and [Jaeb Loop data access](https://public.jaeb.org/dataset/560). These describe access paths and published aggregates, not this project's data audit or model feasibility.

## Live API acceptance

Environment: Windows/PowerShell, repository `.venv`, temporary Uvicorn at `127.0.0.1:8010`; optional PostgreSQL, Neo4j, and Redis were disabled in this isolated baseline run.

Command:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010 --log-level warning
```

Live HTTP checks returned:

| Request | Result |
|---|---|
| `GET /docs` | 200 |
| `GET /openapi.json` | 200 |
| `GET /api/v1/health` | 200 |
| `GET /api/v1/health/ready` | 200; PostgreSQL, Neo4j, Redis each reported `disabled` |
| `GET /metrics/` | 200; `http_requests_total` present |
| `GET /not-a-route` | 404; `NOT_FOUND`, generic `Resource not found.`, UUID response `request_id` matched `X-Request-ID` |
| `GET /api/v1/health` with a valid incoming `X-Request-ID` | 200; supplied UUID preserved |
| Temporary `/__phase0/error-probe` that raises a private marker exception | 500; `INTERNAL_ERROR`, marker omitted from body, UUID correlation matched header |

Uvicorn startup completed and the temporary process was stopped. Lifespan-managed HTTP client closure is asserted by the existing TestClient test. A new app-isolation test verifies independent `Settings` instances and app titles. The first ad-hoc HTTP probe incorrectly looked for `request_id` nested under `error`; inspecting the schema showed it is a top-level field, and the corrected live probe passed. No product code change was needed for the API checks.

## Regression gates

```text
.\.venv\Scripts\python.exe -m pytest -q   # 10 passed in 14.04s
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pip check
```

Results: `10 passed in 14.04s`; `All checks passed!`; `No broken requirements found.`

Phase status is verified for the stated local baseline, contracts, and documented research-access blocker. No Phase 1 implementation has started.
