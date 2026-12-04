from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_postgres_session
from app.core.errors import AppError, ErrorCode
from app.models.entities import Episode, ForecastJob, Observation
from app.models.twin import EpisodeTwinResponse, ForecastAssessment, TwinSignalHistory
from app.services.forecast import SIGNALS
from app.services.graph_projection import get_twin

router = APIRouter(prefix="/episodes", tags=["Digital twin"])


@router.get("/{episode_id}/twin", response_model=EpisodeTwinResponse)
async def read_episode_twin(
    episode_id: UUID,
    request: Request,
    session: AsyncSession = Depends(get_postgres_session),
) -> EpisodeTwinResponse:
    clients = request.app.state.clients
    twin = await get_twin(
        session,
        clients.neo4j,
        request.app.state.settings.neo4j_database,
        episode_id,
    )
    rows = await session.scalars(
        select(ForecastJob)
        .where(ForecastJob.episode_id == episode_id, ForecastJob.result.is_not(None))
        .distinct(ForecastJob.signal)
        .order_by(ForecastJob.signal, ForecastJob.created_at.desc(), ForecastJob.id.desc())
    )
    twin["forecast_assessments"] = [assessment(row) for row in rows]
    twin["forecast_pending"] = list(
        await session.scalars(
            select(ForecastJob.signal)
            .where(ForecastJob.episode_id == episode_id, ForecastJob.result.is_(None))
            .distinct()
            .order_by(ForecastJob.signal)
        )
    )
    return EpisodeTwinResponse.model_validate(twin)


def assessment(row):
    return ForecastAssessment(id=row.id, signal=row.signal, **row.result)


@router.get("/{episode_id}/twin/assessments/{assessment_id}", response_model=ForecastAssessment)
async def read_forecast_assessment(
    episode_id: UUID,
    assessment_id: UUID,
    session: AsyncSession = Depends(get_postgres_session),
) -> ForecastAssessment:
    row = await session.scalar(
        select(ForecastJob).where(
            ForecastJob.id == assessment_id,
            ForecastJob.episode_id == episode_id,
            ForecastJob.result.is_not(None),
        )
    )
    if row is None:
        raise AppError(ErrorCode.NOT_FOUND, "Forecast assessment not found.", 404)
    return assessment(row)


@router.get("/{episode_id}/twin/signals/{signal}", response_model=TwinSignalHistory)
async def read_twin_signal(
    episode_id: UUID,
    signal: str,
    start: datetime | None = Query(None, alias="from"),
    end: datetime | None = Query(None, alias="to"),
    limit: int = Query(200, ge=1, le=1000),
    session: AsyncSession = Depends(get_postgres_session),
) -> TwinSignalHistory:
    if signal not in SIGNALS or await session.get(Episode, episode_id) is None:
        raise AppError(ErrorCode.NOT_FOUND, "Episode or signal not found.", 404)
    if any(t is not None and t.utcoffset() is None for t in (start, end)) or (
        start is not None and end is not None and start >= end
    ):
        raise AppError(
            ErrorCode.VALIDATION_ERROR, "Use an ordered range with timezone offsets.", 422
        )
    observations = select(Observation).where(
        Observation.episode_id == episode_id,
        Observation.observation_type.in_(
            ["glucose", "glucose_hourly"] if signal == "glucose_hourly" else [signal]
        ),
    )
    jobs = select(ForecastJob).where(
        ForecastJob.episode_id == episode_id, ForecastJob.signal == signal
    )
    completed = jobs.where(ForecastJob.result.is_not(None))
    if start is not None:
        observations = observations.where(Observation.observed_at >= start)
        completed = completed.where(ForecastJob.created_at >= start)
    if end is not None:
        observations = observations.where(Observation.observed_at < end)
        completed = completed.where(ForecastJob.created_at < end)
    observed = list(
        await session.scalars(
            observations.order_by(Observation.observed_at.desc(), Observation.id.desc()).limit(
                limit
            )
        )
    )
    results = await session.scalars(
        completed.order_by(ForecastJob.created_at.desc(), ForecastJob.id.desc()).limit(limit)
    )
    pending = await session.scalar(
        jobs.with_only_columns(ForecastJob.id).where(ForecastJob.result.is_(None)).limit(1)
    )
    return TwinSignalHistory(
        pending=pending is not None,
        observations=[
            dict(
                kind="observation",
                id=row.id,
                observed_at=row.observed_at,
                received_at=row.received_at,
                source=row.source,
                source_device=row.source_device,
                value=row.value,
                unit=row.unit,
                observation_type=row.observation_type,
                quality_flags=row.quality_flags,
            )
            for row in reversed(observed)
        ],
        assessments=[assessment(row) for row in results],
    )
