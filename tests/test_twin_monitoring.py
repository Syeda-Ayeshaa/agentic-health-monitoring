import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from prometheus_client import CollectorRegistry
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.dependencies import get_postgres_session
from app.api.v1.care_plans import care_plan_router
from app.api.v1.care_plans import episode_router as care_plans_episode_router
from app.api.v1.episodes import router as episodes_router
from app.api.v1.observations import corrections_router
from app.api.v1.observations import router as observations_router
from app.api.v1.patients import router as patients_router
from app.api.v1.twin import router as twin_router
from app.core.errors import register_exception_handlers
from app.core.observability import ObservabilityMiddleware
from app.models.entities import (
    AuditEvent,
    Base,
    GraphOutboxEvent,
    WorkflowCase,
    WorkflowJob,
)
from app.services.forecast import (
    Point,
    _maybe_route_review_case,
    measurements,
    monitoring,
    overnight_profiles,
    process_one,
)
from app.settings import get_settings


def test_overnight_profile_requires_completed_hours_and_excludes_conflicting_slots():
    night = datetime(2024, 1, 1, tzinfo=UTC)
    rows = [
        SimpleNamespace(
            id=f"{hour}/{i}",
            observation_type="glucose",
            observed_offset_minutes=0,
            observed_at=night + timedelta(hours=hour, minutes=i * 5),
            value=float(i + 1),
        )
        for hour in range(6)
        for i in range(10)
    ]
    assert overnight_profiles(rows) == []
    end = SimpleNamespace(
        id="next-hour",
        observation_type="glucose",
        observed_offset_minutes=0,
        observed_at=night + timedelta(hours=6),
        value=6.0,
    )
    (profile,) = overnight_profiles(rows + [end])
    assert [point.value for point in profile] == [5.5] * 6
    conflict = SimpleNamespace(**vars(rows[0]))
    conflict.id = "conflict"
    conflict.value = 3.0
    assert overnight_profiles(rows + [end, conflict]) == []
    assert overnight_profiles(rows[:-1] + [end]) == []


def test_sustained_departure_requires_three_post_baseline_points_and_gap_breaks_it():
    day = datetime(2024, 1, 1, tzinfo=UTC)
    history = [
        [Point(day + timedelta(days=i), value, (str(i),))]
        for i, value in enumerate([10] * 7 + [14, 15, 16])
    ]
    assert monitoring(history[:9], "sleep_summary")["observed_departure"] == [0]
    result = monitoring(history, "sleep_summary")
    assert result["center"] == [10]
    assert result["observed_departure"] == [1]
    assert result["baseline_observation_ids"] == [str(i) for i in range(7)]
    history[-1] = [Point(day + timedelta(days=12), 16, ("9",))]
    assert monitoring(history, "sleep_summary")["observed_departure"] == [0]


def test_measurements_excludes_conflicting_same_day_readings_and_orders_late_data():
    day = datetime(2024, 1, 1, 8, 0, tzinfo=UTC)
    rows = [
        SimpleNamespace(
            id="d3",
            observed_at=day + timedelta(days=2),
            observed_offset_minutes=0,
            value=62.0,
        ),
        SimpleNamespace(
            id="d1",
            observed_at=day,
            observed_offset_minutes=0,
            value=60.0,
        ),
        SimpleNamespace(
            id="d2-a",
            observed_at=day + timedelta(days=1),
            observed_offset_minutes=0,
            value=61.0,
        ),
        SimpleNamespace(
            id="d2-b",
            observed_at=day + timedelta(days=1, hours=2),
            observed_offset_minutes=0,
            value=65.0,
        ),
    ]
    series = measurements(rows, "heart_rate_summary")
    assert [[p.value for p in group] for group in series] == [[60.0], [62.0]]
    assert [group[0].ids for group in series] == [("d1",), ("d3",)]


class _FakeSession:
    def __init__(self, scalar_results):
        self._scalar_results = list(scalar_results)
        self.added = []

    async def scalar(self, _stmt):
        return self._scalar_results.pop(0)

    async def get(self, _model, _id, *, with_for_update):
        assert with_for_update
        return SimpleNamespace(status="open")

    def add(self, obj):
        self.added.append(obj)


