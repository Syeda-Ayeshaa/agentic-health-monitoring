"""Prepare cohort-specific observed series and leakage-safe scoring targets."""

import hashlib
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = DATA / "prepared_v2"
OUT.mkdir(exist_ok=True)
DAY = pd.Timedelta(days=1)


def split(person, cohort):
    n = int(hashlib.sha256(f"{cohort}/{person}".encode()).hexdigest()[:8], 16)
    if cohort == "tolife":
        return f"fold{n % 5}"
    return "train" if n % 10 < 7 else "validation" if n % 10 < 9 else "test"


def targets(series, cohort, signal, person, irregular=False):
    s = series.dropna().sort_index()
    s = (
        s.groupby(level=0).agg(lambda v: v.iloc[0] if v.nunique() == 1 else np.nan).dropna()
        if s.index.has_duplicates
        else s
    )
    d = s.rename("value").to_frame()
    d["target_time"] = d.index.to_series().shift(-1)
    d["target"] = s.shift(-1)
    gap = d.target_time - d.index
    eligible = (np.arange(len(s)) >= 6) & (gap <= (7 if irregular else 1) * DAY)
    d.loc[~eligible, ["target"]] = np.nan
    return (
        d.rename_axis("time")
        .reset_index()
        .assign(person=str(person), signal=signal, split=split(person, cohort))
    )


def save(frames, name):
    d = pd.concat(frames, ignore_index=True)
    d.to_parquet(OUT / (name + ".parquet"), index=False)
    print(name, len(d), "rows")
    if "target" in d:
        print(
            d.dropna(subset=["target"])
            .groupby(["signal", "split"])
            .agg(windows=("target", "size"), people=("person", "nunique"))
            .to_string()
        )
    return d


def wearables():
    base = next(DATA.rglob("Cleaned_Raw_Data")) / "Fitbit"
    frames, audit = [], []
    for folder, col, tm in [
        ("Heart_Rate_Summary", "heartrate_daily_restinghr", "local_date_time"),
        ("Sleep_Summary", "minutes_asleep", "local_end_date_time"),
        ("Steps", "value", "dateTime"),
    ]:
        for f in sorted((base / folder).glob("*.csv")):
            with f.open("rb") as h:
                pointer = h.readline().startswith(b"version https://git-lfs")
            if pointer:
                audit.append((folder, f.stem, 0, 0, 0, True))
                continue
            d = pd.read_csv(f)
            raw = len(d)
            if folder == "Sleep_Summary":
                d = d[d.is_main_sleep.astype(str).str.lower().eq("true")]
            s = pd.Series(
                pd.to_numeric(d[col], errors="coerce").to_numpy(),
                index=pd.to_datetime(d[tm], errors="coerce"),
            )
            s = s[s.index.notna()].dropna()
            dupe = s.index.duplicated().sum()
            if dupe:
                g = s.groupby(level=0)
                s = g.first().where(g.nunique() == 1).dropna()
            if folder == "Steps":
                s = s[s.between(0, 400)]
                g = s.resample("D")
                s = g.sum(min_count=1).where((g.count() >= 960) & (g.sum() > 0))
            else:
                s = s[s.between(20, 240) if folder == "Heart_Rate_Summary" else s.between(1, 1440)]
                s.index = s.index.normalize()
            frame = targets(s, "human", folder, f.stem)
            frames.append(frame)
            audit.append((folder, f.stem, raw, dupe, len(frame), False))
    pd.DataFrame(
        audit, columns=["signal", "person", "raw", "duplicate_times", "valid_days", "pointer"]
    ).to_csv(OUT / "wearable_audit.csv", index=False)
    return save(frames, "human")


