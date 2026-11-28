from datetime import datetime

import pytest
from pydantic import ValidationError

from app.models.observations import ObservationBatch, ObservationInput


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