@pytest.mark.asyncio
async def test_maybe_route_review_case_policy_and_deduplication():
    job = SimpleNamespace(id=uuid4(), episode_id=uuid4(), signal="heart_rate_summary")
    no_departure = {
        "evidence_cutoff": "2024-01-10T08:00:00+00:00",
        "monitoring": {"observed_departure": [0], "predicted_continuation": [False]},
    }
    session = _FakeSession([])
    assert await _maybe_route_review_case(session, job, no_departure) is None
    assert session.added == []

    departure = {
        "evidence_cutoff": "2024-01-10T08:00:00+00:00",
        "monitoring": {"observed_departure": [1], "predicted_continuation": [True]},
    }
    # No approved plan -> no case created.
    session = _FakeSession([None])
    assert await _maybe_route_review_case(session, job, departure) is None
    assert session.added == []

    # Approved plan + no open review case -> creates case, job, outbox, audit.
    approved = SimpleNamespace(
        id=uuid4(),
        effective_at=datetime.now(UTC) - timedelta(days=1),
        effective_until=None,
    )
    session = _FakeSession([approved, None])
    case_id = await _maybe_route_review_case(session, job, departure)
    assert case_id is not None
    assert any(isinstance(item, WorkflowCase) for item in session.added)
    assert any(
        isinstance(item, WorkflowJob) and item.job_type == "case.start"
        for item in session.added
    )
    assert any(isinstance(item, GraphOutboxEvent) for item in session.added)
    assert any(isinstance(item, AuditEvent) for item in session.added)

    # Open review case already exists -> returns existing ID without adding duplicates.
    existing_id = uuid4()
    session = _FakeSession([approved, existing_id])
    assert await _maybe_route_review_case(session, job, departure) == str(existing_id)
    assert session.added == []


class _DeterministicRuntime:
    def predict(self, _signal, history):
        last = history[-1]
        return {
            "forecast": {
                "status": "ready",
                "model": "last",
                "version": "v1-test",
                "values": list(last),
            },
            "persistence": {
                "status": "ready",
                "model": "last",
                "version": "v1-test",
                "values": list(last),
            },
        }


