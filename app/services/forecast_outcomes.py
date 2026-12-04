"""Match issued forecasts to later observations without rewriting assessments."""

from datetime import UTC, datetime, timedelta
from statistics import mean

from sqlalchemy import select

from app.models.entities import Observation
from app.services.forecast import measurements


async def forecast_outcome(session, job, now=None):
    now = now or datetime.now(UTC)
    result = job.result
    output = result["forecasts"].get("forecast", {})
    if output.get("status") != "ready" or "source" not in result:
        return {"status": "unavailable"}

    issued = datetime.fromisoformat(result["computed_at"])
    horizon = result["horizon"]
    targets = result.get("target_times") or []
    if horizon == "next_session":
        start, end = issued, now
    elif targets and targets[0]:
        start = datetime.fromisoformat(targets[0])
        end = start + timedelta(hours=6 if horizon == "next_overnight" else 24)
        if issued >= start:
            return {"status": "retrospective"}
        if now < end:
            return {"status": "pending"}
    else:
        return {"status": "unavailable"}
    kinds = [job.signal]
    if job.signal == "glucose_hourly":
        kinds.append("glucose")
    rows = list(
        await session.scalars(
            select(Observation)
            .where(
                Observation.episode_id == job.episode_id,
                Observation.observation_type.in_(kinds),
                Observation.source == result["source"],
                Observation.source_device == result["source_device"],
                Observation.unit == result["unit"],
                Observation.observed_at >= start,
                Observation.observed_at < end,
                Observation.received_at <= now,
                Observation.time_precision.in_(("exact", "minute")),
            )
            .order_by(Observation.observed_at)
            .limit(2001)
        )
    )
    if len(rows) > 2000:
        return {"status": "unavailable", "reason": "observation_limit"}
    eligible = [row for row in rows if not row.quality_flags]
    if not eligible:
        return {"status": "pending" if horizon == "next_session" else "missing"}
    # Raw overnight aggregation needs the final hour to be complete at the query cutoff.
    groups = measurements(eligible, job.signal, cutoff=end)
    if not groups or (horizon != "next_session" and len(groups) != 1):
        return {"status": "missing"}
    group = groups[0]
    values = [point.value for point in group]
    if len(values) != len(output["values"]):
        return {"status": "unavailable"}
    errors = [actual - prediction for actual, prediction in zip(values, output["values"])]
    return {
        "status": "observed",
        "observed_values": values,
        "observation_ids": [identifier for point in group for identifier in point.ids],
        "absolute_error": mean(map(abs, errors)),
        "signed_error": mean(errors),
    }
