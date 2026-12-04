"""Read-only research audit. No cleaning, imputation, split assignment or model fitting."""

from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

SIGNALS = ("CGM", "basal", "bolus", "carbs", "insulin")


def find_root(start=None):
    start = Path(start or Path.cwd()).resolve()
    for path in (start, *start.parents):
        if (path / "data" / "train.parquet").is_file():
            return path
    raise FileNotFoundError("Run from the repository or machine-learning directory.")


def inventory(root):
    return pd.DataFrame(
        {"file": str(p.relative_to(root)), "bytes": p.stat().st_size}
        for p in sorted((root / "data").rglob("*"))
        if p.is_file()
    )


def parquet_metadata(root):
    rows, schemas = [], []
    for split in ("train", "test"):
        path = root / "data" / f"{split}.parquet"
        file = pq.ParquetFile(path)
        rows.append(
            dict(
                split=split,
                rows=file.metadata.num_rows,
                row_groups=file.num_row_groups,
                bytes=path.stat().st_size,
                schema_metadata_present=bool(file.schema_arrow.metadata),
            )
        )
        schemas.extend(
            dict(split=split, column=f.name, dtype=str(f.type)) for f in file.schema_arrow
        )
    return pd.DataFrame(rows), pd.DataFrame(schemas)


def profile_parquet(root, batch_size=262144):
    """Stream every column; retain aggregate statistics and study/subject identities only.

    Null, NaN and infinity are separate. Non-null counts are NOT valid coverage.
    No Arrow group_by/acero dependency, which is blocked on some Windows machines.
    """
    stats = defaultdict(Counter)
    identities = defaultdict(set)
    categorical = defaultdict(set)
    categorical_overflow = set()
    split_rows = Counter()
    for split in ("train", "test"):
        file = pq.ParquetFile(root / "data" / f"{split}.parquet")
        for batch_index, batch in enumerate(file.iter_batches(batch_size=batch_size)):
            split_rows[split] += batch.num_rows
            for source in pc.unique(batch["source_file"]).to_pylist():
                if source is None:
                    mask = pc.is_null(batch["source_file"])
                else:
                    mask = pc.equal(batch["source_file"], source)
                part = batch.filter(mask)
                identities[(split, source)].update(pc.unique(part["id"]).to_pylist())
                for field, values in zip(part.schema, part.columns, strict=True):
                    key = (split, source, field.name)
                    item = stats[key]
                    item["rows"] += len(values)
                    item["null"] += values.null_count
                    if pa.types.is_floating(field.type) or pa.types.is_integer(field.type):
                        finite = pc.is_finite(values)
                        item["nan"] += pc.sum(pc.fill_null(pc.is_nan(values), False)).as_py() or 0
                        item["infinite"] += (
                            pc.sum(pc.fill_null(pc.is_inf(values), False)).as_py() or 0
                        )
                        clean = pc.filter(values, pc.fill_null(finite, False))
                        item["zero"] += pc.sum(pc.equal(clean, 0)).as_py() or 0
                        item["negative"] += pc.sum(pc.less(clean, 0)).as_py() or 0
                        bounds = pc.min_max(clean).as_py()
                        if bounds["min"] is not None:
                            item["minimum"] = min(item.get("minimum", bounds["min"]), bounds["min"])
                            item["maximum"] = max(item.get("maximum", bounds["max"]), bounds["max"])
                    elif pa.types.is_boolean(field.type):
                        item["true"] += pc.sum(values).as_py() or 0
                    elif pa.types.is_timestamp(field.type):
                        bounds = pc.min_max(values).as_py()
                        if bounds["min"] is not None:
                            item["earliest"] = min(
                                item.get("earliest", bounds["min"]), bounds["min"]
                            )
                            item["latest"] = max(item.get("latest", bounds["max"]), bounds["max"])
                    elif pa.types.is_string(field.type):
                        item["blank"] += (
                            pc.sum(pc.equal(pc.utf8_trim_whitespace(values), "")).as_py() or 0
                        )
                        # shortcut: cap cardinality at 100; use disk aggregation for exact counts.
                        if (
                            field.name not in {"id", "misc_notes"}
                            and key not in categorical_overflow
                        ):
                            categorical[key].update(pc.unique(values).to_pylist())
                            if len(categorical[key]) > 100:
                                categorical[key] = set()
                                categorical_overflow.add(key)
            if batch_index % 100 == 0:
                print(f"{split}: {split_rows[split]:,}/{file.metadata.num_rows:,} rows", flush=True)
        assert split_rows[split] == file.metadata.num_rows
    records = []
    for (split, source, column), item in stats.items():
        row = dict(split=split, study=source, column=column, **item)
        row["missing_fraction"] = (item["null"] + item["nan"] + item["infinite"]) / item["rows"]
        row["categorical_count"] = (
            ">100"
            if (split, source, column) in categorical_overflow
            else len(categorical.get((split, source, column), set()))
        )
        records.append(row)
    return pd.DataFrame(records), identities


def split_audit(identities):
    rows = []
    for study in sorted({study for _, study in identities}, key=str):
        train = identities.get(("train", study), set()) - {None}
        test = identities.get(("test", study), set()) - {None}
        rows.append(
            dict(
                study=study,
                train_subjects=len(train),
                test_subjects=len(test),
                shared_subjects=len(train & test),
                unique_subjects=len(train | test),
            )
        )
    return pd.DataFrame(rows)


