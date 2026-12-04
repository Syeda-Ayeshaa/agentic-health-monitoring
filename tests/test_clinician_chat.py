import json
import os
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from app.clients.container import Clients
from app.clients.neo4j import create_neo4j_driver
from app.clients.postgres import create_postgres_engine, create_session_factory
from app.main import create_app
from app.models.assistant import ChatBlock
from app.models.entities import ClinicianPatient
from app.services.agents import clinician_chat
from app.services.agents.record_queries import (
    RecordScope,
    checked_select,
    describe_clinical_schema,
    execute_clinical_select,
)
from app.settings import get_settings
from scripts.check_clinician_chat import cleanup, fixtures


@pytest.mark.parametrize(
    "query",
    [
        "SELECT * FROM public.patients",
        "SELECT * FROM pg_catalog.pg_roles",
        "SELECT set_config('ahm.clinician', 'other', true)",
        "SELECT pg_sleep(1)",
        "SELECT * FROM patients; SELECT * FROM patients",
        "SELECT * INTO other FROM patients",
        "WITH changed AS (DELETE FROM patients RETURNING id) SELECT * FROM changed",
        "SELECT * FROM patients FOR UPDATE",
        "SELECT 'patients'::regclass",
        "WITH patients AS (SELECT 1) SELECT * FROM patients",
    ],
)
def test_executor_denies_unapproved_statements(query):
    with pytest.raises(ValueError):
        checked_select(query, {"patients"})


def test_executor_supports_composed_queries():
    sql = checked_select(
        """
        SELECT p.display_name, max(o.value) AS highest
        FROM patients p JOIN episodes e ON e.patient_id=p.id
        JOIN observations o ON o.episode_id=e.id
        WHERE e.status='open' AND o.unit='bpm'
          AND o.observed_at >= '2026-12-05T00:00:00Z'::timestamptz
        GROUP BY p.display_name HAVING max(o.value)>100 ORDER BY highest DESC
    """,
        {"patients", "episodes", "observations"},
    )
    assert "clinical_read.observations" in sql
    assert "MAX(o.value)" in sql


