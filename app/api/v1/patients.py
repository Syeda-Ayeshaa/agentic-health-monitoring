from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_postgres_session
from app.models.episodes import EpisodeResponse
from app.models.errors import ErrorResponse
from app.models.patients import PatientCreate, PatientResponse
from app.services.episodes import list_patient_episodes
from app.services.patients import create_patient, get_patient

router = APIRouter(prefix="/patients", tags=["Patients"])


@router.post(
    "",
    response_model=PatientResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse}},
)
async def create_patient_endpoint(
    payload: PatientCreate,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> PatientResponse:
    return await create_patient(session, payload, request.state.request_id)


@router.get(
    "/{patient_id}", response_model=PatientResponse, responses={404: {"model": ErrorResponse}}
)
async def read_patient(
    patient_id: UUID,
    session: AsyncSession = Depends(get_postgres_session),
) -> PatientResponse:
    return await get_patient(session, patient_id)


@router.get(
    "/{patient_id}/episodes",
    response_model=list[EpisodeResponse],
    responses={404: {"model": ErrorResponse}},
)
async def read_patient_episodes(
    patient_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_postgres_session),
) -> list[EpisodeResponse]:
    return await list_patient_episodes(session, patient_id, limit, offset)
