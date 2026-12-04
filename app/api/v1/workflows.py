from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_postgres_session
from app.models.errors import ErrorResponse
from app.models.workflows import (
    CaseEvidenceResponse,
    CaseInvestigationResponse,
    CaseQuestionsResponse,
    CaseReviewCompletion,
    CaseReviewSummaryResponse,
    ReminderAcknowledgeCreate,
    ReminderAcknowledgmentResponse,
    ReminderResponse,
    ReminderScheduleCreate,
    ReminderScheduleResponse,
    ReminderSubscription,
    WorkflowCaseCreate,
    WorkflowCaseDecisionCreate,
    WorkflowCaseDecisionResponse,
    WorkflowCaseReplyCreate,
    WorkflowCaseReplyResponse,
    WorkflowCaseResponse,
)
from app.services.workflows import (
    acknowledge_reminder,
    create_case,
    create_case_reply,
    create_reminder,
    decide_case,
    get_case,
    get_case_evidence_view,
    get_case_questions_view,
    get_case_review_summary,
    list_episode_cases,
    list_episode_reminder_schedules,
    list_episode_reminders,
    list_subscribed_reminders,
    set_reminder_subscription,
)

episode_router = APIRouter(prefix="/episodes", tags=["Cases and reminders"])
case_router = APIRouter(prefix="/cases", tags=["Cases and reminders"])
reminder_router = APIRouter(prefix="/reminders", tags=["Cases and reminders"])


def _case_response(case) -> WorkflowCaseResponse:
    return WorkflowCaseResponse(
        id=case.id,
        episode_id=case.episode_id,
        case_type=case.case_type,
        reason=case.reason,
        question=case.question,
        status=case.status,
        thread_id=case.thread_id,
        version=case.version,
        created_at=case.created_at,
        updated_at=case.updated_at,
        replies=[
            WorkflowCaseReplyResponse(
                id=reply.id,
                case_id=reply.case_id,
                client_message_id=reply.client_message_id,
                message=reply.message,
                status="received",
                created_at=reply.created_at,
            )
            for reply in getattr(case, "replies", [])
        ],
        decisions=[
            WorkflowCaseDecisionResponse.model_validate(decision)
            for decision in getattr(case, "decisions", [])
        ],
    )


