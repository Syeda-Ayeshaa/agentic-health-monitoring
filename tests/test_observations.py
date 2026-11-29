from datetime import datetime

import pytest
from pydantic import ValidationError

from app.models.observations import (
    ObservationBatch,
    ObservationCorrection,
    ObservationInput,
    PatientReportCreate,
)


def test_observation_requires_timezone_aware_time_and_positive_value():
    valid = {
        "source_event_id": "event-1",
        "observation_type": "glucose",
        "observed_at": "2026-11-28T15:00:00Z",
        "value": 112.5,
        "unit": "mg/dL",
    }
    assert ObservationInput.model_validate(valid).observed_at.utcoffset().total_seconds() == 0

    for invalid in (
        {**valid, "observed_at": datetime(2026, 11, 28, 15)},
        {**valid, "value": 0},
        {**valid, "value": float("inf")},
    ):
        with pytest.raises(ValidationError):
            ObservationInput.model_validate(invalid)


def test_observation_batch_is_bounded_and_nonempty():
    with pytest.raises(ValidationError):
        ObservationBatch.model_validate({"source": "device", "observations": []})


def test_observation_preserves_source_metadata_and_does_not_infer_normalized_units():
    observation = ObservationInput.model_validate(
        {
            "source_event_id": "device-evt-1",
            "observation_type": "insulin_delivery",
            "observed_at": "2026-11-29T10:00:00+05:30",
            "value": 0.75,
            "unit": "U",
            "source_device": "fictional-pump",
            "quality_flags": ["late_sync", "late_sync"],
            "metadata": {"event_kind": "bolus", "original_timezone": "+05:30"},
        }
    )
    assert observation.value == 0.75 and observation.unit == "U"
    assert observation.quality_flags == ["late_sync"]
    assert observation.metadata["event_kind"] == "bolus"


def test_patient_report_preserves_date_precision_without_inventing_timestamp():
    report = PatientReportCreate.model_validate(
        {
            "report_type": "treatment_start",
            "original_text": "I started sometime on Thursday.",
            "happened_on": "2026-11-26",
            "time_precision": "date",
        }
    )
    assert report.happened_at is None
    assert report.happened_on.isoformat() == "2026-11-26"

    with pytest.raises(ValidationError):
        PatientReportCreate.model_validate(
            {
                "report_type": "symptom",
                "original_text": "I felt dizzy.",
                "time_precision": "exact",
            }
        )


def test_observation_correction_requires_a_reason_and_valid_raw_value():
    with pytest.raises(ValidationError):
        ObservationCorrection.model_validate({"reason": "", "value": 10, "unit": "mg/dL"})
    with pytest.raises(ValidationError):
        ObservationCorrection.model_validate(
            {"reason": "Corrected transcription", "value": 0, "unit": "mg/dL"}
        )
