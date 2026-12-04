from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy import select

from app.api.dependencies import get_clients
from app.clients.container import Clients
from app.core.errors import AppError, ErrorCode
from app.models.assistant import ClinicianQuestion, ClinicianReply
from app.models.entities import ClinicianChat, Episode, ForecastJob
from app.services.agents.clinician_chat import get_chat, run_clinician_chat
from app.services.agents.record_queries import (
    RecordScope,
    describe_clinical_schema,
    execute_clinical_select,
)
from app.services.clinician_access import authenticate_clinician, require_episode, visible_patients
from app.services.forecast import SIGNALS, queue_forecasts

router = APIRouter(prefix="/assistant", tags=["Assistant"])


async def clinician_identity(
    clients: Clients = Depends(get_clients), authorization: str | None = Header(default=None)
) -> RecordScope:
    return await authenticate_clinician(clients.sessions, authorization)


@router.post("/query", response_model=ClinicianReply)
async def ask_assistant(
    data: ClinicianQuestion,
    request: Request,
    clients: Clients = Depends(get_clients),
    actor: RecordScope = Depends(clinician_identity),
) -> ClinicianReply:
    return await run_clinician_chat(clients, request.app.state.settings.neo4j_database, actor, data)


@router.get("/chats")
async def list_chats(
    clients: Clients = Depends(get_clients),
    actor: RecordScope = Depends(clinician_identity),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    async with clients.sessions() as session:
        patients = await visible_patients(session, actor)
        rows = await session.execute(
            select(ClinicianChat.id, ClinicianChat.title, ClinicianChat.updated_at)
            .where(
                ClinicianChat.clinician_id == actor.clinician_id,
                ClinicianChat.patient_ids.contained_by(sorted(patients)),
            )
            .order_by(ClinicianChat.updated_at.desc(), ClinicianChat.id)
            .offset(offset)
            .limit(limit)
        )
        return [dict(row) for row in rows.mappings()]


@router.get("/chats/{session_id}")
async def read_chat(
    session_id: UUID,
    clients: Clients = Depends(get_clients),
    actor: RecordScope = Depends(clinician_identity),
):
    async with clients.sessions() as session:
        chat = await get_chat(session, actor, session_id)
        return {"id": chat.id, "title": chat.title, "messages": chat.messages}


@router.get("/records/{view}/{record_id}")
async def read_record(
    view: str,
    record_id: UUID,
    clients: Clients = Depends(get_clients),
    actor: RecordScope = Depends(clinician_identity),
):
    schema = await describe_clinical_schema(clients.sessions, actor)
    if view not in schema or "id" not in schema[view]["columns"]:
        raise AppError(ErrorCode.NOT_FOUND, "Record not available.", 404)
    result = await execute_clinical_select(
        clients.sessions, actor, schema, f"SELECT * FROM {view} WHERE id='{record_id}'"
    )
    if not result["rows"]:
        raise AppError(ErrorCode.NOT_FOUND, "Record not available.", 404)
    return {"source": view, "record": dict(zip(result["columns"], result["rows"][0]))}


@router.post("/episodes/{episode_id}/forecasts/{signal}", status_code=202)
async def request_forecast(
    episode_id: UUID,
    signal: str,
    request: Request,
    clients: Clients = Depends(get_clients),
    actor: RecordScope = Depends(clinician_identity),
):
    if signal not in SIGNALS:
        raise AppError(ErrorCode.NOT_FOUND, "Signal not available.", 404)
    async with clients.sessions.begin() as session:
        await require_episode(session, actor, episode_id)
        episode = await session.get(Episode, episode_id, with_for_update=True)
        if episode.status != "open":
            raise AppError(ErrorCode.RESOURCE_CONFLICT, "Episode is closed.", 409)
        queued = await session.scalar(
            select(ForecastJob.id)
            .where(
                ForecastJob.episode_id == episode_id,
                ForecastJob.signal == signal,
                ForecastJob.result.is_(None),
            )
            .limit(1)
        )
        if queued is None:
            queue_forecasts(session, episode_id, {signal}, request.state.request_id)
    return {"status": "queued" if queued is None else "pending", "signal": signal}
