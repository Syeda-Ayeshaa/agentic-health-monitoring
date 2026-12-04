"""Patient-level replay. All features use observations through the scoring time."""

from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/prepared_v2"
OUT = ROOT / "data/forecast_benchmark"


def replay(g):
    g = g.sort_values("time").copy()
    x = g.value.to_numpy()
    if len(x) < 8:
        return g.iloc[:0]
    days = g.time.diff().dt.total_seconds().div(86400).fillna(1).to_numpy()
    center = np.median(x[:7])
    band = max(np.median(abs(x[:7] - center)) * 1.4826, 1e-6)
    g["center"] = center
    g["band"] = band
    g["last"] = x
    g["median"] = g.value.rolling(7).median()
    # Random-walk or local-linear Kalman state, observation variance scaled to one.
    level = trend = x[0]
    slope = 0.0
    variance = v = w = 1.0
    cov = 0.0
    levels = []
    trends = []
    for y, h in zip(x, days):
        prior = variance + 0.03 * h
        gain = prior / (1 + prior)
        level += gain * (y - level)
        variance = gain
        a = v + 2 * h * cov + h * h * w + 0.001 * h**3 / 3
        b = cov + h * w + 0.001 * h * h / 2
        c = w + 0.001 * h
        residual = y - trend - h * slope
        trend += h * slope + a / (1 + a) * residual
        slope += b / (1 + a) * residual
        v, cov, w = a / (1 + a), b / (1 + a), c - b * b / (1 + a)
        levels.append(level)
        trends.append(trend + slope)
    g["level"] = levels
    g["trend"] = trends
    # Two preceding same-side observations and a third at the target.
    sign = np.where(x > center + band, 1, np.where(x < center - band, -1, 0))
    consecutive = days <= (7 if g.signal.iloc[0] == "SpO2" else 1)
    g["prior_pair"] = np.where((sign == np.roll(sign, 1)) & consecutive, sign, 0)
    return g.iloc[7:][lambda a: a.target.notna()].copy()


def evaluate():
    rows = []
    for name in ["human", "tolife", "loop"]:
        raw = pd.read_parquet(DATA / (name + ".parquet"))
        for signal, grp in raw.groupby("signal"):
            d = pd.concat([replay(g) for _, g in grp.groupby("person")], ignore_index=True)
            for test in sorted(d.split.unique()) if name == "tolife" else ["test"]:
                val = "fold" + str((int(test[-1]) + 1) % 5) if name == "tolife" else "validation"
                dev = d[d.split == val]
                t = d[d.split == test]
                assert set(t.person).isdisjoint(dev.person)
                for model in ["last", "median", "level", "trend"]:
                    radius = (dev.target - dev[model]).abs().quantile(0.9)
                    err = (t.target - t[model]).abs()

                    def side(y):
                        return np.where(
                            y > t.center + t.band, 1, np.where(y < t.center - t.band, -1, 0)
                        )

                    true = (side(t.target) == t.prior_pair) & (t.prior_pair != 0)
                    alert = (side(t[model]) == t.prior_pair) & (t.prior_pair != 0)
                    sub = pd.DataFrame(
                        dict(
                            person=t.person,
                            ae=err,
                            covered=err <= radius,
                            width=2 * radius,
                            direction=np.sign(t.target - t.center) == np.sign(t[model] - t.center),
                            tp=true & alert,
                            fp=~true & alert,
                            fn=true & ~alert,
                        )
                    )
                    stats = (
                        sub.groupby("person")
                        .agg(
                            dict(
                                ae="mean",
                                covered="mean",
                                width="mean",
                                direction="mean",
                                tp="sum",
                                fp="sum",
                                fn="sum",
                            )
                        )
                        .reset_index()
                    )
                    rows.append(stats.assign(signal=signal, model=model))
    r = pd.concat(rows)
    r.signal = r.signal.mask(r.signal.str.startswith("CGM"), "hourly_glucose")
    m = r.groupby(["signal", "model"]).agg(
        MAE=("ae", "mean"),
        coverage90=("covered", "mean"),
        width=("width", "mean"),
        direction=("direction", "mean"),
        tp=("tp", "sum"),
        fp=("fp", "sum"),
        fn=("fn", "sum"),
    )
    m["precision"] = m.tp / (m.tp + m.fp)
    m["recall"] = m.tp / (m.tp + m.fn)
    m.to_csv(OUT / "twin_metrics.csv")
    return m
