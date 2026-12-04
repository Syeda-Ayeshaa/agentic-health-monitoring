from datetime import datetime, time
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.care_plans import RecurringReminderSchedule


class WorkflowCaseCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    case_type: Literal["evidence_review", "scheduled_checkin", "manual_follow_up"]
    reason: str = Field(min_length=1, max_length=1000)
    question: str = Field(min_length=1, max_length=1000)


class WorkflowCaseReplyCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    client_message_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=4000)


class CaseReviewCompletion(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    recorded_by: str = Field(min_length=1, max_length=128)
    notes: str | None = Field(default=None, max_length=2000)


class WorkflowCaseDecisionCreate(CaseReviewCompletion):
    decision: Literal["review_complete", "continue_monitoring", "request_follow_up"]


class ReminderSubscription(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class WorkflowCaseReplyResponse(BaseModel):
    id: UUID
    case_id: UUID
    client_message_id: str
    message: str
    status: Literal["received"]
    created_at: datetime


class WorkflowCaseDecisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_id: UUID
    decision: Literal["review_complete", "continue_monitoring", "request_follow_up"]
    notes: str | None
    recorded_by: str
    created_at: datetime


class WorkflowCaseResponse(BaseModel):
    id: UUID
    episode_id: UUID
    case_type: str
    reason: str
    question: str
    status: str
    thread_id: str
    version: int
    created_at: datetime
    updated_at: datetime
    replies: list[WorkflowCaseReplyResponse] = Field(default_factory=list)
    decisions: list[WorkflowCaseDecisionResponse] = Field(default_factory=list)


class ReminderScheduleCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    plan_version_id: UUID
    instruction_index: int = Field(ge=0, le=49)
    due_at: datetime
    timezone: str = Field(min_length=1, max_length=80)
    idempotency_key: str = Field(min_length=1, max_length=200)
    quiet_hours_start: str | None = None
    quiet_hours_end: str | None = None

    @field_validator("due_at")
    @classmethod
    def due_at_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("due_at must include a timezone offset")
        return value

    @field_validator("timezone")
    @classmethod
    def timezone_must_exist(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("timezone must be a valid IANA timezone") from exc
        return value

    @field_validator("quiet_hours_start", "quiet_hours_end")
    @classmethod
    def quiet_time_must_be_hhmm(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                time.fromisoformat(value)
            except ValueError as exc:
                raise ValueError("quiet-hour values must use HH:MM") from exc
            if len(value) != 5:
                raise ValueError("quiet-hour values must use HH:MM")
        return value

    @model_validator(mode="after")
    def quiet_hours_must_be_paired(self):
        if (self.quiet_hours_start is None) != (self.quiet_hours_end is None):
            raise ValueError("provide both quiet_hours_start and quiet_hours_end")
        if self.quiet_hours_start == self.quiet_hours_end and self.quiet_hours_start is not None:
            raise ValueError("quiet hours cannot have identical start and end times")
        return self


class ReminderAcknowledgeCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    acknowledgment: Literal["reported_taken", "reported_missed", "unsure"]
    original_text: str | None = Field(default=None, max_length=1000)


class ReminderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    episode_id: UUID
    plan_version_id: UUID
    schedule_id: UUID | None
    occurrence_key: str | None
    instruction_index: int
    instruction: str
    source_schedule: str
    requested_due_at: datetime
    scheduled_at: datetime
    timezone: str
    quiet_hours_start: str | None
    quiet_hours_end: str | None
    status: str
    idempotency_key: str
    created_at: datetime
    sent_at: datetime | None


class ReminderScheduleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    episode_id: UUID
    plan_version_id: UUID
    source_type: Literal["medication", "plan_reminder"]
    source_index: int
    instruction: str
    source_schedule: str | None
    schedule_spec: RecurringReminderSchedule | None
    status: Literal["active", "needs_clarification", "ended", "cancelled"]
    active_until: datetime | None
    created_at: datetime


class ReminderAcknowledgmentResponse(BaseModel):
    reminder_id: UUID
    acknowledgment: Literal["reported_taken", "reported_missed", "unsure"]
    patient_report_id: UUID
    acknowledged_at: datetime


class CaseInvestigationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_id: UUID
    episode_id: UUID
    role: Literal["investigator", "reply_interpreter"]
    prompt_version: str
    model_name: str
    evidence_ids: list[str]
    output: dict
    guard_status: Literal["accepted", "abstained", "rejected"]
    created_at: datetime


class CaseEvidenceResponse(BaseModel):
    case_id: UUID
    episode_id: UUID
    evidence_ids: list[str]
    as_of: str
    known_by: str
    truncated: bool
    source_count: int
    forecast_count: int


class CaseQuestionsResponse(BaseModel):
    case_id: UUID
    case_question: str
    proposed_questions: list[str]


class CaseReviewSummaryResponse(BaseModel):
    case_id: UUID
    episode_id: UUID
    status: str
    observations: list[dict]
    forecasts: list[dict]
    patient_words: list[dict]
    investigations: list[dict]
    decisions: list[dict]