@episode_router.post(
    "/{episode_id}/cases",
    response_model=WorkflowCaseResponse,
    status_code=status.HTTP_201_CREATED,
    responses={404: {"model": ErrorResponse}},
)
async def create_workflow_case(
    episode_id: UUID,
    payload: WorkflowCaseCreate,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> WorkflowCaseResponse:
    case = await create_case(session, episode_id, payload, request.state.request_id)
    return _case_response(case)


@case_router.get(
    "/{case_id}", response_model=WorkflowCaseResponse, responses={404: {"model": ErrorResponse}}
)
async def read_workflow_case(
    case_id: UUID,
    session: AsyncSession = Depends(get_postgres_session),
) -> WorkflowCaseResponse:
    return _case_response(await get_case(session, case_id))


@case_router.post(
    "/{case_id}/replies",
    response_model=WorkflowCaseReplyResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
async def reply_to_workflow_case(
    case_id: UUID,
    payload: WorkflowCaseReplyCreate,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> WorkflowCaseReplyResponse:
    case, reply = await create_case_reply(session, case_id, payload, request.state.request_id)
    return WorkflowCaseReplyResponse(
        id=reply.id,
        case_id=reply.case_id,
        client_message_id=reply.client_message_id,
        message=reply.message,
        status="received",
        created_at=reply.created_at,
    )


@case_router.post(
    "/{case_id}/decisions",
    response_model=WorkflowCaseResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
async def record_case_decision(
    case_id: UUID,
    payload: WorkflowCaseDecisionCreate,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> WorkflowCaseResponse:
    await decide_case(session, case_id, payload, request.state.request_id)
    return _case_response(await get_case(session, case_id))


@episode_router.post(
    "/{episode_id}/reminders",
    response_model=ReminderResponse,
    status_code=status.HTTP_201_CREATED,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
async def schedule_episode_reminder(
    episode_id: UUID,
    payload: ReminderScheduleCreate,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> ReminderResponse:
    reminder = await create_reminder(session, episode_id, payload, request.state.request_id)
    return ReminderResponse.model_validate(reminder)


@episode_router.get(
    "/{episode_id}/reminders",
    response_model=list[ReminderResponse],
    responses={404: {"model": ErrorResponse}},
)
async def read_episode_reminders(
    episode_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_postgres_session),
) -> list[ReminderResponse]:
    return [
        ReminderResponse.model_validate(item)
        for item in await list_episode_reminders(session, episode_id, limit, offset)
    ]


@episode_router.get(
    "/{episode_id}/reminder-schedules",
    response_model=list[ReminderScheduleResponse],
    responses={404: {"model": ErrorResponse}},
)
async def read_episode_reminder_schedules(
    episode_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_postgres_session),
) -> list[ReminderScheduleResponse]:
    return [
        ReminderScheduleResponse.model_validate(item)
        for item in await list_episode_reminder_schedules(session, episode_id, limit, offset)
    ]


@reminder_router.post(
    "/{reminder_id}/acknowledgments",
    response_model=ReminderAcknowledgmentResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
async def acknowledge_episode_reminder(
    reminder_id: UUID,
    payload: ReminderAcknowledgeCreate,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> ReminderAcknowledgmentResponse:
    _, acknowledgment = await acknowledge_reminder(
        session, reminder_id, payload, request.state.request_id
    )
    return ReminderAcknowledgmentResponse(
        reminder_id=reminder_id,
        acknowledgment=acknowledgment.acknowledgment,
        patient_report_id=acknowledgment.report_id,
        acknowledged_at=acknowledgment.acknowledged_at,
    )


@case_router.post(
    "/{case_id}/investigations",
    response_model=CaseInvestigationResponse,
    status_code=status.HTTP_201_CREATED,
    responses={404: {"model": ErrorResponse}},
)
async def run_case_investigation(
    case_id: UUID,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> CaseInvestigationResponse:
    await get_case(session, case_id)
    from app.services.agents.investigator import investigate_case

    clients = request.app.state.clients
    sessions = clients.sessions
    row = await investigate_case(
        sessions, clients, request.app.state.settings.neo4j_database, case_id
    )
    return CaseInvestigationResponse.model_validate(row)


@case_router.get(
    "/{case_id}/evidence",
    response_model=CaseEvidenceResponse,
    responses={404: {"model": ErrorResponse}},
)
async def read_case_evidence(
    case_id: UUID,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> CaseEvidenceResponse:
    clients = request.app.state.clients
    data = await get_case_evidence_view(
        session, clients.neo4j, request.app.state.settings.neo4j_database, case_id
    )
    return CaseEvidenceResponse.model_validate(data)


@case_router.get(
    "/{case_id}/questions",
    response_model=CaseQuestionsResponse,
    responses={404: {"model": ErrorResponse}},
)
async def read_case_questions(
    case_id: UUID,
    session: AsyncSession = Depends(get_postgres_session),
) -> CaseQuestionsResponse:
    return CaseQuestionsResponse.model_validate(await get_case_questions_view(session, case_id))


@case_router.get(
    "/{case_id}/review-summary",
    response_model=CaseReviewSummaryResponse,
    responses={404: {"model": ErrorResponse}},
)
async def read_case_review_summary(
    case_id: UUID,
    session: AsyncSession = Depends(get_postgres_session),
) -> CaseReviewSummaryResponse:
    return CaseReviewSummaryResponse.model_validate(await get_case_review_summary(session, case_id))


@case_router.post("/{case_id}/review-completion", response_model=WorkflowCaseResponse)
async def complete_case_review(
    case_id: UUID,
    payload: CaseReviewCompletion,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> WorkflowCaseResponse:
    return await record_case_decision(
        case_id,
        WorkflowCaseDecisionCreate(decision="review_complete", **payload.model_dump()),
        request,
        session,
    )


@episode_router.put("/{episode_id}/reminder-subscription", response_model=ReminderSubscription)
async def update_reminder_subscription(
    episode_id: UUID,
    payload: ReminderSubscription,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> ReminderSubscription:
    await set_reminder_subscription(session, episode_id, payload.enabled, request.state.request_id)
    return payload


@episode_router.get(
    "/{episode_id}/reminder-subscription/messages", response_model=list[ReminderResponse]
)
async def read_reminder_messages(
    episode_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_postgres_session),
) -> list[ReminderResponse]:
    return [
        ReminderResponse.model_validate(item)
        for item in await list_subscribed_reminders(session, episode_id, limit, offset)
    ]


@episode_router.get("/{episode_id}/cases", response_model=list[WorkflowCaseResponse])
async def read_episode_cases(
    episode_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_postgres_session),
) -> list[WorkflowCaseResponse]:
    return [
        _case_response(case)
        for case in await list_episode_cases(session, episode_id, limit, offset)
    ]
