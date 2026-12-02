from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ObservationSearchFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observation_type: Literal["glucose", "insulin_delivery", "meal"]
    unit: str = Field(min_length=1, max_length=32)
    minimum: float | None = Field(default=None, allow_inf_nan=False)
    maximum: float | None = Field(default=None, allow_inf_nan=False)

    @model_validator(mode="after")
    def ordered_bounds(self):
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError("minimum must not exceed maximum")
        return self


class ClinicianSearchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    query: str = Field(min_length=2, max_length=500)
    limit: int = Field(default=10, ge=1, le=25)
    observation_filter: ObservationSearchFilter | None = None
    occurred_from: datetime | None = None
    as_of: datetime | None = None
    known_by: datetime | None = None

    @field_validator("occurred_from", "as_of", "known_by")
    @classmethod
    def aware(cls, value):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("timestamps must include a timezone offset")
        return value

    @model_validator(mode="after")
    def ordered_window(self):
        if self.occurred_from and self.as_of and self.occurred_from > self.as_of:
            raise ValueError("occurred_from must not exceed as_of")
        return self


class SearchCandidate(BaseModel):
    patient_id: UUID
    display_name: str
    episode_id: UUID
    episode_status: Literal["open", "closed"]
    summary: str
    score: float
    match_reasons: list[str]
    source_ids: list[UUID]
    summary_generated_at: datetime
    evidence_truncated: bool = False
    index_generated_at: datetime | None = None
    index_status: Literal["current", "stale", "missing"] = "missing"
    evidence_count: int = 0
    unknown_time_source_count: int = 0
    conflicting_observation_groups: int = 0
    window_start: datetime | None = None
    window_end: datetime | None = None
    warnings: list[str] = Field(default_factory=list)


class ClinicianSearchResponse(BaseModel):
    query: str
    candidates: list[SearchCandidate]
    semantic_index_status: Literal["ready", "empty"]
    identity_candidates_truncated: bool = False
    decision: Literal["matches", "ambiguous", "no_match"] = "no_match"
    decision_reason: str = "No eligible evidence matched."
    retrieval_truncated: bool = False


class EvidenceSource(BaseModel):
    source_type: Literal["patient_report", "observation", "plan_version"]
    source_id: UUID
    occurred_at: datetime | None
    available_at: datetime
    content: dict


class EpisodeEvidencePack(BaseModel):
    episode_id: UUID
    patient_id: UUID
    as_of: datetime
    known_by: datetime
    summary: str | None
    sources: list[EvidenceSource]
    truncated: bool = False
    source_limit_per_type: int = 500
    warnings: list[str] = Field(default_factory=list)

    @field_validator("as_of", "known_by")
    @classmethod
    def timestamp_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must include a timezone offset")
        return value


class EpisodeQuestionRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    question: str = Field(min_length=3, max_length=500)
    as_of: datetime | None = None
    known_by: datetime | None = None


class EpisodeQuestionResponse(BaseModel):
    question: str
    answer: str
    citations: list[EvidenceSource]
    as_of: datetime
    known_by: datetime
    truncated: bool = False


class EpisodePreVisitBrief(BaseModel):
    episode_id: UUID
    patient_id: UUID
    as_of: datetime
    known_by: datetime
    summary: str | None
    active_plan_versions: list[dict]
    open_cases: list[dict]
    evidence_source_count: int
    source_ids: list[UUID]
    truncated: bool = False
    warnings: list[str] = Field(default_factory=list)
