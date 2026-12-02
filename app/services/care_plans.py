from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, ErrorCode
from app.models.care_plans import (
    CarePlanApproval,
    CarePlanCreate,
    CarePlanDraftUpdate,
    CarePlanVersionCreate,
)
from app.models.entities import (
    AuditEvent,
    CarePlan,
    CarePlanVersion,
    Episode,
    GraphOutboxEvent,
)
from app.services.reminder_schedules import activate_version_schedules


def _add_graph_event(session: AsyncSession, plan: CarePlan) -> None:
    session.add(
        GraphOutboxEvent(
            aggregate_type="episode",
            aggregate_id=plan.episode_id,
            event_type="care_plan.upsert",
            payload={"episode_id": str(plan.episode_id), "care_plan_id": str(plan.id)},
        )
    )


async def _get_plan_for_update(session: AsyncSession, care_plan_id: UUID) -> CarePlan:
    plan = await session.scalar(
        select(CarePlan).where(CarePlan.id == care_plan_id).with_for_update()
    )
    if plan is None:
        raise AppError(ErrorCode.NOT_FOUND, "Care plan not found.", 404)
    return plan


async def _latest_version(session: AsyncSession, care_plan_id: UUID) -> CarePlanVersion | None:
    return await session.scalar(
        select(CarePlanVersion)
        .where(CarePlanVersion.care_plan_id == care_plan_id)
        .order_by(CarePlanVersion.version_number.desc())
        .limit(1)
    )


async def create_care_plan(
    session: AsyncSession, episode_id: UUID, data: CarePlanCreate, request_id: str
) -> tuple[CarePlan, list[CarePlanVersion]]:
    async with session.begin():
        episode_exists = await session.scalar(select(Episode.id).where(Episode.id == episode_id))
        if episode_exists is None:
            raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
        plan = CarePlan(episode_id=episode_id)
        session.add(plan)
        await session.flush()
        version = CarePlanVersion(
            care_plan_id=plan.id,
            version_number=1,
            title=data.title,
            content=data.content.model_dump(mode="json"),
            author_ref=data.author_ref,
            source="clinician_entry",
        )
        session.add(version)
        session.add(
            AuditEvent(
                event_type="care_plan.draft_created",
                resource_type="care_plan",
                resource_id=plan.id,
                request_id=request_id,
                details={"version": 1},
            )
        )
        _add_graph_event(session, plan)
        await session.flush()
    return plan, [version]


async def update_care_plan_draft(
    session: AsyncSession, care_plan_id: UUID, data: CarePlanDraftUpdate, request_id: str
) -> tuple[CarePlan, list[CarePlanVersion]]:
    async with session.begin():
        plan = await _get_plan_for_update(session, care_plan_id)
        version = await _latest_version(session, care_plan_id)
        if version is None:
            raise AppError(ErrorCode.NOT_FOUND, "Care plan version not found.", 404)
        if version.status != "draft":
            raise AppError(
                ErrorCode.RESOURCE_CONFLICT,
                "Only the latest draft version can be edited.",
                409,
            )
        if data.title is not None:
            version.title = data.title
        if data.content is not None:
            version.content = data.content.model_dump(mode="json")
        session.add(
            AuditEvent(
                event_type="care_plan.draft_updated",
                resource_type="care_plan",
                resource_id=plan.id,
                request_id=request_id,
                details={"version": version.version_number},
            )
        )
        _add_graph_event(session, plan)
        await session.flush()
        versions = list(
            await session.scalars(
                select(CarePlanVersion)
                .where(CarePlanVersion.care_plan_id == care_plan_id)
                .order_by(CarePlanVersion.version_number)
            )
        )
    return plan, versions


async def create_care_plan_version(
    session: AsyncSession,
    care_plan_id: UUID,
    data: CarePlanVersionCreate,
    request_id: str,
) -> tuple[CarePlan, list[CarePlanVersion]]:
    async with session.begin():
        plan = await _get_plan_for_update(session, care_plan_id)
        latest = await _latest_version(session, care_plan_id)
        current_number = latest.version_number if latest else 0
        if current_number != data.expected_latest_version:
            raise AppError(
                ErrorCode.RESOURCE_CONFLICT,
                "The care plan changed; reload its latest version before creating a draft.",
                409,
            )
        if latest is not None and latest.status == "draft":
            raise AppError(
                ErrorCode.RESOURCE_CONFLICT,
                "The latest version is still a draft; edit or approve it before creating another.",
                409,
            )
        version = CarePlanVersion(
            care_plan_id=plan.id,
            version_number=current_number + 1,
            title=data.title,
            content=data.content.model_dump(mode="json"),
            author_ref=data.author_ref,
            source="clinician_entry",
        )
        session.add(version)
        session.add(
            AuditEvent(
                event_type="care_plan.version_draft_created",
                resource_type="care_plan",
                resource_id=plan.id,
                request_id=request_id,
                details={"version": version.version_number},
            )
        )
        _add_graph_event(session, plan)
        await session.flush()
        versions = list(
            await session.scalars(
                select(CarePlanVersion)
                .where(CarePlanVersion.care_plan_id == care_plan_id)
                .order_by(CarePlanVersion.version_number)
            )
        )
    return plan, versions


