from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ErrorCode
from app.models.entities import AuditEvent, GraphOutboxEvent, Patient
from app.models.patients import PatientCreate


async def create_patient(session: AsyncSession, data: PatientCreate, request_id: str) -> Patient:
    patient = Patient(display_name=data.display_name.strip(), external_ref=data.external_ref)
    try:
        async with session.begin():
            session.add(patient)
            await session.flush()
            session.add(
                AuditEvent(
                    event_type="patient.created",
                    resource_type="patient",
                    resource_id=patient.id,
                    request_id=request_id,
                    details={},
                )
            )
            await session.flush()
            session.add(
                GraphOutboxEvent(
                    aggregate_type="patient",
                    aggregate_id=patient.id,
                    event_type="patient.upsert",
                    payload={"patient_id": str(patient.id)},
                )
            )
    except IntegrityError as exc:
        raise AppError(
            ErrorCode.RESOURCE_CONFLICT,
            "A patient with this external reference already exists.",
            409,
        ) from exc
    return patient


async def get_patient(session: AsyncSession, patient_id: UUID) -> Patient:
    patient = await session.scalar(select(Patient).where(Patient.id == patient_id))
    if patient is None:
        raise AppError(ErrorCode.NOT_FOUND, "Patient not found.", 404)
    return patient
