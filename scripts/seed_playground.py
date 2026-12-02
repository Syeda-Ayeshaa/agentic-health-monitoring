import asyncio

from sqlalchemy import select

from app.clients.postgres import create_postgres_engine, create_session_factory
from app.models.entities import Episode, Patient
from app.models.observations import ObservationBatch
from app.services.observations import ingest_observation_batch
from app.settings import get_settings


async def main():
    engine = create_postgres_engine(get_settings())
    sessions = create_session_factory(engine)
    try:
        for index, name in enumerate(
            ["Fictional Meera Rao", "Fictional Devika Shah", "Fictional Arjun Sen"]
        ):
            async with sessions() as session:
                patient = await session.scalar(
                    select(Patient).where(Patient.external_ref == f"phase8-playground-{index}")
                )
                if patient is None:
                    patient = Patient(display_name=name, external_ref=f"phase8-playground-{index}")
                    session.add(patient)
                    await session.flush()
                    episode = Episode(patient_id=patient.id)
                    session.add(episode)
                    await session.commit()
                else:
                    episode = await session.scalar(
                        select(Episode).where(Episode.patient_id == patient.id)
                    )
                episode_id = episode.id
                await session.commit()
                payload = ObservationBatch(
                    source="fictional-phase8",
                    observations=[
                        dict(
                            source_event_id=f"sample-{n}",
                            observation_type="glucose",
                            observed_at=f"2026-12-01T{8 + n:02}:00:00Z",
                            time_precision="exact",
                            value=90 + index * 40 + n * 5,
                            unit="mg/dL",
                        )
                        for n in range(6)
                    ],
                )
                await ingest_observation_batch(session, episode_id, payload, "phase8-playground")
                print(name, episode.id)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
