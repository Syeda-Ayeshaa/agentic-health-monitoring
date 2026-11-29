from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.models.twin import EpisodeTwinResponse


def test_twin_keeps_date_only_report_without_inventing_instant():
    episode_id = uuid4()
    patient_id = uuid4()
    result = EpisodeTwinResponse.model_validate(
        {
            "episode_id": episode_id,
            "patient_id": patient_id,
            "as_of": datetime.now(UTC),
            "graph": {"status": "current", "pending_events": 0, "relationship_count": 2},
            "current_plan_version_ids": [],
            "plan_versions": [],
            "observation_counts": {"glucose": 0, "insulin_delivery": 0, "meal": 0},
            "observed_summaries": [],
            "evidence_sample_limit": 100,
            "patient_report_count": 1,
            "correction_count": 0,
            "evidence": [
                {
                    "kind": "patient_report",
                    "id": uuid4(),
                    "reported_at": datetime.now(UTC),
                    "happened_on": date(2026, 11, 29),
                    "report_type": "treatment_start",
                    "original_text": "Synthetic date-only report",
                    "time_precision": "date",
                }
            ],
            "warnings": [],
        }
    )
    report = result.evidence[0]
    assert report.happened_on == date(2026, 11, 29)
    assert report.happened_at is None


def test_twin_projection_status_is_explicit():
    with pytest.raises(ValidationError):
        EpisodeTwinResponse.model_validate(
            {
                "episode_id": uuid4(),
                "patient_id": uuid4(),
                "as_of": datetime.now(UTC),
                "graph": {"status": "maybe", "pending_events": 0},
                "current_plan_version_ids": [],
                "plan_versions": [],
                "observation_counts": {},
                "observed_summaries": [],
                "evidence_sample_limit": 100,
                "patient_report_count": 0,
                "correction_count": 0,
                "evidence": [],
                "warnings": [],
            }
        )
