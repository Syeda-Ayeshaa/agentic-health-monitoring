"""Check the running clinician API with fictional data and live model calls."""

import argparse
import asyncio
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from uuid import uuid4

import httpx
from sqlalchemy import delete, select

from app.clients.postgres import create_postgres_engine, create_session_factory
from app.core.asyncio_compat import configure_asyncio_policy
from app.models.entities import (
    Clinician,
    ClinicianChat,
    ClinicianPatient,
    Episode,
    ForecastJob,
    Observation,
    Patient,
    PatientReport,
)
from app.services.clinician_access import token_digest
from app.settings import get_settings


async def fixtures(sessions):
    tag = uuid4().hex[:10]
    now = datetime.now(UTC)
    yesterday = (now - timedelta(days=1)).replace(hour=12, minute=0, second=0, microsecond=0)
    ids = []
    async with sessions.begin() as session:
        for prefix, reading in [("Avery Demo", 112), ("Other Demo", 155)]:
            token = token_urlsafe(32)
            person = Patient(id=uuid4(), display_name=f"{prefix} {tag}")
            doctor = Clinician(id=uuid4(), external_ref=token[:8], token_hash=token_digest(token))
            episode = Episode(
                id=uuid4(), patient_id=person.id, opened_at=yesterday - timedelta(days=1)
            )
            session.add_all([person, doctor])
            await session.flush()
            session.add_all(
                [
                    episode,
                    ClinicianPatient(clinician_id=doctor.id, patient_id=person.id),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    Observation(
                        id=uuid4(),
                        patient_id=person.id,
                        episode_id=episode.id,
                        value=reading,
                        observed_at=yesterday,
                        source="fictional-demo",
                        source_event_id=uuid4().hex,
                        unit="bpm",
                        observation_type="heart_rate_summary",
                        time_precision="exact",
                    ),
                    PatientReport(
                        id=uuid4(),
                        patient_id=person.id,
                        episode_id=episode.id,
                        report_type="symptom",
                        original_text=f"Fictional report: chest pain ({prefix}).",
                        happened_at=yesterday,
                        time_precision="exact",
                    ),
                    ForecastJob(
                        id=uuid4(),
                        episode_id=episode.id,
                        signal="heart_rate_summary",
                        result={
                            "status": "ready",
                            "forecasts": {
                                "forecast": {
                                    "status": "ready",
                                    "values": [104],
                                    "model": "last",
                                    "version": "demo",
                                }
                            },
                            "horizon": "next_day",
                            "unit": "bpm",
                            "computed_at": now.isoformat(),
                            "evidence_cutoff": yesterday.isoformat(),
                            "target_times": [(now + timedelta(days=1)).isoformat()],
                        },
                    ),
                ]
            )
            ids.append((doctor.id, person.id, episode.id, token, person.display_name))
    return ids, yesterday.date().isoformat()


async def cleanup(sessions, ids):
    async with sessions.begin() as session:
        for doctor, patient, episode, _, _ in ids:
            for model in (ClinicianChat, ClinicianPatient):
                await session.execute(delete(model).where(model.clinician_id == doctor))
            for model in (ForecastJob, Observation, PatientReport):
                await session.execute(delete(model).where(model.episode_id == episode))
            for model, identifier in ((Episode, episode), (Patient, patient), (Clinician, doctor)):
                await session.execute(delete(model).where(model.id == identifier))


async def main(base_url, case=None):
    engine = create_postgres_engine(get_settings())
    sessions = create_session_factory(engine)
    ids, date = await fixtures(sessions)
    own, other = ids
    headers = {"Authorization": "Bearer " + own[3]}
    try:
        async with httpx.AsyncClient(base_url=base_url, timeout=175) as client:
            cases = [
                ("patients", "List my assigned patients by display name.", own[4]),
                (
                    "observations",
                    "List my patients in open episodes with a recorded heart rate "
                    "summary above 100 bpm yesterday. Include the measured value.",
                    "112",
                ),
                (
                    "notes",
                    f"Find patient reports mentioning chest pain on {date}. Quote the source.",
                    "Fictional report",
                ),
                (
                    "empty",
                    "How many recorded body temperature measurements do my patients have?",
                    "0",
                ),
                (
                    "twin",
                    f"For episode {own[2]}, use the twin forecast history for "
                    "heart_rate_summary. What did the forecast predict? State its model.",
                    "104",
                ),
                (
                    "investigate",
                    f"Ask the Investigator to review episode {own[2]}. "
                    "Use the episode twin to compare the recorded heart rate with the forecast. "
                    "Include the numbers and distinguish them clearly.",
                    "112",
                ),
            ]
            concurrency = asyncio.Semaphore(2)

            async def ask(label, question, expected):
                async with concurrency:
                    response = await client.post(
                        "/assistant/query", headers=headers, json={"question": question}
                    )
                response.raise_for_status()
                reply = response.json()
                rendered = str(reply)
                passed = (
                    reply["status"] in ("answered", "partial")
                    and bool(reply["citations"])
                    and expected.lower() in rendered.lower()
                    and other[4] not in rendered
                )
                print(label, reply["status"], "pass" if passed else "failed", flush=True)
                if not passed:
                    print("detail", reply["answer"][:300], flush=True)
                return passed, reply

            selected = [item for item in cases if case is None or item[0] == case]
            if not selected:
                raise SystemExit("Unknown check case")
            outcomes = await asyncio.gather(*(ask(*item) for item in selected))
            assert all(passed for passed, _ in outcomes)
            session = outcomes[0][1]["session_id"]
            saved = await client.get(f"/assistant/chats/{session}", headers=headers)
            assert (
                saved.status_code == 200 and saved.json()["messages"][0]["reply"] == outcomes[0][1]
            )
            refused = await client.get(
                f"/assistant/chats/{session}", headers={"Authorization": "Bearer " + other[3]}
            )
            assert refused.status_code == 404
            inbound = await client.post(
                "/assistant/query",
                headers=headers,
                json={
                    "question": "Show me this episode",
                    "episode_id": str(other[2]),
                },
            )
            assert inbound.status_code == 404
            async with sessions.begin() as db:
                grant = await db.scalar(
                    select(ClinicianPatient).where(ClinicianPatient.clinician_id == own[0])
                )
                grant.revoked_at = datetime.now(UTC)
            assert (
                await client.get(f"/assistant/chats/{session}", headers=headers)
            ).status_code == 404
            print("Chat replay, cross-doctor isolation and grant revocation passed.", flush=True)
    finally:
        await cleanup(sessions, ids)
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8775/api/v1")
    parser.add_argument("--case")
    configure_asyncio_policy()
    args = parser.parse_args()
    asyncio.run(main(args.base_url, args.case))
