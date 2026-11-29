from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_postgres_session
from app.core.errors import AppError, ErrorCode
from app.models.errors import ErrorResponse
from app.models.observations import (
    DataCoverageResponse,
    IngestionJobResponse,
    ObservationBatch,
    ObservationBatchResponse,
    ObservationCorrection,
    ObservationCorrectionResponse,
    ObservationResponse,
    PatientReportCreate,
    PatientReportResponse,
    TimelineEvent,
)
from app.services.observations import (
    correct_observation,
    create_patient_report,
    get_episode_coverage,
    get_episode_timeline,
    get_ingestion_job,
    ingest_observation_batch,
    list_episode_observations,
    list_observation_corrections,
    list_patient_reports,
)

router = APIRouter(prefix="/episodes", tags=["Observations and timeline"])
jobs_router = APIRouter(prefix="/ingestion-jobs", tags=["Observations and timeline"])
corrections_router = APIRouter(prefix="/observations", tags=["Observations and timeline"])


@router.post(
    "/{episode_id}/observations/batches",
    response_model=ObservationBatchResponse,
    status_code=status.HTTP_201_CREATED,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
async def ingest_observations(
    episode_id: UUID,
    payload: ObservationBatch,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> ObservationBatchResponse:
    try:
        return await ingest_observation_batch(
            session, episode_id, payload, request.state.request_id
        )
    except IntegrityError as exc:
        raise AppError(
            ErrorCode.RESOURCE_CONFLICT,
            "An observation with this patient, source, and event ID already exists.",
            409,
        ) from exc


@router.get(
    "/{episode_id}/observations",
    response_model=list[ObservationResponse],
    responses={404: {"model": ErrorResponse}},
)
async def read_observations(
    episode_id: UUID,
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_postgres_session),
) -> list[ObservationResponse]:
    return await list_episode_observations(session, episode_id, limit, offset)


@router.post(
    "/{episode_id}/patient-reports",
    response_model=PatientReportResponse,
    status_code=status.HTTP_201_CREATED,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
async def create_report(
    episode_id: UUID,
    payload: PatientReportCreate,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> PatientReportResponse:
    return await create_patient_report(session, episode_id, payload, request.state.request_id)


@router.get(
    "/{episode_id}/patient-reports",
    response_model=list[PatientReportResponse],
    responses={404: {"model": ErrorResponse}},
)
async def read_reports(
    episode_id: UUID,
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_postgres_session),
) -> list[PatientReportResponse]:
    return await list_patient_reports(session, episode_id, limit, offset)


@router.get(
    "/{episode_id}/timeline",
    response_model=list[TimelineEvent],
    responses={404: {"model": ErrorResponse}},
)
async def read_timeline(
    episode_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_postgres_session),
) -> list[TimelineEvent]:
    return await get_episode_timeline(session, episode_id, limit, offset)


@router.get(
    "/{episode_id}/coverage",
    response_model=DataCoverageResponse,
    responses={404: {"model": ErrorResponse}},
)
async def read_coverage(
    episode_id: UUID,
    window_start: datetime,
    window_end: datetime,
    session: AsyncSession = Depends(get_postgres_session),
) -> DataCoverageResponse:
    for value in (window_start, window_end):
        if value.tzinfo is None or value.utcoffset() is None:
            raise AppError(
                ErrorCode.VALIDATION_ERROR, "Coverage times require a timezone offset.", 422
            )
    return await get_episode_coverage(session, episode_id, window_start, window_end)


@jobs_router.get("/{job_id}", response_model=IngestionJobResponse)
async def read_ingestion_job(
    job_id: UUID, session: AsyncSession = Depends(get_postgres_session)
) -> IngestionJobResponse:
    return await get_ingestion_job(session, job_id)


@corrections_router.post(
    "/{observation_id}/corrections",
    response_model=ObservationCorrectionResponse,
    status_code=status.HTTP_201_CREATED,
    responses={404: {"model": ErrorResponse}},
)
async def add_correction(
    observation_id: UUID,
    payload: ObservationCorrection,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> ObservationCorrectionResponse:
    return await correct_observation(session, observation_id, payload, request.state.request_id)


@corrections_router.get(
    "/{observation_id}/corrections",
    response_model=list[ObservationCorrectionResponse],
    responses={404: {"model": ErrorResponse}},
)
async def read_corrections(
    observation_id: UUID,
    session: AsyncSession = Depends(get_postgres_session),
) -> list[ObservationCorrectionResponse]:
    return await list_observation_corrections(session, observation_id)
