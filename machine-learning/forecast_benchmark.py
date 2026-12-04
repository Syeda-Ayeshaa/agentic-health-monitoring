from pathlib import Path
import numpy as np
import pandas as pd
import torch
from torch import nn

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/prepared_v2"
OUT = ROOT / "data/forecast_benchmark"
OUT.mkdir(exist_ok=True)


def datasets():
    for file in ["human", "tolife", "loop"]:
        d = pd.read_parquet(DATA / (file + ".parquet"))
        for signal, df in d.groupby("signal"):
            parts = []
            for _, g in df.sort_values("time").groupby("person"):
                g = g.copy()
                for lag in range(7):
                    g[f"x{lag}"] = g.value.shift(6 - lag)
                    g[f"t{lag}"] = (g.time.shift(6 - lag) - g.time).dt.total_seconds() / 86400
                parts.append(g[g.target.notna()])
            yield signal, pd.concat(parts, ignore_index=True)


def partitions(d):
    if d.split.iloc[0].startswith("fold"):
        for i in range(5):
            test = d.split.eq(f"fold{i}")
            val = d.split.eq(f"fold{(i + 1) % 5}")
            yield ~test & ~val, val, test
    else:
        yield tuple(d.split.eq(s) for s in ["train", "validation", "test"])


def result(d, pred, model):
    r = d[["signal", "person", "time", "target_time", "target", "split"]].copy()
    r["prediction"] = pred
    r["model"] = model
    assert np.isfinite(pred).all()
    return r


def metrics(r):
    error = r.prediction - r.target
    df = r.assign(ae=error.abs(), se=error**2)
    keys = ["signal", "model"]
    m = df.groupby(keys).agg(
        windows=("ae", "size"), people=("person", "nunique"), MAE=("ae", "mean"), MSE=("se", "mean")
    )
    m["RMSE"] = np.sqrt(m.pop("MSE"))
    m["patient_MAE"] = df.groupby(keys + ["person"]).ae.mean().groupby(keys).mean()
    return m


def custom(signal, d):
    x = d[[f"x{i}" for i in range(7)]].to_numpy(dtype="float32")
    t = d[[f"t{i}" for i in range(7)]].to_numpy(dtype="float32")
    y = d.target.to_numpy(dtype="float32")
    outputs = []
    trials = []
    for train, val, test in partitions(d):
        baseline = np.median(x, axis=1)
        candidates = {"median": baseline, "last": x[:, -1]}
        if signal == "Steps":
            # Calendar weekdays of the future scheduled day are known at forecast time.
            same = (np.rint(t).astype(int) - 1) % 7 == 0
            candidates["weekday_median"] = np.array(
                [np.median(v[m]) if m.any() else b for v, m, b in zip(x, same, baseline)]
            )
        for q in [0.01, 0.1, 1.0]:
            # Random-walk state-space filter, unit measurement variance.
            level = x[:, 0].copy()
            variance = np.ones(len(d))
            for i in range(1, 7):
                prior = variance + q * (t[:, i] - t[:, i - 1])
                gain = prior / (prior + 1)
                level = level + gain * (x[:, i] - level)
                variance = 1 - gain
            candidates[f"local_level_q{q}"] = level
        if signal.startswith("CGM"):
            scale = max(x[train].std(), 1e-6)
            mean = x[train].mean()
            a = torch.tensor(np.stack([(x - mean) / scale, np.log1p(-t)], axis=1), device="cuda")
            b = torch.tensor((y - mean) / scale, device="cuda")
            idx = torch.tensor(np.flatnonzero(train), device="cuda")
            for depth, width in [(1, 8), (2, 16)]:
                torch.manual_seed(21)
                layers = []
                for j in range(depth):
                    layers.extend(
                        [nn.Conv1d(2 if j == 0 else width, width, 2, dilation=2**j), nn.ReLU()]
                    )
                net = nn.Sequential(
                    *layers, nn.Flatten(), nn.Linear(width * (7 - (2**depth - 1)), 1)
                ).cuda()
                opt = torch.optim.AdamW(net.parameters(), lr=0.002)
                for epoch in range(5):
                    for batch in idx[torch.randperm(len(idx), device="cuda")].split(1024):
                        opt.zero_grad()
                        loss = (net(a[batch]).flatten() - b[batch]).abs().mean()
                        loss.backward()
                        opt.step()
                with torch.no_grad():
                    candidates[f"TCN_{depth}x{width}"] = (
                        torch.cat([net(v).flatten() for v in a.split(2048)]).cpu().numpy() * scale
                        + mean
                    )
        scores = {}
        for name, p in candidates.items():
            scores[name] = metrics(result(d[val], p[val], name)).patient_MAE.iloc[0]
            trials.append(
                dict(
                    signal=signal,
                    model=name,
                    validation_patient_MAE=scores[name],
                    test_group=d[test].split.iloc[0],
                )
            )
        best = min(scores, key=scores.get)
        for name in dict.fromkeys(["median", "last", best]):
            outputs.append(result(d[test], candidates[name][test], name))
        outputs.append(result(d[test], candidates[best][test], "validation_selected"))
    return pd.concat(outputs), pd.DataFrame(trials)


