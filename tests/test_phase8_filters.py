import pytest
from pydantic import ValidationError

from app.models.rag import ClinicianSearchRequest


def test_search_measurement_bounds():
    payload = ClinicianSearchRequest(
        query="glucose",
        observation_filter=dict(observation_type="glucose", unit="mg/dL", minimum=100, maximum=150),
    )
    assert payload.observation_filter.minimum == 100
    with pytest.raises(ValidationError):
        ClinicianSearchRequest(
            query="glucose",
            observation_filter=dict(
                observation_type="glucose", unit="mg/dL", minimum=150, maximum=100
            ),
        )


def test_search_time_window_requires_offsets_and_order():
    for values in (
        {"as_of": "2025-01-01T00:00:00"},
        {"occurred_from": "2026-01-01T00:00:00Z", "as_of": "2025-01-01T00:00:00Z"},
        {"query": "  "},
    ):
        with pytest.raises(ValidationError):
            ClinicianSearchRequest.model_validate({"query": "glucose", **values})
