# Phase 11 model serving

Current status and upcoming work live in the [tracker](../tracker.md).

## Run locally

Apply the PostgreSQL migration with `.venv/Scripts/python.exe -m alembic upgrade head`.
Start FastAPI normally and run the inference worker as a separate process. From the
repository root, use a Python 3.11+ environment with the backend dependencies and the model
runtime listed in `models/forecast/runtime.txt`:

```text
python -m scripts.run_forecast_worker
```

Alternatively run the command in the backend environment with
`--model-python <python-executable>` to keep the models in a persistent separate interpreter.
The worker supports `--device cuda` and `--once` to drain available work and exit.
It requires PostgreSQL and uses row locks to claim durable jobs. Ingestion and corrections
queue jobs in the observation transaction. The inference runtime loads model instances on
first use and downloads the pinned TimesFM checkpoint if absent. Checkpoint files are cached in
`models/forecast/timesfm25/`. The local pygpu environment used
`FORECAST_MODEL_EXTRA_PATH=data/forecast_lib` for its Transformers dependencies.

## HTTP contract

All paths below live under `/api/v1/episodes/{episode_id}`.

- `POST /observations/batches` accepts prepared signals with exact or minute precision.
- `GET /twin` reports pending signals and the latest completed assessment for each signal.
- `GET /twin/signals/{signal}` returns observations and stored assessments with optional
  `from`, `to` and `limit` filters. Observation dates use measurement time. Assessment
  dates use queue time, and each result carries its evidence cutoff and computation time.
- `GET /twin/assessments/{assessment_id}` returns a single episode-scoped result, including
  inputs, source observation IDs and model versions.

| Prepared signal | Unit | Model horizon |
|---|---|---|
| heart_rate_summary | bpm | Next day |
| sleep_summary | minutes | Next day |
| steps | steps | Next day |
| glucose_hourly | mmol/L | Next overnight profile |
| breathing_rate | breaths/min | Next day |
| spo2 | percent | Next eligible session |

Each route needs seven eligible summaries, sessions or profiles from one source/device.
Overnight glucose takes six preaggregated hourly readings per night, timestamped at local
midnight through 05:00. Raw CGM aggregation and baseline-based persistence decisions
belong to the monitoring pipeline. The persistence output here is the model's numerical
input to that later decision.

## Verification

Replayed 88 held-out prepared observations drawn from Human Rhythms, TOLIFE and Loop
through the real ingestion router to local PostgreSQL. Duplicate ingestion created zero
additional rows. The independent worker produced assessments for all six signals.
The Twin summary, signal history and assessment detail were read over HTTP, and assessment
access through another episode returned 404. A one-reading episode returned
`insufficient_history` after its job completed. All 12 numerical outputs matched direct
offline inference on the same windows.

Windows Application Control blocked the existing `uuid_utils` native extension during
full app startup. The run mounted the production routers in a focused Uvicorn app using
real PostgreSQL with the graph dependency disabled. TimesFM was verified with the cached
checkpoint. A cold-cache download and full application startup remain unverified.
