"""Clinician query contract for one episode and one conversation."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AssistantQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    episode_id: UUID
    session_id: UUID | None = None
    clinician_ref: str = Field(min_length=1, max_length=128)
    question: str = Field(min_length=1, max_length=4000)


class AssistantAnswer(BaseModel):
    episode_id: UUID
    session_id: UUID
    status: Literal["accepted", "abstained"]
    answer: str
    citations: list[UUID] = Field(default_factory=list)
    prompt_version: str


class ClinicianQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=4000)
    session_id: UUID | None = None
    episode_id: UUID | None = None
    clinician_ref: str | None = Field(default=None, max_length=128, exclude=True)


class ChatBlock(BaseModel):
    id: UUID
    kind: Literal["records", "twin", "forecast_history", "graph"]
    episode_id: UUID | None = None
    data: dict


class ClinicianReply(BaseModel):
    session_id: UUID
    status: Literal["answered", "needs_clarification", "partial", "unavailable"]
    answer: str
    citations: list[UUID] = Field(default_factory=list)
    blocks: list[ChatBlock] = Field(default_factory=list)
    prompt_version: str