def joint_glucose():
    """Convolve over prior nights with the six hourly values as channels."""
    d = pd.read_parquet(DATA / "loop_profiles.parquet").sort_values(["person", "night"])
    cols = [f"CGM_{i:02}h" for i in range(6)]
    g = d.groupby("person")
    history = np.stack([g[cols].shift(i).to_numpy("float32") for i in reversed(range(7))], axis=-1)
    valid = d.next_CGM_00h.notna()
    x = torch.as_tensor(history[valid], device="cuda")
    d = d[valid].copy()
    y = torch.tensor(d[["next_" + c for c in cols]].to_numpy("float32"), device="cuda")
    train, val, test = (np.flatnonzero(d.split == s) for s in ["train", "validation", "test"])
    mean = x[train].mean()
    scale = x[train].std()
    x = (x - mean) / scale
    scores = []
    best = np.inf
    for depth, width in [(1, 8), (2, 16)]:
        torch.manual_seed(21)
        modules = []
        for j in range(depth):
            modules.extend([nn.Conv1d(6 if j == 0 else width, width, 2, dilation=2**j), nn.ReLU()])
        modules.extend([nn.Flatten(), nn.Linear(width * (8 - 2**depth), 6)])
        net = nn.Sequential(*modules).cuda()
        opt = torch.optim.AdamW(net.parameters(), lr=0.002)
        for _ in range(5):
            for ix in torch.tensor(train, device="cuda")[
                torch.randperm(len(train), device="cuda")
            ].split(1024):
                opt.zero_grad()
                loss = (net(x[ix]) * scale + mean - y[ix]).abs().mean()
                loss.backward()
                opt.step()
        with torch.no_grad():
            pred = torch.cat([net(v) for v in x[val].split(2048)]) * scale + mean
            score = (
                pd.Series((pred - y[val]).abs().mean(1).cpu().numpy())
                .groupby(d.iloc[val].person.to_numpy())
                .mean()
                .mean()
            )
        scores.append((depth, width, sum(p.numel() for p in net.parameters()), score))
        if score < best:
            best = score
            with torch.no_grad():
                winner = (
                    (torch.cat([net(v) for v in x[test].split(2048)]) * scale + mean).cpu().numpy()
                )
    rows = []
    for i, col in enumerate(cols):
        sub = d.iloc[test].assign(
            signal=col,
            time=lambda a: a.night + pd.Timedelta(hours=i),
            target_time=lambda a: a.target_night + pd.Timedelta(hours=i),
            target=lambda a: a["next_" + col],
        )
        rows.append(result(sub, winner[:, i], "joint_TCN"))
    return pd.concat(rows), pd.DataFrame(
        scores, columns=["layers", "channels", "parameters", "validation_patient_MAE"]
    )


def linear_trend(d):
    """Elapsed-time Kalman level and slope with integrated process noise."""
    x = d[[f"x{i}" for i in range(7)]].to_numpy()
    t = d[[f"t{i}" for i in range(7)]].to_numpy()
    dt = np.diff(t, axis=1)
    horizon = np.median(dt, axis=1) if d.signal.iloc[0] == "SpO2" else 1.0
    preds = {}
    for q in [0.001, 0.03, 0.3]:
        level = x[:, 0].copy()
        slope = np.zeros(len(d))
        v = 1.0
        cov = 0.0
        w = 0.1
        for j, h in enumerate(dt.T):
            level = level + h * slope
            a = v + 2 * h * cov + h * h * w + q * h**3 / 3
            b = cov + h * w + q * h * h / 2
            c = w + q * h
            delta = x[:, j + 1] - level
            level += a / (1 + a) * delta
            slope += b / (1 + a) * delta
            v, cov, w = a / (1 + a), b / (1 + a), c - b * b / (1 + a)
        preds[q] = level + slope * horizon
    rows = []
    trials = []
    for _, val, test in partitions(d):
        scores = {
            q: pd.Series(np.abs(p[val] - d.target[val].to_numpy()))
            .groupby(d.person[val].to_numpy())
            .mean()
            .mean()
            for q, p in preds.items()
        }
        q = min(scores, key=scores.get)
        trials.extend((d.signal.iloc[0], d.split[test].iloc[0], k, v) for k, v in scores.items())
        rows.append(result(d[test], preds[q][test], "linear_trend"))
    return pd.concat(rows), trials
