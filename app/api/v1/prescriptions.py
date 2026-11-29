from uuid import UUID

from fastapi import APIRouter, Depends, File, Request, UploadFile, status
from fastapi.responses import FileResponse
from langchain_google_genai import ChatGoogleGenerativeAI
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_llm, get_postgres_session
from app.models.care_plans import CarePlanVersionResponse
from app.models.errors import ErrorResponse
from app.models.prescriptions import PrescriptionExtractionResponse
from app.services.prescriptions import get_prescription_document, ingest_prescription

router = APIRouter(prefix="/episodes", tags=["Prescription intake"])
documents_router = APIRouter(prefix="/prescription-documents", tags=["Prescription intake"])


@router.post(
    "/{episode_id}/prescription-documents",
    response_model=PrescriptionExtractionResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
        415: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
async def upload_prescription(
    episode_id: UUID,
    request: Request,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_postgres_session),
    llm: ChatGoogleGenerativeAI = Depends(get_llm),
) -> PrescriptionExtractionResponse:
    settings = request.app.state.settings
    data = await file.read(settings.prescription_max_upload_bytes + 1)
    document, plan, version, extraction = await ingest_prescription(
        session=session,
        llm=llm,
        settings=settings,
        episode_id=episode_id,
        filename=file.filename or "prescription",
        media_type=file.content_type or "",
        data=data,
        request_id=request.state.request_id,
    )
    return PrescriptionExtractionResponse(
        document_id=document.id,
        care_plan={
            "id": plan.id,
            "episode_id": plan.episode_id,
            "versions": [CarePlanVersionResponse.model_validate(version)],
        },
        extraction=extraction,
        approval_required=True,
    )


@documents_router.get("/{document_id}/content", response_class=FileResponse)
async def read_prescription_source(
    document_id: UUID,
    session: AsyncSession = Depends(get_postgres_session),
) -> FileResponse:
    document, path = await get_prescription_document(session, document_id)
    return FileResponse(path, media_type=document.media_type, filename=document.original_filename)
