from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ClinicianSearchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    query: str = Field(min_length=2, max_length=500)
    limit: int = Field(default=10, ge=1, le=25)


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


class ClinicianSearchResponse(BaseModel):
    query: str
    candidates: list[SearchCandidate]
    semantic_index_status: Literal["ready", "empty"]
    identity_candidates_truncated: bool = False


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
