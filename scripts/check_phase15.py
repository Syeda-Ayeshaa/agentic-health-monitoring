"""Exercise the fictional Meera episode over HTTP with both workers running."""

import argparse
import asyncio
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import token_urlsafe
from uuid import UUID, uuid4

import httpx

from app.clients.postgres import create_postgres_engine, create_session_factory
from app.core.asyncio_compat import configure_asyncio_policy
from app.models.entities import Clinician, ClinicianPatient
from app.services.clinician_access import token_digest
from app.settings import get_settings


async def demo_clinician(patient_id):
    engine = create_postgres_engine(get_settings())
    token = token_urlsafe(32)
    sessions = create_session_factory(engine)
    try:
        async with sessions.begin() as session:
            doctor_id = uuid4()
            session.add(
                Clinician(
                    id=doctor_id,
                    external_ref=f"phase15-{doctor_id}",
                    token_hash=token_digest(token),
                )
            )
            await session.flush()
            session.add(ClinicianPatient(clinician_id=doctor_id, patient_id=UUID(patient_id)))
    finally:
        await engine.dispose()
    return token


def run(client, image):
    tag = uuid4().hex
    now = datetime.now(UTC)

    def call(method, path, expected=200, **kwargs):
        response = client.request(method, path, **kwargs)
        if response.status_code != expected:
            raise RuntimeError(
                f"{method} {path}: expected {expected}, received {response.status_code}"
            )
        return response.json()

    def wait(path, ready):
        deadline = time.monotonic() + 150
        while time.monotonic() < deadline:
            result = call("GET", path)
            if ready(result):
                return result
            time.sleep(0.5)
        raise TimeoutError(path)

    health = call("GET", "/health/ready")
    assert all(health["dependencies"][name] == "ok" for name in ("postgres", "neo4j", "redis"))
    patient = call(
        "POST", "/patients", 201, json={"display_name": "Meera Demo", "external_ref": tag}
    )
    episode = call("POST", "/episodes", 201, json={"patient_id": patient["id"]})["id"]
    prefix = "/episodes/" + episode
    print(f"Fictional episode {episode}", flush=True)
    upload = call(
        "POST",
        prefix + "/prescription-documents",
        201,
        files={"file": ("fictional-prescription.png", image.read_bytes(), "image/png")},
    )
    assert upload["approval_required"]
    plan = "/care-plans/" + upload["care_plan"]["id"]
    draft = upload["care_plan"]["versions"][0]
    content = draft["content"]
    medication = content["medications"][0]
    due = datetime.now(UTC) + timedelta(minutes=2)
    medication["unresolved_fields"] = []
    medication["reminder_schedule"] = {
        "frequency": "daily",
        "local_times": [due.strftime("%H:%M")],
        "timezone": "UTC",
        "start_date": due.date().isoformat(),
        "end_date": due.date().isoformat(),
    }
    call(
        "PATCH",
        plan,
        json={
            "title": draft["title"],
            "content": content,
        },
    )
    approved = {"version_number": 1, "expected_active_version": 0, "approved_by": "demo"}
    call("PUT", prefix + "/reminder-subscription", json={"enabled": True})
    call("POST", plan + "/approve", json=approved)
    call("POST", plan + "/approve", 409, json=approved)
    print("Live extraction, approval and stale approval verified", flush=True)

    prior = None
    initial = None
    for days, label in ((7, "Initial report"), (5, "Correction to the initial report")):
        prior = call(
            "POST",
            prefix + "/patient-reports",
            201,
            json={
                "report_type": "treatment_start",
                "original_text": label,
                "happened_at": (now - timedelta(days=days)).isoformat(),
                "time_precision": "exact",
                "supersedes_report_id": prior["id"] if prior else None,
            },
        )
        initial = initial or prior
    pack = prefix + "/evidence-pack"
    historic = call("GET", pack, params={"known_by": initial["reported_at"]})
    current = call("GET", pack)
    historical_sources = {row["source_id"]: row["content"] for row in historic["sources"]}
    current_sources = {row["source_id"]: row["content"] for row in current["sources"]}
    assert (
        not historical_sources[initial["id"]]["superseded"]
        and prior["id"] not in historical_sources
    )
    assert (
        current_sources[initial["id"]]["superseded"]
        and not current_sources[prior["id"]]["superseded"]
    )

    def observation(i, value):
        return {
            "source_event_id": f"{tag}-{i}",
            "observation_type": "steps",
            "observed_at": (now - timedelta(days=12 - i)).isoformat(),
            "time_precision": "exact",
            "value": value,
            "unit": "steps",
        }

    def ingest(items, request_id=None):
        return call(
            "POST",
            prefix + "/observations/batches",
            201,
            json={"source": "phase15-fictional", "observations": items},
            headers={"x-request-id": request_id} if request_id else {},
        )

    twin = prefix + "/twin"
    ingest([observation(0, 4900)])
    state = wait(twin, lambda s: not s["forecast_pending"] and s["forecast_assessments"])
    assert state["forecast_assessments"][0]["status"] == "insufficient_history"
    correlation = str(uuid4())
    ingest([observation(i, 5000 + i * 10 if i < 7 else 2800) for i in range(1, 11)], correlation)
    state = wait(twin, lambda s: not s["forecast_pending"] and s["graph"]["status"] == "current")
    assessment = state["forecast_assessments"][0]
    assert assessment["request_id"] == correlation
    assert assessment["forecasts"]["forecast"]["model"] == "TCN"
    assert assessment["forecasts"]["forecast"]["version"] and assessment["known_by"]
    case = "/cases/" + assessment["review_case_id"]
    old_path = twin + "/assessments/" + assessment["id"]
    immutable = call("GET", old_path)
    ingest([observation(-1, 4800)])
    wait(twin, lambda s: not s["forecast_pending"])
    assert call("GET", old_path) == immutable
    assert call("GET", old_path + "/outcome")["status"] == "retrospective"
    print(
        "Real TCN inference, review routing, late event and graph projection verified", flush=True
    )

    wait(case, lambda s: s["status"] == "waiting_patient")
    summary = call("GET", case + "/review-summary")
    assert any(
        item["role"] == "investigator" and item["model_name"] not in ("error", "unavailable")
        for item in summary["investigations"]
    ), "Workflow worker did not complete a live investigation"
    assistant = call(
        "POST",
        "/assistant/query",
        headers={"Authorization": "Bearer " + asyncio.run(demo_clinician(patient["id"]))},
        json={
            "episode_id": episode,
            "question": (
                "Use the investigator to compare the recent steps with the earlier readings "
                "and check the treatment start report. Cite the source for the latest step value."
            ),
        },
    )
    assert assistant["status"] in ("answered", "partial") and assistant["citations"], (
        "Assistant did not produce a cited answer"
    )
    call(
        "POST",
        case + "/replies",
        202,
        json={
            "client_message_id": tag,
            "message": "This fictional activity change was because I rested.",
        },
    )
    wait(case, lambda s: s["status"] == "waiting_clinician")
    summary = call("GET", case + "/review-summary")
    assert summary["forecasts"] and summary["patient_words"]
    assert any(
        i["role"] == "reply_interpreter" and i["model_name"] not in ("error", "unavailable")
        for i in summary["investigations"]
    )
    call(
        "POST", case + "/decisions", json={"decision": "continue_monitoring", "recorded_by": "demo"}
    )
    completed = call("POST", case + "/review-completion", json={"recorded_by": "demo"})
    assert completed["status"] == "resolved"
    wait(prefix + "/reminder-subscription/messages", bool)
    call("PUT", prefix + "/reminder-subscription", json={"enabled": False})
    assert not call("GET", prefix + "/reminder-subscription/messages")
    closed = call(
        "POST",
        prefix + "/close",
        json={"outcome": "Fictional review complete", "recorded_by": "demo"},
    )
    assert closed["status"] == "closed"
    print(
        "Investigator, cited assistant, patient reply, clinician review and closure verified",
        flush=True,
    )


if __name__ == "__main__":
    configure_asyncio_policy()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="PNG containing only fictional prescription data")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000/api/v1")
    args = parser.parse_args()
    with httpx.Client(base_url=args.base_url, timeout=120) as client:
        run(client, args.image)
