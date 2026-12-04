"""Queue and process episode-scoped forecasts without importing ML in the API."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models.entities import ForecastJob, Observation

SIGNALS = {
    "heart_rate_summary": ("Heart_Rate_Summary", "bpm", "next_day"),
    "sleep_summary": ("Sleep_Summary", "minutes", "next_day"),
    "steps": ("Steps", "steps", "next_day"),
    "glucose_hourly": ("glucose", "mmol/L", "next_overnight"),
    "breathing_rate": ("rf_mean", "breaths/min", "next_day"),
    "spo2": ("SpO2", "percent", "next_session"),
}
logger = logging.getLogger(__name__)


def queue_forecasts(session, episode_id, signals):
    session.add_all(
        ForecastJob(episode_id=episode_id, signal=signal)
        for signal in sorted(signals & SIGNALS.keys())
    )


def local_time(row):
    return row.observed_at + timedelta(minutes=row.observed_offset_minutes or 0)


def measurements(rows, signal):
    """Use one unambiguous observation per day, session, or overnight hour."""
    groups = {}
    for row in rows:
        local = local_time(row)
        if signal == "glucose_hourly":
            if local.hour >= 6 or local.minute or local.second or local.microsecond:
                continue
            key = (local.date(), local.hour)
        elif signal == "spo2":
            key = row.observed_at
        else:
            key = local.date()
        groups.setdefault(key, []).append(row)
    if signal != "glucose_hourly":
        return [items for _, items in sorted(groups.items()) if len(items) == 1]
    profiles = {}
    for (night, hour), items in groups.items():
        profiles.setdefault(night, {})[hour] = items
    return [
        [hours[h][0] for h in range(6)]
        for _, hours in sorted(profiles.items())
        if len(hours) == 6 and all(len(items) == 1 for items in hours.values())
    ]


async def process_one(sessions, runtime):
    async with sessions.begin() as session:
        job = await session.scalar(
            select(ForecastJob)
            .where(
                ForecastJob.result.is_(None), ForecastJob.available_at <= datetime.now(UTC)
            )
            .order_by(ForecastJob.created_at, ForecastJob.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if job is None:
            return False
        signal, unit, horizon = SIGNALS[job.signal]
        rows = list(
            await session.scalars(
                select(Observation)
                .where(
                    Observation.episode_id == job.episode_id,
                    Observation.observation_type == job.signal,
                    Observation.unit == unit,
                    Observation.observed_at <= datetime.now(UTC),
                    Observation.time_precision.in_(["exact", "minute"]),
                )
                .order_by(Observation.observed_at)
            )
        )
        # A context must come from a single series, including when sources overlap.
        series = {}
        for row in rows:
            if not row.quality_flags:
                series.setdefault((row.source, row.source_device), []).append(row)
        histories = [measurements(items, job.signal) for items in series.values()]
        history = (
            max(
                (h for h in histories if h),
                key=lambda h: (len(h) >= 7, h[-1][-1].observed_at),
                default=[],
            )
            if any(histories)
            else []
        )
        result = {
            "status": "insufficient_history",
            "unit": unit,
            "horizon": horizon,
            "eligible_observations": len(history),
            "forecasts": {},
        }
        if len(history) >= 7:
            window = history[-7:]
            result.update(
                status="ready",
                evidence_cutoff=max(r.observed_at for group in window for r in group).isoformat(),
                observation_ids=[str(r.id) for group in window for r in group],
                input_values=[[r.value for r in group] for group in window],
            )
            try:
                result["forecasts"] = await asyncio.to_thread(
                    runtime.predict, signal, result["input_values"]
                )
                if any(
                    item.get("status") == "unavailable" for item in result["forecasts"].values()
                ):
                    result["status"] = "partial"
            except Exception:
                logger.exception("Forecast job failed")
                job.attempts += 1
                if job.attempts < 3:
                    job.available_at = datetime.now(UTC) + timedelta(
                        seconds=10 * job.attempts
                    )
                    return True
                result.update(status="unavailable", reason="inference_failed")
        else:
            result["reason"] = "seven_eligible_observations_required"
        result["computed_at"] = datetime.now(UTC).isoformat()
        job.result = result
        return True
