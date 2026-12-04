import base64
import hashlib
import json
import logging
import mimetypes
from pathlib import Path
from uuid import UUID, uuid4

from langchain_google_genai import ChatGoogleGenerativeAI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ErrorCode
from app.models.care_plans import CarePlanContent
from app.models.entities import (
    AuditEvent,
    CarePlan,
    CarePlanVersion,
    Episode,
    GraphOutboxEvent,
    PrescriptionDocument,
)
from app.models.prescriptions import PrescriptionExtraction
from app.services.agents.prompts import (
    PRESCRIPTION_EXTRACTION_PROMPT,
    PRESCRIPTION_EXTRACTION_PROMPT_VERSION,
)
from app.services.episodes import require_open_episode
from app.settings import Settings

ALLOWED_TYPES = {"application/pdf", "image/jpeg", "image/png", "image/webp"}
logger = logging.getLogger(__name__)


def _image_part(data: bytes, media_type: str) -> dict:
    encoded = base64.b64encode(data).decode("ascii")
    return {"type": "image_url", "image_url": {"url": f"data:{media_type};base64,{encoded}"}}


async def _extract(llm: ChatGoogleGenerativeAI, data: bytes, media_type: str, settings: Settings):
    content: list[dict] = [{"type": "text", "text": "Extract fields from this source document."}]
    if media_type == "application/pdf":
        try:
            import pymupdf as fitz
        except ImportError as exc:
            raise AppError(
                ErrorCode.DEPENDENCY_UNAVAILABLE, "PDF processing is unavailable.", 503
            ) from exc
        try:
            document = fitz.open(stream=data, filetype="pdf")
        except Exception as exc:
            raise AppError(
                ErrorCode.DOCUMENT_UNSUPPORTED, "The PDF document is invalid or corrupted.", 415
            ) from exc
        try:
            if document.page_count > settings.prescription_max_pages:
                raise AppError(
                    ErrorCode.DOCUMENT_UNSUPPORTED, "The PDF exceeds the page limit.", 413
                )
            for index, page in enumerate(document, start=1):
                page_text = page.get_text().strip()
                if page_text:
                    content.append({"type": "text", "text": f"[Page {index}]\n{page_text}"})
                else:
                    content.append(
                        {"type": "text", "text": f"[Page {index} is scanned; inspect its image.]"}
                    )
                    page_png = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5)).tobytes("png")
                    content.append(_image_part(page_png, "image/png"))
        finally:
            document.close()
    else:
        content.append(_image_part(data, media_type))
    response = await llm.ainvoke(
        [
            {
                "role": "system",
                "content": (
                    PRESCRIPTION_EXTRACTION_PROMPT
                    + " Return one JSON object matching this schema. Use page 1 for a "
                    "single image. Use null for missing scalars and arrays for list fields. "
                    + json.dumps(PrescriptionExtraction.model_json_schema())
                ),
            },
            {"role": "user", "content": content},
        ]
    )
    raw = response.content
    if not isinstance(raw, str):
        raw = "".join(part.get("text", "") for part in raw if isinstance(part, dict))
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        raise ValueError("Provider response did not contain a JSON object")
    return PrescriptionExtraction.model_validate_json(raw[start : end + 1])


def _care_plan_content(extraction: PrescriptionExtraction) -> dict:
    # Conversion must not erase the provider's original fields or evidence.
    extraction = extraction.model_copy(deep=True)
    unresolved = list(extraction.unresolved_fields)
    medications = []
    for medication in extraction.medications:
        missing = list(medication.unresolved_fields)
        for field in ("medication_name", "strength", "dose", "route", "schedule", "duration"):
            if getattr(medication, field) is None and field not in missing:
                missing.append(field)
            if getattr(medication, field) is not None:
                evidence = medication.evidence.get(field)
                if evidence is None or not evidence.quote or evidence.page is None:
                    setattr(medication, field, None)
                    if field not in missing:
                        missing.append(field)
        medication.unresolved_fields = missing
        medications.append(
            {
                "medication_name": medication.medication_name or "Unresolved medication",
                "strength": medication.strength,
                "dose": medication.dose,
                "route": medication.route,
                "schedule": medication.schedule,
                "duration": medication.duration,
                "unresolved_fields": sorted(set(missing)),
            }
        )
        unresolved.extend(f"medications[{len(medications) - 1}].{name}" for name in missing)
    monitoring = []
    for item in extraction.monitoring_instructions:
        if item.instruction and (not item.evidence.quote or item.evidence.page is None):
            item.instruction = None
            item.unresolved = True
        monitoring.append(
            {
                "name": item.instruction or "Unresolved monitoring instruction",
                "target": None,
                "schedule": item.schedule,
                "unresolved_fields": ["instruction"] if not item.instruction else [],
            }
        )
        if item.instruction is None or item.unresolved:
            unresolved.append("monitoring_instruction")
    reminders = []
    for item in extraction.follow_up_instructions:
        if item.instruction and (not item.evidence.quote or item.evidence.page is None):
            item.instruction = None
            item.unresolved = True
        reminders.append(
            {
                "instruction": item.instruction or "Unresolved follow-up instruction",
                "schedule": item.schedule,
                "unresolved_fields": ["instruction"] if not item.instruction else [],
            }
        )
        if item.instruction is None or item.unresolved:
            unresolved.append("follow_up_instruction")
    return CarePlanContent.model_validate(
        {
            "medications": medications,
            "monitoring_goals": monitoring,
            "reminders": reminders,
            "review_window": None,
            "prerequisites": [],
            "unresolved_fields": sorted(set(unresolved)),
        }
    ).model_dump(mode="json")