def test_findings_resolve_records_to_evidence_cards():
    record, unrelated = uuid4(), uuid4()
    block = ChatBlock(
        id=uuid4(),
        kind="records",
        data={
            "columns": ["observation_id", "note"],
            "rows": [[str(record), f"Untrusted text mentions {unrelated}"]],
        },
    )
    draft = clinician_chat.Draft(
        findings=[
            clinician_chat.Finding(statement="Supported", evidence_ids=[record]),
            clinician_chat.Finding(statement="Unsupported", evidence_ids=[unrelated]),
        ]
    )
    findings = clinician_chat.valid_findings(draft, {block.id: block})
    assert [(f.statement, f.evidence_ids) for f in findings] == [("Supported", [block.id])]


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="requires migrated PostgreSQL"
)
async def test_scoped_data_and_chat_flow(monkeypatch):
    engine = create_postgres_engine(get_settings())
    sessions = create_session_factory(engine)
    ids, _ = await fixtures(sessions)
    own, other = ids
    calls = []
    try:
        scope = RecordScope(own[0], "UTC")
        schema = await describe_clinical_schema(sessions, scope)
        assert "token_hash" not in str(schema)
        assert schema["observations"]["columns"]["value"]["description"]
        result = await execute_clinical_select(
            sessions, scope, schema, "SELECT display_name FROM patients"
        )
        assert result["rows"] == [[own[4]]]
        excluded = await execute_clinical_select(
            sessions, scope, schema, f"SELECT * FROM episodes WHERE id='{other[2]}'"
        )
        assert excluded["rows"] == []
        absent = await execute_clinical_select(
            sessions, RecordScope(own[0], "UTC", other[2]), schema, "SELECT * FROM patients"
        )
        assert absent["rows"] == []

        async def scripted(_clients, prompt, tools, messages, **kwargs):
            tools = {item.name: item for item in tools}
            if "run_sql" in tools:
                calls.append("sql")
                catalog = await tools["describe_schema"].ainvoke({"table": "observations"})
                assert "observed_at" in catalog
                await tools["run_sql"].ainvoke(
                    {
                        "query": "SELECT p.display_name, o.value FROM observations o "
                        "JOIN episodes e ON e.id=o.episode_id "
                        "JOIN patients p ON p.id=e.patient_id ORDER BY o.value DESC"
                    }
                )
                return "Read the authorized rows"
            if "investigate" not in tools:
                calls.append("investigator")
                data = json.loads(
                    await tools["ask_records"].ainvoke({"question": "Read heart rate"})
                )
                history = json.loads(
                    await tools["read_forecast_history"].ainvoke(
                        {"episode_id": str(own[2]), "signal": "heart_rate_summary"}
                    )
                )
                assert data["results"][0]["data"]["rows"] == [[own[4], 112.0]]
                assert history["data"]["history"][0]["forecasts"]["forecast"]["values"] == [104]
                return json.dumps(
                    {
                        "findings": [
                            {
                                "statement": "The recorded value was 112 and the forecast was 104.",
                                "evidence_ids": [data["results"][0]["id"], history["id"]],
                            }
                        ]
                    }
                )
            calls.append("main")
            denied = await tools["read_episode_twin"].ainvoke({"episode_id": str(other[2])})
            assert json.loads(denied)["status"] == "episode_unavailable"
            return await tools["investigate"].ainvoke(
                {"episode_id": str(own[2]), "question": "Compare the observed and forecast values"}
            )

        monkeypatch.setattr(clinician_chat, "ask_model", scripted)
        app = create_app(get_settings().model_copy(update={"environment": "production"}))
        app.state.clients = Clients(sessions=sessions)
        one = {"Authorization": "Bearer " + own[3]}
        two = {"Authorization": "Bearer " + other[3]}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1"
        ) as client:
            endpoint = "/assistant/query"
            body = {
                "question": "Compare a forecast and recorded values.",
                "clinician_ref": other[4],
            }
            assert (await client.post(endpoint, json=body)).status_code == 401
            assert (await client.get(f"/episodes/{other[2]}", headers=one)).status_code == 404
            assert (
                await client.post(endpoint, headers=one, json={**body, "episode_id": str(other[2])})
            ).status_code == 404
            reply = await client.post(endpoint, headers=one, json=body)
            assert reply.status_code == 200, reply.text
            data = reply.json()
            assert data["status"] == "answered"
            assert {block["kind"] for block in data["blocks"]} == {"records", "forecast_history"}
            assert calls == ["main", "investigator", "sql"]
            path = f"/assistant/chats/{data['session_id']}"
            assert (await client.get(path, headers=one)).json()["messages"][0]["reply"] == data
            assert (await client.get(path, headers=two)).status_code == 404
            assert len((await client.get("/assistant/chats", headers=one)).json()) == 1

            forecast = "/assistant/episodes/{}/forecasts/heart_rate_summary"
            assert (await client.post(forecast.format(other[2]), headers=one)).status_code == 404
            first = await client.post(forecast.format(own[2]), headers=one)
            again = await client.post(forecast.format(own[2]), headers=one)
            assert (first.json()["status"], again.json()["status"]) == ("queued", "pending")

            async with sessions.begin() as session:
                grant = await session.scalar(
                    select(ClinicianPatient).where(ClinicianPatient.clinician_id == own[0])
                )
                grant.revoked_at = datetime.now(UTC)
            assert (await client.get(path, headers=one)).status_code == 404
            assert (await client.get("/assistant/chats", headers=one)).json() == []
            assert (
                await execute_clinical_select(sessions, scope, schema, "SELECT id FROM patients")
            )["rows"] == []
    finally:
        await cleanup(sessions, ids)
        await engine.dispose()


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("RUN_INTEGRATION_TESTS") != "1", reason="requires local databases")
async def test_graph_results_are_intersected_with_authorized_postgres_rows():
    settings = get_settings()
    engine = create_postgres_engine(settings)
    sessions = create_session_factory(engine)
    ids, _ = await fixtures(sessions)
    own, other = ids
    driver = create_neo4j_driver(settings)
    graph_ids = [str(own[2]), str(own[1]), str(other[1])]
    try:
        async with driver.session(database=settings.neo4j_database) as graph:
            await graph.run(
                "CREATE (e:Episode {id:$episode}), (p:Patient {id:$own}), "
                "(q:Patient {id:$other}), (p)-[:HAS_EPISODE]->(e), (q)-[:HAS_EPISODE]->(e)",
                episode=graph_ids[0],
                own=graph_ids[1],
                other=graph_ids[2],
            )
        tools = clinician_chat.scoped_tools(
            Clients(sessions=sessions, neo4j=driver),
            settings.neo4j_database,
            RecordScope(own[0], "UTC"),
            {},
            {},
            set(),
        )
        read = next(item for item in tools if item.name == "read_episode_graph")
        payload = json.loads(await read.ainvoke({"episode_id": graph_ids[0]}))
        assert [x["id"] for x in payload["data"]["connections"]] == [graph_ids[1]]
    finally:
        async with driver.session(database=settings.neo4j_database) as graph:
            await graph.run("MATCH (n) WHERE n.id IN $ids DETACH DELETE n", ids=graph_ids)
        await driver.close()
        await cleanup(sessions, ids)
        await engine.dispose()