def glucose():
    base = next(DATA.rglob("PtRoster.txt")).parent
    offsets = pd.read_csv(base / "PtRoster.txt", sep="|").set_index("PtID").PtTimezoneOffset
    frames = []
    audit = []
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        folder = Path(tmp)
        for f in sorted(base.glob("*CGM*.txt")):
            raw = valid = 0
            for i, d in enumerate(
                pd.read_csv(
                    f, sep="|", usecols=["PtID", "UTCDtTm", "CGMVal", "Units"], chunksize=400000
                )
            ):
                raw += len(d)
                t = pd.to_datetime(d.UTCDtTm, errors="coerce") + pd.to_timedelta(
                    pd.to_numeric(d.PtID.map(offsets), errors="coerce"), unit="h"
                )
                keep = t.dt.hour.lt(6) & d.Units.eq("mmol/L") & d.CGMVal.gt(0)
                v = d.loc[keep, ["PtID", "CGMVal"]].assign(slot=t[keep].dt.floor("5min"))
                valid += len(v)
                for bucket, part in v.groupby(v.PtID % 16):
                    part.to_parquet(folder / f"{bucket}-{f.stem}-{i}.parquet", index=False)
            audit.append((f.name, raw, valid))
        quality = []
        for bucket in range(16):
            files = list(folder.glob(f"{bucket}-*.parquet"))
            if not files:
                continue
            d = pd.concat(map(pd.read_parquet, files))
            quality.append(night_quality(d))
            g = d.groupby(["PtID", "slot"]).CGMVal
            slots = g.mean().where(g.nunique() == 1).dropna().reset_index()
            slots["hour"] = slots.slot.dt.floor("h")
            blocks = slots.groupby(["PtID", "hour"]).CGMVal.agg(["count", "mean"]).reset_index()
            blocks = blocks[blocks["count"] >= 10].copy()
            blocks["day"] = blocks.hour.dt.normalize()
            blocks = blocks[blocks.groupby(["PtID", "day"]).hour.transform("size") == 6]
            for (p, h), b in blocks.groupby(["PtID", blocks.hour.dt.hour]):
                frames.append(targets(b.set_index("hour")["mean"], "loop", f"CGM_{h:02}h", p))
    pd.concat(quality).to_parquet(OUT / "loop_night_quality.parquet", index=False)
    print("CGM file, raw rows, observed overnight rows:", audit)
    return save(frames, "loop")


def respiratory():
    base = DATA / "index"
    kits = pd.read_csv(base / "kits.csv")
    events = pd.read_csv(base / "exacerbations_all.csv", parse_dates=["Date"])
    frames = []
    rows = []
    for _, k in kits.iterrows():
        kit = k["Kit-ID"]
        person = str(k["Patient-ID"])
        dates = (
            events.loc[events["Kit-id"].eq(kit), "Date"].dropna().drop_duplicates().sort_values()
        )
        series = {}
        for file, col in [("BRI", "rf_mean"), ("PEI", "SpO2")]:
            d = pd.read_csv(base / k.Country / kit / (file + ".csv"))
            utc = pd.to_datetime(d.Timestamp, utc=True, format="mixed")
            if file == "BRI":
                zone = {
                    "GERMANY": "Europe/Berlin",
                    "SPAIN": "Europe/Madrid",
                    "ITALY": "Europe/Rome",
                }[k.Country]
                day = utc.dt.tz_convert(zone).dt.tz_localize(None).dt.normalize() + DAY
                observed = day
            else:
                observed = utc.dt.tz_localize(None)
                day = (observed + pd.Timedelta(hours=4)).dt.normalize()
            keep = (
                d.data_validity.eq(1)
                & d.index_validity.eq(1)
                & d[col].between(1, 100)
                & day.between(pd.Timestamp(k.first_day), pd.Timestamp(k.last_day))
            )
            s = pd.Series(d.loc[keep, col].to_numpy(), index=observed[keep])
            frames.append(targets(s, "tolife", col, person, file == "PEI"))
            series[col] = d.loc[keep].groupby(day[keep])[col].median().sort_index()
        rr = series["rf_mean"]
        oxygen = series["SpO2"]
        for day, value in rr.items():
            past = rr.loc[day - 7 * DAY : day - DAY]
            if (
                len(past) < 4
                or day + 3 * DAY > pd.Timestamp(k.last_day)
                or dates.between(day - 13 * DAY, day).any()
            ):
                continue
            future = dates[dates.between(day + DAY, day + 3 * DAY)]
            recent = oxygen.loc[day - 2 * DAY : day]
            rows.append(
                dict(
                    person=person,
                    kit=kit,
                    day=day,
                    rate=value,
                    prior_rate=past.median(),
                    spo2=recent.iloc[-1] if len(recent) else np.nan,
                    event=int(len(future) > 0),
                    event_date=future.min(),
                    split=split(person, "tolife"),
                )
            )
    print(
        "Kits",
        len(kits),
        "register rows",
        len(events),
        "unique kit/date",
        len(events.drop_duplicates(["Kit-id", "Date"])),
    )
    a = save(frames, "tolife")
    e = save([pd.DataFrame(rows)], "copd")
    print(e.groupby("split").agg(days=("day", "size"), positive=("event", "sum")))
    return a, e


