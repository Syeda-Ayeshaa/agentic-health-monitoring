from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_postgres_session
from app.core.errors import AppError, ErrorCode
from app.models.care_plans import (
    CarePlanApproval,
    CarePlanCreate,
    CarePlanDraftUpdate,
    CarePlanListItem,
    CarePlanResponse,
    CarePlanVersionCreate,
    CarePlanVersionResponse,
)
from app.models.errors import ErrorResponse
from app.services.care_plans import (
    approve_care_plan_version,
    create_care_plan,
    create_care_plan_version,
    get_active_episode_care_plan,
    get_care_plan,
    list_episode_care_plans,
    update_care_plan_draft,
)

episode_router = APIRouter(prefix="/episodes", tags=["Care plans"])
care_plan_router = APIRouter(prefix="/care-plans", tags=["Care plans"])


def _plan_response(plan, versions) -> CarePlanResponse:
    return CarePlanResponse(
        id=plan.id,
        episode_id=plan.episode_id,
        versions=[CarePlanVersionResponse.model_validate(version) for version in versions],
    )


@episode_router.post(
    "/{episode_id}/care-plans",
    response_model=CarePlanResponse,
    status_code=status.HTTP_201_CREATED,
    responses={404: {"model": ErrorResponse}},
)
async def create_care_plan_endpoint(
    episode_id: UUID,
    payload: CarePlanCreate,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> CarePlanResponse:
    plan, versions = await create_care_plan(session, episode_id, payload, request.state.request_id)
    return _plan_response(plan, versions)


@episode_router.get(
    "/{episode_id}/care-plans/active",
    response_model=CarePlanVersionResponse,
    responses={404: {"model": ErrorResponse}},
)
async def read_active_care_plan(
    episode_id: UUID,
    session: AsyncSession = Depends(get_postgres_session),
) -> CarePlanVersionResponse:
    result = await get_active_episode_care_plan(session, episode_id)
    if result is None:
        raise AppError(ErrorCode.NOT_FOUND, "No active care plan exists for this episode.", 404)
    _, version = result
    return CarePlanVersionResponse.model_validate(version)


@episode_router.get(
    "/{episode_id}/care-plans",
    response_model=list[CarePlanListItem],
    responses={404: {"model": ErrorResponse}},
)
async def read_episode_care_plans(
    episode_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_postgres_session),
) -> list[CarePlanListItem]:
    items = await list_episode_care_plans(session, episode_id, limit, offset)
    return [
        CarePlanListItem(
            id=plan.id,
            episode_id=plan.episode_id,
            latest_version=CarePlanVersionResponse.model_validate(version),
        )
        for plan, version in items
        if version is not None
    ]


@care_plan_router.get(
    "/{care_plan_id}", response_model=CarePlanResponse, responses={404: {"model": ErrorResponse}}
)
async def read_care_plan(
    care_plan_id: UUID,
    session: AsyncSession = Depends(get_postgres_session),
) -> CarePlanResponse:
    plan, versions = await get_care_plan(session, care_plan_id)
    return _plan_response(plan, versions)


@care_plan_router.patch(
    "/{care_plan_id}",
    response_model=CarePlanResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
async def edit_care_plan_draft(
    care_plan_id: UUID,
    payload: CarePlanDraftUpdate,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> CarePlanResponse:
    plan, versions = await update_care_plan_draft(
        session, care_plan_id, payload, request.state.request_id
    )
    return _plan_response(plan, versions)


@care_plan_router.post(
    "/{care_plan_id}/versions",
    response_model=CarePlanResponse,
    status_code=status.HTTP_201_CREATED,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
async def create_care_plan_version_endpoint(
    care_plan_id: UUID,
    payload: CarePlanVersionCreate,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> CarePlanResponse:
    plan, versions = await create_care_plan_version(
        session, care_plan_id, payload, request.state.request_id
    )
    return _plan_response(plan, versions)


@care_plan_router.post(
    "/{care_plan_id}/approve",
    response_model=CarePlanResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
async def approve_care_plan(
    care_plan_id: UUID,
    payload: CarePlanApproval,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> CarePlanResponse:
    plan, versions = await approve_care_plan_version(
        session, care_plan_id, payload, request.state.request_id
    )
    return _plan_response(plan, versions)