async def get_prescription_document(session: AsyncSession, document_id: UUID):
    document = await session.get(PrescriptionDocument, document_id)
    if document is None:
        raise AppError(ErrorCode.NOT_FOUND, "Prescription document not found.", 404)
    path = Path(document.storage_path).resolve()
    if not path.is_file():
        raise AppError(ErrorCode.NOT_FOUND, "Prescription source file is unavailable.", 404)
    return document, path


async def ingest_prescription(
    session: AsyncSession,
    llm: ChatGoogleGenerativeAI,
    settings: Settings,
    episode_id: UUID,
    filename: str,
    media_type: str,
    data: bytes,
    request_id: str,
):
    if media_type not in ALLOWED_TYPES:
        raise AppError(
            ErrorCode.DOCUMENT_UNSUPPORTED, "Upload a PDF, JPEG, PNG, or WebP file.", 415
        )
    if not data or len(data) > settings.prescription_max_upload_bytes:
        raise AppError(
            ErrorCode.DOCUMENT_UNSUPPORTED,
            "The document is empty or exceeds the upload limit.",
            413,
        )
    signatures = {
        "application/pdf": data.startswith(b"%PDF-"),
        "image/jpeg": data.startswith(b"\xff\xd8\xff"),
        "image/png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/webp": data.startswith(b"RIFF") and data[8:12] == b"WEBP",
    }
    if not signatures.get(media_type, False):
        raise AppError(
            ErrorCode.DOCUMENT_UNSUPPORTED, "File content does not match its media type.", 415
        )
    episode = await session.scalar(select(Episode).where(Episode.id == episode_id))
    if episode is None:
        raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
    if episode.status != "open":
        raise AppError(ErrorCode.RESOURCE_CONFLICT, "Episode is closed.", 409)
    await session.rollback()
    try:
        extraction = await _extract(llm, data, media_type, settings)
        content = _care_plan_content(extraction)
    except AppError:
        raise
    except Exception as exc:
        logger.warning("Prescription extraction failed", extra={"outcome": type(exc).__name__})
        raise AppError(
            ErrorCode.PROVIDER_UNAVAILABLE, "Prescription extraction failed; retry later.", 503
        ) from exc

    safe_name = Path(filename).name[:255] or "prescription"
    digest = hashlib.sha256(data).hexdigest()
    storage_dir = settings.prescription_storage_dir.resolve()
    if not storage_dir.is_relative_to(Path.cwd().resolve()):
        raise AppError(
            ErrorCode.CONFIGURATION_ERROR,
            "Prescription storage must remain under the application directory.",
            500,
        )
    storage_dir.mkdir(parents=True, exist_ok=True)
    storage_path = storage_dir / f"{uuid4().hex}{mimetypes.guess_extension(media_type) or '.bin'}"
    storage_path.write_bytes(data)
    try:
        async with session.begin():
            await require_open_episode(session, episode_id)
            plan = CarePlan(episode_id=episode_id)
            session.add(plan)
            await session.flush()
            version = CarePlanVersion(
                care_plan_id=plan.id,
                version_number=1,
                title=extraction.title or "Prescription review required",
                content=content,
                source="prescription_extraction",
                author_ref=None,
            )
            document = PrescriptionDocument(
                episode_id=episode_id,
                care_plan_id=plan.id,
                original_filename=safe_name,
                media_type=media_type,
                sha256=digest,
                storage_path=str(storage_path),
                extraction=extraction.model_dump(mode="json"),
                prompt_version=PRESCRIPTION_EXTRACTION_PROMPT_VERSION,
                model_name=settings.llm_model,
            )
            session.add_all(
                [
                    version,
                    document,
                    AuditEvent(
                        event_type="prescription.extracted_to_draft",
                        resource_type="care_plan",
                        resource_id=plan.id,
                        request_id=request_id,
                        details={"version": 1},
                    ),
                    GraphOutboxEvent(
                        aggregate_type="episode",
                        aggregate_id=episode_id,
                        event_type="care_plan.upsert",
                        payload={
                            "episode_id": str(episode_id),
                            "care_plan_id": str(plan.id),
                        },
                    ),
                ]
            )
            await session.flush()
    except Exception:
        storage_path.unlink(missing_ok=True)
        raise
    return document, plan, version, extraction
