from datetime import datetime

import pytest
from pydantic import ValidationError

from app.models.care_plans import CarePlanApproval, CarePlanCreate, CarePlanDraftUpdate


def test_care_plan_accepts_incomplete_draft_without_inventing_instructions():
    payload = CarePlanCreate.model_validate(
        {
            "title": "Fictional plan",
            "author_ref": "demo-clinician",
            "content": {
                "medications": [
                    {
                        "medication_name": "Example medicine",
                        "strength": None,
                        "schedule": None,
                        "unresolved_fields": ["strength", "schedule"],
                    }
                ]
            },
        }
    )
    assert payload.content.medications[0].strength is None
    assert payload.content.medications[0].unresolved_fields == ["strength", "schedule"]


def test_care_plan_rejects_unknown_fields_and_empty_patch():
    with pytest.raises(ValidationError):
        CarePlanCreate.model_validate({"title": "Plan", "unexpected": "value"})
    with pytest.raises(ValidationError):
        CarePlanDraftUpdate.model_validate({})


def test_approval_requires_timezone_aware_effective_time():
    with pytest.raises(ValidationError):
        CarePlanApproval.model_validate(
            {
                "version_number": 1,
                "expected_active_version": 0,
                "approved_by": "demo-clinician",
                "effective_at": datetime(2026, 11, 28, 12),
            }
        )