def fixtures():
    c = pd.read_csv(next(DATA.glob("BarKA*clinical*.csv")))
    b = pd.read_csv(
        next(DATA.glob("BarKA*Fitbit*.csv")), parse_dates=["fakeTime"], date_format="mixed"
    )
    print(
        "BarKA wearable / clinical / common people",
        b.fakeId.nunique(),
        c.fakeId.nunique(),
        len(set(c.fakeId) & set(b.fakeId)),
    )
    b["day"] = b.fakeTime.dt.normalize()
    g = (
        b.groupby(["fakeId", "Phase", "day"])
        .agg(
            step_minutes=("Steps", "count"),
            steps=("Steps", lambda x: x.sum(min_count=1)),
            hr_samples=("HeartRate", "count"),
            mean_recorded_hr=("HeartRate", "mean"),
            sleep_stage_samples=("SleepStage", "count"),
        )
        .reset_index()
    )
    g.to_parquet(OUT / "barka_phase_days.parquet", index=False)
    print(g.groupby("Phase").agg(days=("day", "size"), people=("fakeId", "nunique")))
    bp = pd.read_csv(DATA / "subjects_info.csv")
    pairs = pd.concat(
        [
            bp.assign(moment=m, systolic=bp["bp_sys_" + m], diastolic=bp["bp_dia_" + m])[
                ["record", "activity", "moment", "systolic", "diastolic"]
            ]
            for m in ("start", "end")
        ]
    )
    pairs.to_parquet(OUT / "cuff.parquet", index=False)
    print("Cuff paired readings", len(pairs.dropna()))


def report():
    from coverage_report import details

    lines = [
        "# Data exploration and training preparation",
        "",
        "Prepared files are in data/prepared_v2. Each series row contains a measured "
        "value, participant, observation time, group assignment and optional supervised "
        "target. Filter on non-null target for scored examples. Retain earlier "
        "observations to initialize personal state.",
        "",
    ]
    for name in ("human", "loop", "tolife"):
        d = pd.read_parquet(OUT / (name + ".parquet"))
        scored = d.dropna(subset=["target"])
        table = scored.groupby(["signal", "split"]).agg(
            windows=("target", "size"), participants=("person", "nunique")
        )
        lines.extend(
            [
                f"## {name}",
                "",
                f"{len(d):,} observed rows across {d.person.nunique()} people.",
                "",
                "~~~",
                table.to_string(),
                "~~~",
                "",
            ]
        )
        gaps = d.groupby(["person", "signal"]).time.diff().dt.total_seconds() / 86400
        lines.append(
            "Median and maximum elapsed days between usable observations: "
            f"{gaps.median():.2f}, {gaps.max():.1f}."
        )
    e = pd.read_parquet(OUT / "copd.parquet")
    for label, sub in [
        ("All respiratory days", e),
        ("Matched oxygen days", e.dropna(subset=["spo2"])),
    ]:
        pos = sub[sub.event == 1]
        lines.append(
            f"{label}: {len(sub)} decisions, {len(pos)} positive windows, "
            f"{len(pos.drop_duplicates(['kit', 'event_date']))} distinct future events in "
            f"{pos.person.nunique()} people."
        )
    lines.extend(["", "## Processing and model decisions", "", METHODS, details(OUT, DATA)])
    (ROOT / "docs/data_exploration.md").write_text("\n".join(lines), encoding="utf8")
    print("\n".join(lines))


