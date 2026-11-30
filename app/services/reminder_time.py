from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo


def adjust_for_quiet_hours(
    due_at: datetime, timezone: str, quiet_start: str | None, quiet_end: str | None
) -> datetime:
    zone = ZoneInfo(timezone)
    due_local = due_at.astimezone(zone)
    if quiet_start is None:
        return due_at.astimezone(UTC)
    start = time.fromisoformat(quiet_start)
    end = time.fromisoformat(quiet_end)
    local_time = due_local.timetz().replace(tzinfo=None)
    if start < end:
        in_quiet = start <= local_time < end
        target_date = due_local.date()
    else:
        in_quiet = local_time >= start or local_time < end
        target_date = due_local.date() + (timedelta(days=1) if local_time >= start else timedelta())
    if not in_quiet:
        return due_at.astimezone(UTC)
    naive_target = datetime.combine(target_date, end)
    for minute in range(181):
        candidate = naive_target + timedelta(minutes=minute)
        aware = candidate.replace(tzinfo=zone, fold=0)
        if aware.astimezone(UTC).astimezone(zone).replace(tzinfo=None) == candidate:
            return aware.astimezone(UTC)
    raise ValueError("Could not resolve quiet-hour boundary in timezone")


def resolve_local_datetime(day, local_time: time, timezone: str) -> datetime:
    """Resolve a local schedule time; DST gaps advance to the first valid minute."""
    zone = ZoneInfo(timezone)
    naive = datetime.combine(day, local_time)
    for minute in range(181):
        candidate = naive + timedelta(minutes=minute)
        aware = candidate.replace(tzinfo=zone, fold=0)
        if aware.astimezone(UTC).astimezone(zone).replace(tzinfo=None) == candidate:
            return aware.astimezone(UTC)
    raise ValueError("Could not resolve local reminder time in timezone")
