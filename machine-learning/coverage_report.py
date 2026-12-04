"""Summarize preparation outputs and inspect coverage at the participant level."""

import pandas as pd
import pyarrow.parquet as pq


def block(frame):
    return "\n~~~\n" + frame.to_string() + "\n~~~\n"


def details(out, data):
    sections = ["\n## Coverage audit", ""]
    summaries = []
    manifests = []
    for cohort in ("human", "loop", "tolife"):
        frame = pd.read_parquet(out / f"{cohort}.parquet")
        frame = frame.sort_values(["person", "signal", "time"])
        keys = ["signal", "person", "split"]
        frame["gap_days"] = frame.groupby(keys).time.diff().dt.total_seconds() / 86400
        stats = (
            frame.groupby(keys)
            .agg(
                observations=("value", "size"),
                targets=("target", "count"),
                first=("time", "min"),
                last=("time", "max"),
                maximum_gap_days=("gap_days", "max"),
            )
            .reset_index()
        )
        assert frame.groupby("person").split.nunique().max() == 1
        assert not frame.duplicated(["signal", "person", "time"]).any()
        scored = frame[frame.target.notna()]
        assert (scored.target_time > scored.time).all()
        stats["cohort"] = cohort
        manifests.append(stats)
        by_signal = stats.groupby("signal").agg(
            people=("person", "size"),
            eligible=("targets", lambda x: (x > 0).sum()),
            median_observations=("observations", "median"),
            median_targets=("targets", "median"),
            first=("first", "min"),
            last=("last", "max"),
        )
        sections.append(block(by_signal))
        if cohort == "human":
            good = stats[stats.targets > 0]
            sections.append(
                "People with scoring windows in all three Fitbit signals: "
                f"{(good.groupby('person').signal.nunique() == 3).sum()}."
            )
        if cohort == "loop":
            sections.append(
                "All six hourly targets form one profile. Complete nights: "
                f"{len(frame) // 6:,}. Eligible next-night profiles: "
                f"{frame.target.count() // 6:,}."
            )
        for signal, group in frame.groupby("signal"):
            if cohort == "loop" and signal != "CGM_00h":
                continue
            ranks = stats[stats.signal.eq(signal)].sort_values(["maximum_gap_days", "person"])
            for kind, position in [
                ("short gaps", 0),
                ("median gaps", len(ranks) // 2),
                ("long gaps", -1),
            ]:
                person = ranks.iloc[position].person
                trace = group[group.person.eq(person)].copy()
                trace["coverage_example"] = kind
                summaries.append(trace)
    pd.concat(manifests).to_csv(out / "participant_coverage.csv", index=False)
    pd.concat(summaries).to_parquet(out / "example_timelines.parquet", index=False)
    audit = pd.read_csv(out / "wearable_audit.csv")
    sections.append(
        block(
            audit.groupby("signal").agg(
                files=("person", "size"),
                pointers=("pointer", "sum"),
                source_rows=("raw", "sum"),
                duplicate_timestamps=("duplicate_times", "sum"),
                retained_days=("valid_days", "sum"),
            )
        )
    )
    base = data / "index"
    ev = pd.read_csv(base / "exacerbations_all.csv")
    kits = pd.read_csv(base / "kits.csv")
    sections.append(
        f"TOLIFE manifest has {len(kits)} kits, {kits['Patient-ID'].nunique()} patients. "
        f"Event register has {len(ev)} records across {ev['Kit-id'].nunique()} kits; "
        f"{len(ev.drop_duplicates(['Kit-id', 'Date']))} distinct kit/date events. Events "
        "on the same date count once. No merging across dates."
    )
    e = pd.read_parquet(out / "copd.parquet")
    for label, group in [("All eligible days", e), ("With recent SpO2", e.dropna(subset=["spo2"]))]:
        sections.append(
            label
            + block(
                group.assign(case_person=group.person.where(group.event.eq(1)))
                .groupby("split")
                .agg(
                    days=("person", "size"),
                    people=("person", "nunique"),
                    positive_days=("event", "sum"),
                    event_people=("case_person", "nunique"),
                )
            )
        )
    quality = []
    for name, col in [("BRI", "rf_mean"), ("PEI", "SpO2")]:
        frames = [pd.read_csv(f).assign(kit=f.parent.name) for f in base.rglob(name + ".csv")]
        d = pd.concat(frames)
        quality.append(
            dict(
                file=name,
                files=len(frames),
                rows=len(d),
                unavailable=(d.data_validity != 1).sum(),
                available_failed_quality=((d.data_validity == 1) & (d.index_validity != 1)).sum(),
                duplicate_kit_timestamp=d.duplicated(["kit", "Timestamp"]).sum(),
            )
        )
    sections.append(block(pd.DataFrame(quality)))
    replay = pd.read_parquet(out / "barka_phase_days.parquet")
    clinical = pd.read_csv(next(data.glob("BarKA*clinical*.csv")))
    counts = (
        replay[replay.step_minutes >= 960].groupby(["fakeId", "Phase"]).size().unstack(fill_value=0)
    )
    candidates = counts.loc[counts.index.isin(clinical.fakeId)].min(axis=1).sort_index()
    if len(candidates) and candidates.max() > 0:
        sections.append(
            f"BarKA replay candidate {candidates.idxmax()} maximizes the smaller phase's "
            "number of days with 960 observed step records; alphabetical tie break. "
            f"Retained days per phase: {counts.loc[candidates.idxmax()].to_dict()}."
        )
    sections.append(
        block(
            replay.groupby("Phase").agg(
                people=("fakeId", "nunique"),
                participant_days=("day", "size"),
                hr_samples=("hr_samples", "sum"),
                sleep_stage_samples=("sleep_stage_samples", "sum"),
            )
        )
    )
    sections.append("## Additional source inventory")
    for f in sorted(data.glob("*.csv")):
        if "Fitbit" in f.name:
            size = sum(len(chunk) for chunk in pd.read_csv(f, usecols=["fakeId"], chunksize=500000))
        else:
            size = len(pd.read_csv(f))
        sections.append(f"- {f.name}: {size:,} rows.")
    for f in sorted(data.glob("*.parquet")):
        meta = pq.ParquetFile(f).metadata
        sections.append(
            f"- {f.name}: {meta.num_rows:,} rows, {meta.num_columns} columns. The earlier "
            "audit found 169 identities shared between files; publisher attribution is "
            "unconfirmed."
        )
    sections += [
        "",
        "## Source interpretation",
        "",
        "Human Rhythms' bundled README specifies academic use. TOLIFE v2 describes 86 "
        "monitored participants and CC BY 4.0. Its dictionary documents the 20:00 "
        "boundary, midnight start-of-night BRI label and both binary quality flags. See "
        "[release](https://zenodo.org/records/23263785). Loop participant dates are "
        "shifted and roster offsets are fixed. The wearable, glucose and respiratory "
        "cohorts are independent. The parquet files written here represent research "
        "splits. Training, calibration, production permissions and clinical validation "
        "are separate steps.",
    ]
    sections.append(
        "This release has too few eligible event-bearing people across folds to estimate "
        "out-of-person classifier performance. Defer classifier fitting and report "
        "retrospective event windows. Evaluate SpO2 forecasting experimentally on "
        "observed sessions, with participant-level uncertainty."
    )
    nights = pd.read_parquet(out / "loop_night_quality.parquet")
    retained = int((nights.valid_hours == 6).sum())
    assert retained == len(pd.read_parquet(out / "loop.parquet", columns=["person"])) // 6
    sections.append(
        f"Raw Loop had {len(nights):,} participant-nights with at least one qualifying "
        f"observation, of which {len(nights) - retained:,} failed hourly coverage. "
        f"{int((nights.max_internal_gap_minutes > 30).sum()):,} nights contained an "
        f"internal gap over 30 minutes. {int(nights.conflicts.sum()):,} occupied "
        "five-minute slots had conflicting values."
    )
    source = out / "loop_source_audit.csv"
    if source.exists():
        sections.append(block(pd.read_csv(source).drop(columns="device_counts")))
    return "\n".join(sections)


def loop_context(out, data):
    """Scan source units, offset availability, device and insulin context without pooling doses."""
    from collections import Counter

    import pyarrow as pa
    import pyarrow.csv as csv

    rows = []
    base = next(data.rglob("PtRoster.txt")).parent
    roster = pd.read_csv(base / "PtRoster.txt", sep="|").set_index("PtID")
    for path in sorted(base.glob("LOOPDevice*.txt")):
        is_cgm = "CGM" in path.stem
        if not (is_cgm or "Basal" in path.stem or "Bolus" in path.stem):
            continue
        cols = ["PtID", "UTCDtTm", "TmZnOffset"]
        value_col = "CGMVal" if is_cgm else "Rate" if "Basal" in path.stem else "Normal"
        cols += ["Units", "OriginDeviceModel"] if is_cgm else []
        cols += [value_col]
        scan = csv.open_csv(
            path,
            read_options=csv.ReadOptions(block_size=16 << 20),
            parse_options=csv.ParseOptions(delimiter="|"),
            convert_options=csv.ConvertOptions(
                include_columns=cols, column_types={c: pa.string() for c in cols}
            ),
        )
        total = missing = offsets = unmapped = 0
        ids = set()
        units = Counter()
        devices = Counter()
        for batch in scan:
            d = batch.to_pandas()
            ids.update(d.PtID.unique())
            total += len(d)
            missing += (d.UTCDtTm.eq("") | d[value_col].eq("")).sum()
            offsets += d.TmZnOffset.ne("").sum()
            if is_cgm:
                units.update(d.Units.value_counts().to_dict())
                devices.update(d.OriginDeviceModel.value_counts().to_dict())
        unmapped = len(set(map(int, ids)) - set(roster.index))
        rows.append(
            dict(
                file=path.name,
                rows=total,
                people=len(ids),
                ids_outside_roster=unmapped,
                missing_time_or_primary_value=missing,
                with_record_offset=offsets,
                unit_counts=str(dict(units)),
                device_counts=str(dict(devices)),
            )
        )
    a = pd.DataFrame(rows)
    a.to_csv(out / "loop_source_audit.csv", index=False)
    print(a.drop(columns="device_counts").to_string(index=False))


def timeline_figure(out):
    import matplotlib.pyplot as plt

    d = pd.read_parquet(out / "example_timelines.parquet")
    signals = d.signal.unique()
    fig, axes = plt.subplots(len(signals), 3, figsize=(12, 2.1 * len(signals)), squeeze=False)
    for row, signal in enumerate(signals):
        for col, kind in enumerate(["short gaps", "median gaps", "long gaps"]):
            a = axes[row, col]
            v = d[(d.signal == signal) & (d.coverage_example == kind)]
            elapsed = (v.time - v.time.min()).dt.total_seconds() / 86400
            a.scatter(elapsed, v.value, s=2)
            a.set_title(f"{signal} | {kind}", fontsize=8)
            a.set_xlabel("Days since first usable observation", fontsize=7)
    fig.tight_layout()
    plt.show()
