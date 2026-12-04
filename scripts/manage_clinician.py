"""Provision local clinician credentials and patient grants using trusted database access."""

import argparse
import asyncio
from datetime import UTC, datetime
from secrets import token_urlsafe
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.clients.postgres import create_postgres_engine, create_session_factory
from app.core.asyncio_compat import configure_asyncio_policy
from app.models.entities import Clinician, ClinicianPatient, Patient
from app.services.clinician_access import token_digest
from app.settings import get_settings


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "rotate", "grant", "revoke"))
    parser.add_argument("clinician_ref")
    parser.add_argument("--patient", type=UUID)
    parser.add_argument("--timezone", default="UTC")
    args = parser.parse_args()
    if args.action in {"grant", "revoke"} and args.patient is None:
        parser.error("grant and revoke require --patient")

    token = None
    engine = create_postgres_engine(get_settings())
    sessions = create_session_factory(engine)
    try:
        async with sessions.begin() as session:
            clinician = await session.scalar(
                select(Clinician)
                .where(Clinician.external_ref == args.clinician_ref)
                .with_for_update()
            )
            if args.action == "create":
                if clinician is not None:
                    raise SystemExit("Clinician already exists")
                ZoneInfo(args.timezone)
                token = token_urlsafe(32)
                session.add(
                    Clinician(
                        external_ref=args.clinician_ref,
                        token_hash=token_digest(token),
                        timezone=args.timezone,
                    )
                )
            elif clinician is None:
                raise SystemExit("Clinician not found")
            elif args.action == "rotate":
                token = token_urlsafe(32)
                clinician.token_hash = token_digest(token)
            else:
                if await session.get(Patient, args.patient) is None:
                    raise SystemExit("Patient not found")
                grant = await session.get(ClinicianPatient, (clinician.id, args.patient))
                if grant is None and args.action == "revoke":
                    raise SystemExit("Patient grant not found")
                if grant is None:
                    session.add(
                        ClinicianPatient(clinician_id=clinician.id, patient_id=args.patient)
                    )
                else:
                    grant.revoked_at = datetime.now(UTC) if args.action == "revoke" else None
    finally:
        await engine.dispose()
    if token:
        print(token)


if __name__ == "__main__":
    configure_asyncio_policy()
    asyncio.run(main())
