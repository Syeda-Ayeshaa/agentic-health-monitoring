from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class TwinEvidence(BaseModel):
    kind: Literal["observation", "patient_report"]
    id: UUID
    observed_at: datetime | None = None
    received_at: datetime | None = None
    reported_at: datetime | None = None
    happened_at: datetime | None = None
    happened_on: date | None = None
    source: str | None = None
    source_event_id: str | None = None
    source_device: str | None = None
    observation_type: str | None = None
    value: float | None = None
    unit: str | None = None
    time_offset_minutes: int | None = None
    quality_flags: list[str] | None = None
    report_type: str | None = None
    original_text: str | None = None
    time_precision: str | None = None


class GraphProjectionStatus(BaseModel):
    status: Literal["disabled", "stale", "current", "unavailable"]
    pending_events: int
    relationship_count: int | None


class EpisodeTwinResponse(BaseModel):
    episode_id: UUID
    patient_id: UUID
    as_of: datetime
    graph: GraphProjectionStatus
    current_plan_version_ids: list[UUID]
    plan_versions: list[dict]
    observation_counts: dict[str, int]
    observed_summaries: list[dict]
    evidence_sample_limit: int
    patient_report_count: int
    correction_count: int
    evidence: list[TwinEvidence]
    warnings: list[str]
    forecast_assessments: list["ForecastAssessment"] = []
    forecast_pending: list[str] = []


class ForecastOutput(BaseModel):
    status: Literal["ready", "unavailable"]
    model: str | None = None
    version: str | None = None
    values: list[float] | None = None
    reason: str | None = None


class PersonalMonitoring(BaseModel):
    center: list[float]
    lower: list[float]
    upper: list[float]
    trend: list[float]
    observed_departure: list[Literal[-1, 0, 1]]
    prior_pair: list[Literal[-1, 0, 1]]
    predicted_continuation: list[bool] | None = None
    baseline_observation_ids: list[UUID]


class ForecastAssessment(BaseModel):
    id: UUID
    signal: str
    status: Literal["ready", "partial", "insufficient_history", "unavailable"]
    computed_at: datetime
    evidence_cutoff: datetime | None = None
    known_by: datetime | None = None
    request_id: str | None = None
    source: str | None = None
    source_device: str | None = None
    horizon: str
    unit: str
    eligible_observations: int
    observation_ids: list[UUID] = []
    input_values: list[list[float]] = []
    forecasts: dict[str, ForecastOutput]
    monitoring: PersonalMonitoring | None = None
    target_times: list[datetime | None] | None = None
    target_dates: list[date] | None = None
    review_case_id: UUID | None = None
    reason: str | None = None


class TwinSignalHistory(BaseModel):
    observations: list[TwinEvidence]
    assessments: list[ForecastAssessment]
    coverage: dict[str, int] = {}
    pending: bool