def load_subject_sample(root, study, subject_ids, max_rows=2000000):
    """Load entire selected subjects across both supplied files, with a hard RAM bound."""
    columns = ["source_file", "id", "date", *SIGNALS]
    parts, count = [], 0
    for split in ("train", "test"):
        file = pq.ParquetFile(root / "data" / f"{split}.parquet")
        for batch in file.iter_batches(batch_size=262144, columns=columns):
            mask = pc.and_(
                pc.equal(batch["source_file"], study),
                pc.is_in(batch["id"], value_set=pa.array(subject_ids)),
            )
            selected = batch.filter(mask)
            if selected.num_rows:
                count += selected.num_rows
                if count > max_rows:
                    raise MemoryError("Subject sample exceeded cap; reduce selected subject count.")
                frame = selected.to_pandas()
                frame["provided_split"] = split
                parts.append(frame)
    if not parts:
        raise ValueError("Selected subjects were not found.")
    return pd.concat(parts, ignore_index=True)


def temporal_audit(frame):
    """Sample diagnostics only. Deduplicated views count slots; no source is repaired."""
    rows, weeks = [], []
    for label, (_, part) in enumerate(frame.groupby(["source_file", "id"]), 1):
        dates = part["date"]
        valid = part.loc[dates.notna() & np.isfinite(part["CGM"]), ["date", "CGM"]]
        values_per_time = valid.groupby("date")["CGM"].nunique()
        conflict_times = values_per_time.index[values_per_time > 1]
        usable = valid.loc[~valid["date"].isin(conflict_times)].drop_duplicates("date")
        usable = usable.sort_values("date")
        times = pd.DatetimeIndex(usable["date"])
        differences = times.to_series().diff().dt.total_seconds()
        original_backwards = sum(
            (group["date"].diff().dt.total_seconds() < 0).sum()
            for _, group in part.groupby("provided_split")
        )
        exact = set(times)
        row = dict(
            subject_label=label,
            rows=len(part),
            null_times=int(dates.isna().sum()),
            duplicate_timestamp_rows=int(dates.duplicated(keep=False).sum()),
            conflicting_glucose_timestamps=len(conflict_times),
            backwards_in_file=int(original_backwards),
            median_spacing_seconds=differences.median(),
            gaps_over_10min=int((differences > 600).sum()),
            longest_gap_hours=differences.max() / 3600 if len(times) > 1 else None,
            off_five_minute_grid=int((dates.notna() & (dates != dates.dt.floor("5min"))).sum()),
            exact_30min_pairs=sum(t + pd.Timedelta(minutes=30) in exact for t in times),
            exact_60min_pairs=sum(t + pd.Timedelta(minutes=60) in exact for t in times),
        )
        rows.append(row)
        if len(times):
            # Full elapsed 7-day blocks; count exact-grid observations, never fill CGM.
            anchor = times.min().ceil("5min")
            end = times.max()
            full_blocks = int((end - anchor) // pd.Timedelta(days=7))
            aligned = times[times == times.floor("5min")]
            for block in range(full_blocks):
                start = anchor + pd.Timedelta(days=7 * block)
                stop = start + pd.Timedelta(days=7)
                observed = int(((aligned >= start) & (aligned < stop)).sum())
                weeks.append(
                    dict(
                        subject_label=label,
                        week_index=block,
                        observed_slots=observed,
                        expected_slots=2016,
                        coverage=observed / 2016,
                    )
                )
    weekly = pd.DataFrame(
        weeks,
        columns=["subject_label", "week_index", "observed_slots", "expected_slots", "coverage"],
    )
    return pd.DataFrame(rows), weekly


def raw_samples(root, limit_per_file=1000):
    import csv

    rows = []
    folder = root / "data" / "Loop study public dataset" / "Data Tables"
    for path in sorted(folder.glob("*.txt")):
        counts = Counter()
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, delimiter="|")
            fields = reader.fieldnames
            for index, row in enumerate(reader):
                if index >= limit_per_file:
                    break
                counts["sample_rows"] += 1
                for field in ("Units", "CarbUnits", "BasalType", "BolusType", "DataSource"):
                    if field in row:
                        counts[f"{field}={row[field] or '(blank)'}"] += 1
                for field in ("UTCDtTm", "DeviceDtTm"):
                    if field in row and not row[field]:
                        counts[f"missing_{field}"] += 1
        rows.append(dict(file=path.name, columns=len(fields), diagnostics=dict(counts)))
    return pd.DataFrame(rows)


def check_audit_logic():
    """Small artificial check for duplicate/conflict accounting and horizon pairing."""
    dates = pd.date_range("2025-01-01", periods=13, freq="5min")
    frame = pd.DataFrame(
        dict(source_file="synthetic", id="a", date=dates, CGM=100.0, provided_split="train")
    )
    frame = pd.concat([frame, frame.iloc[[0]], frame.iloc[[1]].assign(CGM=120)])
    diagnostics, weeks = temporal_audit(frame)
    assert diagnostics.iloc[0].conflicting_glucose_timestamps == 1
    assert diagnostics.iloc[0].duplicate_timestamp_rows == 4
    assert diagnostics.iloc[0].exact_60min_pairs == 1
    assert weeks.empty
    overlap = split_audit({("train", "study"): {"a", "b"}, ("test", "study"): {"b"}})
    assert overlap.iloc[0].shared_subjects == 1
    assert overlap.iloc[0].unique_subjects == 2


if __name__ == "__main__":
    check_audit_logic()
    root = find_root()
    print(parquet_metadata(root)[0].to_string(index=False))
    profile, identities = profile_parquet(root)
    print(split_audit(identities).to_string(index=False))
    print(profile.loc[profile.column.isin(SIGNALS)].to_string(index=False))
