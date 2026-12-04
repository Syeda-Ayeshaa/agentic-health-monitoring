"""Queue and process episode-scoped forecasts without importing ML in the API."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from statistics import mean, median
from uuid import uuid4

from sqlalchemy import select

from app.models.entities import (
    AuditEvent,
    CarePlan,
    CarePlanVersion,
    Episode,
    ForecastJob,
    GraphOutboxEvent,
    Observation,
    WorkflowCase,
    WorkflowJob,
)

SIGNALS = {
    "heart_rate_summary": ("Heart_Rate_Summary", "bpm", "next_day"),
    "sleep_summary": ("Sleep_Summary", "minutes", "next_day"),
    "steps": ("Steps", "steps", "next_day"),
    "glucose_hourly": ("glucose", "mmol/L", "next_overnight"),
    "breathing_rate": ("rf_mean", "breaths/min", "next_day"),
    "spo2": ("SpO2", "percent", "next_session"),
}
logger = logging.getLogger(__name__)


def queue_forecasts(session, episode_id, signals, request_id=None):
    if "glucose" in signals:
        signals = signals | {"glucose_hourly"}
    session.add_all(
        ForecastJob(episode_id=episode_id, signal=signal, request_id=request_id)
        for signal in sorted(signals & SIGNALS.keys())
    )


def local_time(row):
    return row.observed_at + timedelta(minutes=row.observed_offset_minutes or 0)


@dataclass(frozen=True)
class Point:
    at: datetime
    value: float
    ids: tuple[str, ...]


def point(rows, at=None):
    return Point(
        at or rows[0].observed_at,
        mean(row.value for row in rows),
        tuple(sorted(str(row.id) for row in rows)),
    )


def overnight_profiles(rows, cutoff=None):
    hours = {}
    slots = {}
    prepared = {}
    watermark = max(map(local_time, rows))
    for row in rows:
        local = local_time(row)
        if local.hour >= 6:
            continue
        key = (local.date(), local.hour, row.observed_offset_minutes or 0)
        if row.observation_type == "glucose_hourly":
            if not (local.minute or local.second or local.microsecond):
                prepared.setdefault(key, []).append(row)
        else:
            slots.setdefault(key, {}).setdefault(local.minute // 5, []).append(row)
    for (night, hour, offset), groups in slots.items():
        valid = [group for group in groups.values() if len({r.value for r in group}) == 1]
        if len(valid) >= 10:
            at = datetime.combine(night, datetime.min.time(), timezone(timedelta(minutes=offset)))
            at += timedelta(hours=hour)
            if (cutoff is None and at.replace(tzinfo=UTC) + timedelta(hours=1) > watermark) or (
                cutoff is not None and at + timedelta(hours=1) > cutoff
            ):
                continue
            rows = [row for group in valid for row in group]
            hours[night, hour, offset] = Point(
                at,
                mean(group[0].value for group in valid),
                tuple(sorted(str(row.id) for row in rows)),
            )
    for key, rows in prepared.items():
        if len(rows) == 1 and key not in hours:
            hours[key] = point(rows)
    profiles = {}
    for (night, hour, _), value in hours.items():
        profiles.setdefault(night, {}).setdefault(hour, []).append(value)
    return [
        [blocks[h][0] for h in range(6)]
        for _, blocks in sorted(profiles.items())
        if len(blocks) == 6 and all(len(values) == 1 for values in blocks.values())
    ]


def measurements(rows, signal, cutoff=None):
    """Use one unambiguous observation per day or session."""
    if signal == "glucose_hourly":
        return overnight_profiles(rows, cutoff)
    groups = {}
    for row in rows:
        key = row.observed_at if signal == "spo2" else local_time(row).date()
        groups.setdefault(key, []).append(row)
    return [
        [
            point(
                items,
                local_time(items[0]).replace(
                    tzinfo=timezone(timedelta(minutes=items[0].observed_offset_minutes or 0))
                ),
            )
        ]
        for _, items in sorted(groups.items())
        if len(items) == 1
    ]


def monitoring(history, signal):
    first = history[:7]
    center = [median(p.value for p in channel) for channel in zip(*first)]
    radius = [
        max(1e-6, 1.4826 * median(abs(p.value - m) for p in channel))
        for channel, m in zip(zip(*first), center)
    ]
    lower = [m - r for m, r in zip(center, radius)]
    upper = [m + r for m, r in zip(center, radius)]

    def sides(values):
        return [1 if v > hi else -1 if v < lo else 0 for v, lo, hi in zip(values, lower, upper)]

    # The first seven readings establish the band. Require out-of-band evidence after warm-up.
    observed = [[p.value for p in group] for group in history[-3:]]
    gap = timedelta(days=7 if signal == "spo2" else 1)
    pair = [0] * len(center)
    sustained = pair.copy()
    if len(history) >= 9 and history[-1][0].at - history[-2][0].at <= gap:
        pair = [a if a == b else 0 for a, b in zip(sides(observed[-2]), sides(observed[-1]))]
    if len(history) >= 10 and history[-2][0].at - history[-3][0].at <= gap:
        sustained = [a if a == b else 0 for a, b in zip(pair, sides(observed[0]))]
    level = [p.value for p in history[0]]
    variance = 1.0
    previous = history[0][0].at
    for group in history[1:]:
        elapsed = (group[0].at - previous).total_seconds() / 86400
        prior = variance + 0.03 * max(0, elapsed)
        variance = prior / (1 + prior)
        level = [v + variance * (p.value - v) for v, p in zip(level, group)]
        previous = group[0].at
    return {
        "center": center,
        "lower": lower,
        "upper": upper,
        "trend": level,
        "observed_departure": sustained,
        "prior_pair": pair,
        "baseline_observation_ids": [i for group in first for p in group for i in p.ids],
    }


async def _maybe_route_review_case(session, job, result):
    """Open one durable evidence_review case when an approved plan covers a departure."""
    monitor = result["monitoring"]
    if not (
        any(d != 0 for d in monitor["observed_departure"])
        or any(monitor.get("predicted_continuation") or [])
    ):
        return None
    episode = await session.get(Episode, job.episode_id, with_for_update=True)
    if episode.status != "open":
        return None
    now = datetime.now(UTC)
    approved_plan = await session.scalar(
        select(CarePlanVersion)
        .join(CarePlan, CarePlan.id == CarePlanVersion.care_plan_id)
        .where(
            CarePlan.episode_id == job.episode_id,
            CarePlanVersion.status == "approved",
        )
        .order_by(CarePlanVersion.approved_at.desc(), CarePlanVersion.version_number.desc())
        .limit(1)
    )
    if approved_plan is None:
        return None
    if approved_plan.effective_at and approved_plan.effective_at > now:
        return None
    if approved_plan.effective_until and approved_plan.effective_until <= now:
        return None
    existing_id = await session.scalar(
        select(WorkflowCase.id)
        .where(
            WorkflowCase.episode_id == job.episode_id,
            WorkflowCase.case_type == "evidence_review",
            WorkflowCase.status.notin_(("resolved", "failed")),
        )
        .limit(1)
    )
    if existing_id is not None:
        return str(existing_id)
    case_id = uuid4()
    session.add(
        WorkflowCase(
            id=case_id,
            episode_id=job.episode_id,
            case_type="evidence_review",
            reason=(
                f"Longitudinal monitoring flagged {job.signal} departure at "
                f"{result['evidence_cutoff']}."
            ),
            question=f"Review {job.signal} trend against personal baseline and confirm next step.",
            status="queued",
            thread_id=f"case:{case_id}",
        )
    )
    session.add(
        WorkflowJob(
            job_type="case.start",
            payload={"case_id": str(case_id), "request_id": job.request_id},
            idempotency_key=f"case.start:{case_id}",
            available_at=now,
        )
    )
    session.add(
        GraphOutboxEvent(
            aggregate_type="episode",
            aggregate_id=job.episode_id,
            event_type="workflow_case.created",
            payload={"episode_id": str(job.episode_id), "source_id": str(case_id)},
        )
    )
    session.add(
        AuditEvent(
            event_type="workflow_case.created",
            resource_type="workflow_case",
            resource_id=case_id,
            request_id=job.request_id or "forecast-worker",
            details={
                "signal": job.signal,
                "plan_version_id": str(approved_plan.id),
                "forecast_job_id": str(job.id),
            },
        )
    )
    return str(case_id)


async def process_one(sessions, runtime):
    async with sessions.begin() as session:
        job = await session.scalar(
            select(ForecastJob)
            .where(ForecastJob.result.is_(None), ForecastJob.available_at <= datetime.now(UTC))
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
                    Observation.observation_type.in_(
                        ["glucose", "glucose_hourly"]
                        if job.signal == "glucose_hourly"
                        else [job.signal]
                    ),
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
                key=lambda h: (len(h) >= 7, h[-1][-1].at),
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
            "request_id": job.request_id,
        }
        if len(history) >= 7:
            window = history[-7:]
            evidence_ids = {i for group in window for point in group for i in point.ids}
            result.update(
                status="ready",
                evidence_cutoff=max(
                    r.observed_at for r in rows if str(r.id) in evidence_ids
                ).isoformat(),
                observation_ids=[i for group in window for r in group for i in r.ids],
                input_values=[[r.value for r in group] for group in window],
                known_by=datetime.now(UTC).isoformat(),
                source=next(r.source for r in rows if str(r.id) in evidence_ids),
                source_device=next(r.source_device for r in rows if str(r.id) in evidence_ids),
            )
            result["monitoring"] = monitoring(history, job.signal)
            if horizon == "next_session":
                result["target_times"] = [None]
            else:
                anchor = window[-1][0].at + timedelta(days=1)
                if horizon == "next_overnight":
                    result["target_times"] = [
                        (anchor + timedelta(hours=h)).isoformat() for h in range(6)
                    ]
                else:
                    result["target_dates"] = [anchor.date().isoformat()]
                    result["target_times"] = [
                        anchor.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
                    ]
            try:
                result["forecasts"] = await asyncio.to_thread(
                    runtime.predict, signal, result["input_values"]
                )
                persistence = result["forecasts"].get("persistence", {})
                if persistence.get("status") == "ready":
                    monitor = result["monitoring"]
                    monitor["predicted_continuation"] = [
                        side != 0 and (value > hi if side > 0 else value < lo)
                        for side, value, lo, hi in zip(
                            monitor["prior_pair"],
                            persistence["values"],
                            monitor["lower"],
                            monitor["upper"],
                        )
                    ]
            except Exception:
                logger.warning("Forecast inference failed", extra={"request_id": job.request_id})
                job.attempts += 1
                if job.attempts < 3:
                    job.available_at = datetime.now(UTC) + timedelta(seconds=10 * job.attempts)
                    return True
                result.update(status="unavailable", reason="inference_failed")
            else:
                available = sum(item["status"] == "ready" for item in result["forecasts"].values())
                result["status"] = (
                    "unavailable"
                    if not available
                    else "ready"
                    if available == len(result["forecasts"])
                    else "partial"
                )
            if review_case_id := await _maybe_route_review_case(session, job, result):
                result["review_case_id"] = review_case_id
        else:
            result["reason"] = "seven_eligible_observations_required"
        result["computed_at"] = datetime.now(UTC).isoformat()
        job.result = result
        logger.info(
            "Forecast assessment completed",
            extra={"request_id": job.request_id, "signal": job.signal, "outcome": result["status"]},
        )
        return True
