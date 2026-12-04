import json
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ObservationType = Literal[
    "glucose",
    "insulin_delivery",
    "meal",
    "heart_rate_summary",
    "sleep_summary",
    "steps",
    "glucose_hourly",
    "breathing_rate",
    "spo2",
]
PatientReportType = Literal["treatment_start", "dose_acknowledgement", "symptom", "barrier", "note"]
TimePrecision = Literal["exact", "date", "approximate", "unknown"]
ObservationTimePrecision = Literal["exact", "minute", "approximate", "unknown"]


class ObservationInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    source_event_id: str = Field(min_length=1, max_length=200)
    observation_type: ObservationType
    observed_at: datetime
    time_precision: ObservationTimePrecision = "unknown"
    value: float = Field(gt=0, allow_inf_nan=False)
    unit: str = Field(min_length=1, max_length=32)
    source_device: str | None = Field(default=None, max_length=160)
    quality_flags: list[str] = Field(default_factory=list, max_length=30)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("observed_at")
    @classmethod
    def observed_at_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("observed_at must include a timezone offset")
        return value

    @field_validator("quality_flags")
    @classmethod
    def quality_flags_are_bounded(cls, value: list[str]) -> list[str]:
        if any(not flag.strip() or len(flag) > 80 for flag in value):
            raise ValueError("quality flags must contain 1 to 80 characters")
        return sorted(set(flag.strip() for flag in value))

    @field_validator("metadata")
    @classmethod
    def metadata_is_bounded(cls, value: dict[str, Any]) -> dict[str, Any]:
        _validate_json_object(value, "metadata")
        return value


class ObservationBatch(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    source: str = Field(min_length=1, max_length=100)
    observations: list[ObservationInput] = Field(min_length=1, max_length=1000)


class ObservationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    episode_id: UUID
    source: str
    source_event_id: str
    observation_type: ObservationType
    observed_at: datetime
    observed_offset_minutes: int | None
    time_precision: ObservationTimePrecision
    received_at: datetime
    value: float
    unit: str
    source_device: str | None
    quality_flags: list[str]
    metadata: dict[str, Any] = Field(validation_alias="metadata_json")
    normalized_value: float | None
    normalized_unit: str | None


class ObservationBatchResponse(BaseModel):
    ingestion_job_id: UUID
    received_count: int
    created_count: int
    duplicate_count: int
    observations: list[ObservationResponse]


class PatientReportCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    report_type: PatientReportType
    original_text: str = Field(min_length=1, max_length=4000)
    details: dict[str, Any] = Field(default_factory=dict)
    supersedes_report_id: UUID | None = None
    happened_at: datetime | None = None
    happened_on: date | None = None
    time_precision: TimePrecision = "unknown"

    @field_validator("happened_at")
    @classmethod
    def happened_at_must_be_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("happened_at must include a timezone offset")
        return value

    @model_validator(mode="after")
    def precision_matches_time(self):
        if self.supersedes_report_id and self.report_type != "treatment_start":
            raise ValueError("Only treatment start reports can supersede earlier reports")
        if "supersedes_report_id" in self.details:
            raise ValueError("Pass supersedes_report_id as a report field")
        if self.time_precision == "exact" and self.happened_at is None:
            raise ValueError("exact time precision requires happened_at")
        if self.time_precision == "date" and (self.happened_on is None or self.happened_at):
            raise ValueError("date precision requires happened_on and no happened_at")
        if self.time_precision == "unknown" and (self.happened_on or self.happened_at):
            raise ValueError("unknown time precision cannot include a reported event time")
        if len(self.details) > 40:
            raise ValueError("details may contain at most 40 keys")
        _validate_json_object(self.details, "details")
        return self


class PatientReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    episode_id: UUID
    report_type: PatientReportType
    original_text: str
    details: dict[str, Any]
    happened_at: datetime | None
    happened_offset_minutes: int | None
    happened_on: date | None
    time_precision: TimePrecision
    reported_at: datetime


class TimelineEvent(BaseModel):
    id: UUID
    kind: Literal["observation", "patient_report"]
    timeline_at: datetime | None
    timeline_basis: Literal["observed_at", "reported_happened_at", "reported_on", "reported_at"]
    observed_offset_minutes: int | None = None
    time_precision: ObservationTimePrecision | TimePrecision | None = None
    observation_type: ObservationType | None = None
    source: str | None = None
    source_event_id: str | None = None
    source_device: str | None = None
    value: float | None = None
    unit: str | None = None
    normalized_value: float | None = None
    normalized_unit: str | None = None
    quality_flags: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    report_type: PatientReportType | None = None
    original_text: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    happened_on: date | None = None
    report_offset_minutes: int | None = None
    report_time_precision: TimePrecision | None = None


class DataCoverageItem(BaseModel):
    observation_type: ObservationType
    count: int
    first_observed_at: datetime | None
    last_observed_at: datetime | None


class DataCoverageResponse(BaseModel):
    episode_id: UUID
    window_start: datetime
    window_end: datetime
    observations: list[DataCoverageItem]
    patient_report_count: int


class IngestionJobResponse(BaseModel):
    id: UUID
    episode_id: UUID
    source: str
    status: Literal["succeeded"]
    received_count: int
    created_count: int
    duplicate_count: int
    request_id: str
    created_at: datetime


class ObservationCorrection(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    reason: str = Field(min_length=1, max_length=1000)
    value: float = Field(gt=0, allow_inf_nan=False)
    unit: str = Field(min_length=1, max_length=32)
    observed_at: datetime | None = None
    time_precision: ObservationTimePrecision | None = None
    source_device: str | None = Field(default=None, max_length=160)
    quality_flags: list[str] | None = Field(default=None, max_length=30)
    metadata: dict[str, Any] | None = None

    @field_validator("observed_at")
    @classmethod
    def corrected_time_must_be_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("observed_at must include a timezone offset")
        return value

    @field_validator("quality_flags")
    @classmethod
    def corrected_flags_are_bounded(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and (
            len(value) > 30 or any(not flag.strip() or len(flag) > 80 for flag in value)
        ):
            raise ValueError("quality flags must contain at most 30 values of 1 to 80 characters")
        return sorted(set(flag.strip() for flag in value)) if value is not None else None

    @field_validator("metadata")
    @classmethod
    def corrected_metadata_is_bounded(cls, value: dict[str, Any] | None):
        if value is not None:
            _validate_json_object(value, "metadata")
        return value


class ObservationCorrectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    observation_id: UUID
    previous: dict[str, Any]
    corrected: dict[str, Any]
    reason: str
    request_id: str
    corrected_at: datetime


def _validate_json_object(value: dict[str, Any], name: str) -> dict[str, Any]:
    if len(value) > 40:
        raise ValueError(f"{name} may contain at most 40 keys")
    try:
        encoded = json.dumps(value, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must contain JSON-compatible values") from exc
    if len(encoded) > 16_000:
        raise ValueError(f"{name} cannot exceed 16000 encoded characters")
    return value
