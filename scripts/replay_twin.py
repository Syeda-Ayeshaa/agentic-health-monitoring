"""Replay one participant's observations from a CSV into one new demo episode."""

import argparse
import csv
import json
import time
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen
from uuid import uuid4


def send(base, path, body=None):
    request = Request(
        base + path,
        None if body is None else json.dumps(body).encode(),
        {"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def replay(base, rows, speed, wait_seconds, batch_minutes=0):
    stamped = [(datetime.fromisoformat(row["observed_at"]), row) for row in rows]
    if not stamped:
        raise ValueError("The replay requires at least one observation.")
    if any(stamp.utcoffset() is None for stamp, _ in stamped):
        raise ValueError("Replay timestamps must include offsets.")
    stamped.sort(key=lambda entry: entry[0])
    first_stamp = stamped[0][0]
    tag = uuid4().hex
    patient = send(base, "/patients", {"display_name": "Research replay", "external_ref": tag})
    episode = send(base, "/episodes", {"patient_id": patient["id"]})["id"]
    prefix = f"/episodes/{episode}"
    print(f"Episode {episode}", flush=True)
    start = time.monotonic()
    batches = {}
    for index, (stamp, row) in enumerate(stamped):
        bucket = (
            int((stamp - first_stamp).total_seconds() // (batch_minutes * 60))
            if batch_minutes
            else stamp
        )
        batches.setdefault(bucket, []).append((index, stamp, row))
    for batch in batches.values():
        stamp = batch[-1][1]
        if speed:
            delay = (stamp - first_stamp).total_seconds() / speed - (time.monotonic() - start)
            if delay > 0:
                time.sleep(delay)
        observations = [
            dict(
                source_event_id=f"{tag}/{index}",
                observation_type=row["observation_type"],
                observed_at=row["observed_at"],
                value=float(row["value"]),
                unit=row["unit"],
                time_precision="exact",
            )
            for index, _, row in batch
        ]
        for cursor in range(0, len(observations), 1000):
            send(
                base,
                prefix + "/observations/batches",
                {"source": "research-replay", "observations": observations[cursor : cursor + 1000]},
            )
        deadline = time.monotonic() + wait_seconds
        while wait_seconds:
            state = send(base, prefix + "/twin")
            if not state["forecast_pending"]:
                break
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Forecast worker did not catch up to {stamp.isoformat()}")
            time.sleep(0.25)
    return episode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000/api/v1")
    parser.add_argument(
        "--speed", type=float, default=0, help="Replay speed, 0 sends without delay"
    )
    parser.add_argument("--wait-seconds", type=float, default=120)
    parser.add_argument("--batch-minutes", type=int, default=0)
    args = parser.parse_args()
    if min(args.speed, args.wait_seconds, args.batch_minutes) < 0:
        parser.error("Replay settings must be nonnegative")
    with args.csv.open(newline="", encoding="utf-8-sig") as source:
        replay(
            args.base_url,
            list(csv.DictReader(source)),
            args.speed,
            args.wait_seconds,
            args.batch_minutes,
        )


if __name__ == "__main__":
    main()