@pytest.mark.integration
@pytest.mark.skipif(
    os.environ.get("RUN_INTEGRATION_TESTS") != "1",
    reason="Set RUN_INTEGRATION_TESTS=1 for local services",
)
@pytest.mark.asyncio
async def test_phase12_end_to_end_monitoring_replay_corrections_and_case_routing():
    url = get_settings().postgres_url.get_secret_value()
    schema = f"cleanup_test_{uuid4().hex}"
    admin = create_async_engine(url)
    async with admin.begin() as conn:
        await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)

        app = FastAPI()
        app.add_middleware(ObservabilityMiddleware, registry=CollectorRegistry())
        register_exception_handlers(app)
        app.state.settings = get_settings()
        app.state.clients = SimpleNamespace(neo4j=None)

        async def _session_dep():
            async with sessions() as session:
                yield session

        app.dependency_overrides[get_postgres_session] = _session_dep
        for r in (
            patients_router,
            episodes_router,
            observations_router,
            corrections_router,
            care_plans_episode_router,
            care_plan_router,
            twin_router,
        ):
            app.include_router(r, prefix="/api/v1")

        runtime = _DeterministicRuntime()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            patient = (
                await client.post(
                    "/api/v1/patients",
                    json={"display_name": "Phase12 Replay Patient", "external_ref": schema},
                )
            ).json()
            episode = (
                await client.post(
                    "/api/v1/episodes", json={"patient_id": patient["id"]}
                )
            ).json()
            ep_id = episode["id"]

            # Create and approve a care plan so policy-based review routing is active.
            plan = (
                await client.post(
                    f"/api/v1/episodes/{ep_id}/care-plans",
                    json={
                        "title": "HR Monitoring Plan",
                        "author_ref": "clinician-1",
                        "content": {
                            "monitoring_goals": [
                                {
                                    "name": "heart_rate_summary",
                                    "target": "baseline",
                                    "schedule": "daily",
                                }
                            ]
                        },
                    },
                )
            ).json()
            approve = await client.post(
                f"/api/v1/care-plans/{plan['id']}/approve",
                json={
                    "version_number": 1,
                    "expected_active_version": 0,
                    "approved_by": "clinician-1",
                },
            )
            assert approve.status_code == 200

            # Ingest 7 baseline days (60 bpm) + 3 departure days (85, 86, 87 bpm).
            start = datetime(2024, 1, 1, 8, 0, tzinfo=UTC)
            values = [60.0] * 7 + [85.0, 86.0, 87.0]
            batch = [
                {
                    "source_event_id": f"hr-{i}",
                    "observation_type": "heart_rate_summary",
                    "observed_at": (start + timedelta(days=i)).isoformat(),
                    "value": v,
                    "unit": "bpm",
                    "time_precision": "exact",
                }
                for i, v in enumerate(values)
            ]
            ingested = (
                await client.post(
                    f"/api/v1/episodes/{ep_id}/observations/batches",
                    json={"source": "wearable", "observations": batch},
                )
            ).json()
            assert ingested["created_count"] == 10
            obs_ids = [item["id"] for item in ingested["observations"]]

            # Duplicate batch creates 0 rows and queues 0 extra forecast jobs.
            dup = (
                await client.post(
                    f"/api/v1/episodes/{ep_id}/observations/batches",
                    json={"source": "wearable", "observations": batch},
                )
            ).json()
            assert dup["created_count"] == 0
            assert dup["duplicate_count"] == 10

            assert await process_one(sessions, runtime) is True
            assert await process_one(sessions, runtime) is False

            twin = (await client.get(f"/api/v1/episodes/{ep_id}/twin")).json()
            assert twin["forecast_pending"] == []
            assert len(twin["forecast_assessments"]) == 1
            assess = twin["forecast_assessments"][0]
            assert assess["status"] == "ready"
            assert assess["evidence_cutoff"].startswith("2024-01-10")
            assert assess["forecasts"]["forecast"]["version"] == "v1-test"
            assert assess["monitoring"]["observed_departure"] == [1]
            assert assess["monitoring"]["predicted_continuation"] == [True]
            assert assess["review_case_id"] is not None

            # Verify durable WorkflowCase + WorkflowJob were created in PostgreSQL.
            async with sessions() as session:
                cases = list(
                    await session.scalars(
                        select(WorkflowCase).where(WorkflowCase.episode_id == ep_id)
                    )
                )
                assert len(cases) == 1
                assert cases[0].case_type == "evidence_review"
                job_count = await session.scalar(
                    select(func.count(WorkflowJob.id)).where(WorkflowJob.job_type == "case.start")
                )
                assert job_count == 1

            # Late data: an earlier day arrives out of order; correction flags day 9 as artifact.
            late = await client.post(
                f"/api/v1/episodes/{ep_id}/observations/batches",
                json={
                    "source": "wearable",
                    "observations": [
                        {
                            "source_event_id": "hr-late",
                            "observation_type": "heart_rate_summary",
                            "observed_at": (start - timedelta(days=1)).isoformat(),
                            "value": 60.0,
                            "unit": "bpm",
                            "time_precision": "exact",
                        }
                    ],
                },
            )
            assert late.status_code == 201
            corr = await client.post(
                f"/api/v1/observations/{obs_ids[-1]}/corrections",
                json={
                    "value": 87.0,
                    "unit": "bpm",
                    "quality_flags": ["artifact"],
                    "reason": "Sensor off-wrist artifact",
                },
            )
            assert corr.status_code == 201

            while await process_one(sessions, runtime):
                pass

            history = (
                await client.get(f"/api/v1/episodes/{ep_id}/twin/signals/heart_rate_summary")
            ).json()
            latest = history["assessments"][0]
            # Artifact day 10 excluded: cutoff returns to day 9 and departure clears.
            assert latest["evidence_cutoff"].startswith("2024-01-09")
            assert latest["monitoring"]["observed_departure"] == [0]
            # No duplicate WorkflowCase created.
            async with sessions() as session:
                assert (
                    await session.scalar(
                        select(func.count(WorkflowCase.id)).where(WorkflowCase.episode_id == ep_id)
                    )
                    == 1
                )
    finally:
        await engine.dispose()
        async with admin.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        await admin.dispose()