async def approve_care_plan_version(
    session: AsyncSession,
    care_plan_id: UUID,
    data: CarePlanApproval,
    request_id: str,
) -> tuple[CarePlan, list[CarePlanVersion]]:
    now = datetime.now(UTC)
    effective_at = data.effective_at or now
    if effective_at < now:
        raise AppError(
            ErrorCode.VALIDATION_ERROR,
            "effective_at cannot be earlier than approval time.",
            422,
        )
    async with session.begin():
        plan = await _get_plan_for_update(session, care_plan_id)
        approved_versions = list(
            await session.scalars(
                select(CarePlanVersion)
                .where(
                    CarePlanVersion.care_plan_id == care_plan_id,
                    CarePlanVersion.status.in_(("approved", "superseded")),
                )
                .order_by(CarePlanVersion.version_number)
            )
        )
        active_version_number = approved_versions[-1].version_number if approved_versions else 0
        if active_version_number != data.expected_active_version:
            raise AppError(
                ErrorCode.RESOURCE_CONFLICT,
                "The active plan version changed; reload before approving.",
                409,
            )
        version = await session.scalar(
            select(CarePlanVersion).where(
                CarePlanVersion.care_plan_id == care_plan_id,
                CarePlanVersion.version_number == data.version_number,
            )
        )
        if version is None:
            raise AppError(ErrorCode.NOT_FOUND, "Care plan version not found.", 404)
        if version.status != "draft":
            raise AppError(
                ErrorCode.RESOURCE_CONFLICT, "Only a draft version can be approved.", 409
            )
        if approved_versions:
            previous = approved_versions[-1]
            if previous.effective_at and effective_at <= previous.effective_at:
                raise AppError(
                    ErrorCode.RESOURCE_CONFLICT,
                    "A replacement version must take effect after the prior version.",
                    409,
                )
            previous.status = "superseded"
            previous.effective_until = effective_at
            prior_versions_to_supersede = [previous]
        else:
            prior_versions_to_supersede = []
        version.status = "approved"
        version.approved_by = data.approved_by
        version.approved_at = now
        version.effective_at = effective_at
        await activate_version_schedules(
            session,
            plan.episode_id,
            version,
            effective_at,
            prior_versions_to_supersede,
        )
        session.add(
            AuditEvent(
                event_type="care_plan.version_approved",
                resource_type="care_plan",
                resource_id=plan.id,
                request_id=request_id,
                details={
                    "version": version.version_number,
                    "superseded_version": active_version_number or None,
                },
            )
        )
        _add_graph_event(session, plan)
        await session.flush()
        versions = list(
            await session.scalars(
                select(CarePlanVersion)
                .where(CarePlanVersion.care_plan_id == care_plan_id)
                .order_by(CarePlanVersion.version_number)
            )
        )
    return plan, versions


async def get_care_plan(
    session: AsyncSession, care_plan_id: UUID
) -> tuple[CarePlan, list[CarePlanVersion]]:
    plan = await session.scalar(select(CarePlan).where(CarePlan.id == care_plan_id))
    if plan is None:
        raise AppError(ErrorCode.NOT_FOUND, "Care plan not found.", 404)
    versions = list(
        await session.scalars(
            select(CarePlanVersion)
            .where(CarePlanVersion.care_plan_id == care_plan_id)
            .order_by(CarePlanVersion.version_number)
        )
    )
    return plan, versions


async def list_episode_care_plans(
    session: AsyncSession, episode_id: UUID, limit: int = 100, offset: int = 0
) -> list[tuple[CarePlan, CarePlanVersion | None]]:
    exists = await session.scalar(select(Episode.id).where(Episode.id == episode_id))
    if exists is None:
        raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
    plans = list(
        await session.scalars(
            select(CarePlan)
            .where(CarePlan.episode_id == episode_id)
            .order_by(CarePlan.created_at, CarePlan.id)
            .limit(limit)
            .offset(offset)
        )
    )
    latest = CarePlanVersion.__table__.alias("latest_version")
    rows = await session.execute(
        select(CarePlan, CarePlanVersion)
        .outerjoin(CarePlanVersion, CarePlanVersion.care_plan_id == CarePlan.id)
        .where(
            CarePlan.id.in_([plan.id for plan in plans]),
            ~select(latest.c.id)
            .where(
                latest.c.care_plan_id == CarePlan.id,
                latest.c.version_number > CarePlanVersion.version_number,
            )
            .exists(),
        )
        .order_by(CarePlan.created_at, CarePlan.id)
    )
    return list(rows)


async def get_active_episode_care_plan(
    session: AsyncSession, episode_id: UUID, as_of: datetime | None = None
) -> tuple[CarePlan, CarePlanVersion] | None:
    exists = await session.scalar(select(Episode.id).where(Episode.id == episode_id))
    if exists is None:
        raise AppError(ErrorCode.NOT_FOUND, "Episode not found.", 404)
    instant = as_of or datetime.now(UTC)
    result = await session.execute(
        select(CarePlan, CarePlanVersion)
        .join(CarePlanVersion, CarePlanVersion.care_plan_id == CarePlan.id)
        .where(
            CarePlan.episode_id == episode_id,
            CarePlanVersion.status.in_(("approved", "superseded")),
            CarePlanVersion.effective_at <= instant,
            (CarePlanVersion.effective_until.is_(None))
            | (CarePlanVersion.effective_until > instant),
        )
        .order_by(CarePlanVersion.effective_at.desc())
        .limit(1)
    )
    return result.one_or_none()