METHODS = """
Use separate local linear trend models for resting HR (bpm), steps (daily recorded count),
main sleep (minutes asleep on wake date), and nightly respiratory rate (breaths/min). Use
seven prior or current observations and score the next calendar day. Compare against a
personal rolling median. Working eligibility limits are 20-240 bpm for resting heart rate,
1-1,440 minutes for main sleep, and 0-400 steps per minute. For steps require 960 observed
minutes and positive activity; partial wear can still undercount. Raw Fitbit zeros alone
cannot verify wear. Exclude conflicting duplicate times. Preserve gaps without interpolation
or global normalization.

For raw Jaeb Loop, use participant roster offsets as a fixed local-standard-time
approximation. DST and travel can shift apparent nights. Aggregate midnight to 06:00 into
six hourly means (mmol/L), requiring ten distinct five-minute slots per hour and all six
hours. Conflicting values in one slot are conservatively omitted. Compare a seasonal state-
space forecast against historical personal hour medians. For a whole-night forecast use only
history through the preceding night. Basal and bolus carry UTC timestamps and participant
keys; retain as source context. The multi-study parquet provenance remains unverified and
those files are excluded.

For TOLIFE assign BRI to the morning after the local start-of-night date and PEI to the
study day ending at 20:00 UTC; preserve the PEI UTC session time. Use manifest monitoring
bounds and both validity flags. Retain SpO2 sessions at their timestamps and score
subsequent sessions within seven days after seven observations. Compare an elapsed-time
trend against the last reading. For the three-day retrospective COPD endpoint require four
respiratory observations in the previous seven days and observed breathing rate today.
Exclude event date and following 13 days as an assumed recovery interval; censor the final
three monitoring days. Oxygen uses the latest available session on the current or two
previous days. Compare regularized logistic regression with a personal respiratory deviation
rule, comparing oxygen on matched days. Registry dates indicate documentation. Sparse events
per fold limit conclusions.

Human Rhythms and Loop use deterministic participant hash partitions (70/20/10 expected).
TOLIFE uses five participant hash folds. Inspect event support before fitting. Report per-
person MAE, RMSE, interval coverage and width. Compare TimesFM 2.5 zero-shot on identical
windows only. COPD evaluation should report event recall, alert precision, false alerts per
patient-week and lead time. Calibration and threshold selection belong within development
participants.

BarKA phase-day counts support external replay. Mean HR summarizes sampled HR, and fatigue
belongs to week 0/4/8 milestones. Cuff pairs retain activity and start/end context. BIDMC,
Dexcom, food logs and harmonized parquet stay outside fitting. Source observations are
retrospective; actual ingestion times are unavailable. Dataset permissions and deployment
validation remain separate from this preparation."""


def night_quality(rows):
    grouped = rows.groupby(["PtID", "slot"]).CGMVal
    slots = grouped.agg(["size", "nunique"]).reset_index()
    slots["day"] = slots.slot.dt.normalize()
    slots["hour"] = slots.slot.dt.hour
    slots["conflict"] = slots["nunique"].gt(1)
    valid = slots[~slots.conflict].copy()
    valid["gap_minutes"] = valid.groupby(["PtID", "day"]).slot.diff().dt.total_seconds() / 60
    hours = valid.groupby(["PtID", "day", "hour"]).size().ge(10).groupby(level=[0, 1]).sum()
    result = slots.groupby(["PtID", "day"]).agg(
        rows=("size", "sum"), slots=("slot", "size"), conflicts=("conflict", "sum")
    )
    result["valid_hours"] = hours.reindex(result.index, fill_value=0)
    result["max_internal_gap_minutes"] = valid.groupby(["PtID", "day"]).gap_minutes.max()
    return result.reset_index()


def overnight_profiles():
    """One forecast origin for all six hourly targets of the next overnight profile."""
    d = pd.read_parquet(OUT / "loop.parquet")
    d["night"] = d.time.dt.normalize()
    index = ["person", "split", "night"]
    measured = d.pivot(index=index, columns="signal", values="value")
    target = d.pivot(index=index, columns="signal", values="target").add_prefix("next_")
    profiles = measured.join(target).reset_index()
    profiles["history_through"] = profiles.night + pd.Timedelta(hours=6)
    profiles["target_night"] = profiles.night + DAY
    profiles.to_parquet(OUT / "loop_profiles.parquet", index=False)
    return profiles.groupby("split").agg(
        nights=("night", "size"), targets=("next_CGM_00h", "count")
    )
