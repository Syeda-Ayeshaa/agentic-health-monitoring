from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.care_plans import CarePlanResponse


class FieldEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quote: str | None = Field(default=None, max_length=500)
    page: int | None = Field(default=None, ge=1)


class ExtractedMedication(BaseModel):
    model_config = ConfigDict(extra="forbid")

    medication_name: str | None = Field(default=None, max_length=160)
    strength: str | None = Field(default=None, max_length=100)
    dose: str | None = Field(default=None, max_length=100)
    route: str | None = Field(default=None, max_length=100)
    schedule: str | None = Field(default=None, max_length=240)
    duration: str | None = Field(default=None, max_length=160)
    evidence: dict[str, FieldEvidence] = Field(default_factory=dict)
    unresolved_fields: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="before")
    @classmethod
    def unpack_grounded_values(cls, value):
        if not isinstance(value, dict):
            return value
        value = dict(value)
        evidence = dict(value.get("evidence") or {})
        for name in ("medication_name", "strength", "dose", "route", "schedule", "duration"):
            field_value = value.get(
                name, value.get("medication") if name == "medication_name" else None
            )
            if isinstance(field_value, dict):
                value[name] = field_value.get("value")
                if field_value.get("quote") or field_value.get("page"):
                    evidence[name] = {
                        "quote": field_value.get("quote"),
                        "page": field_value.get("page"),
                    }
            elif field_value is not None:
                value[name] = field_value
            quote = value.pop(f"{name}_quote", None)
            page = value.pop(f"{name}_page", None)
            if (quote or page) and name not in evidence:
                evidence[name] = {"quote": quote, "page": page}
        for key in ("medication", "medication_quote", "medication_page"):
            value.pop(key, None)
        for key in (
            "monitoring_instructions",
            "follow_up_instructions",
            "monitoring_instructions_quote",
            "monitoring_instructions_page",
            "follow_up_instructions_quote",
            "follow_up_instructions_page",
        ):
            value.pop(key, None)
        value["evidence"] = evidence
        return value


class ExtractedInstruction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instruction: str | None = Field(default=None, max_length=500)
    schedule: str | None = Field(default=None, max_length=240)
    evidence: FieldEvidence = Field(default_factory=FieldEvidence)
    unresolved: bool = False

    @model_validator(mode="before")
    @classmethod
    def unpack_grounded_values(cls, value):
        if not isinstance(value, dict):
            return value
        value = dict(value)
        for name in ("instruction", "schedule"):
            field_value = value.get(name)
            if isinstance(field_value, dict):
                value[name] = field_value.get("value")
                if name == "instruction" and (field_value.get("quote") or field_value.get("page")):
                    value["evidence"] = {
                        "quote": field_value.get("quote"),
                        "page": field_value.get("page"),
                    }
            elif isinstance(field_value, dict):
                value[name] = field_value.get("value")
        for name in ("instruction", "schedule"):
            quote = value.pop(f"{name}_quote", None)
            page = value.pop(f"{name}_page", None)
            if name == "instruction" and (quote or page) and not value.get("evidence"):
                value["evidence"] = {"quote": quote, "page": page}
        return value


class PrescriptionExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=160)
    medications: list[ExtractedMedication] = Field(default_factory=list, max_length=30)
    monitoring_instructions: list[ExtractedInstruction] = Field(default_factory=list, max_length=30)
    follow_up_instructions: list[ExtractedInstruction] = Field(default_factory=list, max_length=30)
    unresolved_fields: list[str] = Field(default_factory=list, max_length=50)

    @model_validator(mode="before")
    @classmethod
    def normalize_empty_lists(cls, value):
        if isinstance(value, dict):
            value = dict(value)
            for key in ("medications", "monitoring_instructions", "follow_up_instructions"):
                if value.get(key) is None:
                    value[key] = []
        return value


class PrescriptionExtractionResponse(BaseModel):
    document_id: UUID
    care_plan: CarePlanResponse
    extraction: PrescriptionExtraction
    approval_required: bool = True
