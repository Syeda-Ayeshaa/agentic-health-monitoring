"""Matched six-task research benchmark using participant-level splits."""

import numpy as np
import pandas as pd
import torch
from torch import nn
from forecast_benchmark import DATA, OUT, partitions


class StateTransformer(nn.Module):
    def __init__(self, channels):
        super().__init__()
        self.decay = nn.Parameter(torch.zeros(channels))
        self.embed = nn.Linear(2 * channels, 16)
        self.position = nn.Parameter(torch.randn(7, 16) * 0.02)
        self.encoder = nn.TransformerEncoderLayer(16, 2, 32, dropout=0.0, batch_first=True)
        self.head = nn.Linear(16, channels)

    def forward(self, x):
        # Stable learned diagonal state transition, followed by attention over past states.
        state = x[:, 0]
        states = [state]
        decay = self.decay.sigmoid()
        for obs in x[:, 1:].unbind(1):
            state = decay * state + (1 - decay) * obs
            states.append(state)
        z = self.embed(torch.cat([x, torch.stack(states, 1)], -1)) + self.position
        return state + self.head(self.encoder(z)[:, -1])


def windows(external=False):
    for source in ["human"] if external else ["human", "tolife", "loop_profiles"]:
        raw = pd.read_parquet(DATA / (source + ".parquet"))
        if external:
            raw = raw[(raw.signal == "Steps") & (raw.split != "test")]
            b = (
                pd.read_parquet(DATA / "barka_phase_days.parquet")
                .query("960 <= step_minutes <= 1440 and steps > 0")
                .copy()
            )
            b = b.rename(columns={"fakeId": "person", "day": "time", "steps": "value"}).sort_values(
                ["person", "time"]
            )
            b = b[~b.duplicated(["person", "time"], keep=False)].copy()
            nxt = b.groupby("person")
            b["target"] = nxt.value.shift(-1).where(
                nxt.time.shift(-1) - b.time == pd.Timedelta(days=1)
            )
            b["person"] = "BarKA/" + b.person.astype(str)
            raw = pd.concat([raw, b.assign(signal="Steps", split="test")], ignore_index=True)
        tasks = [("glucose", raw)] if source == "loop_profiles" else raw.groupby("signal")
        for signal, d in tasks:
            frames = []
            histories = []
            labels = []
            refs = []
            bands = []
            pairs = []
            for person, g in d.groupby("person"):
                tm = "night" if signal == "glucose" else "time"
                g = g.sort_values(tm)
                cols = [f"CGM_{i:02}h" for i in range(6)] if tm == "night" else ["value"]
                x = g[cols].to_numpy("float32")
                if len(x) < 8:
                    continue
                y = g[["next_" + c for c in cols] if tm == "night" else ["target"]].to_numpy(
                    "float32"
                )
                ix = np.flatnonzero(np.isfinite(y).all(1) & (np.arange(len(g)) >= 7))
                if not len(ix):
                    continue
                h = x[ix[:, None] + np.arange(-6, 1)]
                assert np.isfinite(h).all()
                center = np.median(x[:7], axis=0)
                band = np.maximum(1e-6, 1.4826 * np.median(abs(x[:7] - center), axis=0))
                side = np.where(x > center + band, 1, np.where(x < center - band, -1, 0))
                gap = g[tm].diff().dt.total_seconds().to_numpy()[ix] / 86400
                pair = np.where(
                    (side[ix] == side[ix - 1]) & (gap[:, None] <= (7 if signal == "SpO2" else 1)),
                    side[ix],
                    0,
                )
                frames.append(g.iloc[ix][["person", "split", tm]].rename(columns={tm: "time"}))
                histories.append(h)
                labels.append(y[ix])
                refs.append(np.broadcast_to(center, y[ix].shape))
                bands.append(np.broadcast_to(band, y[ix].shape))
                pairs.append(pair)
            yield (
                signal,
                pd.concat(frames, ignore_index=True),
                *[np.concatenate(a) for a in (histories, labels, refs, bands, pairs)],
            )


def run(fm, external=False):
    metrics = []
    for signal, d, x, y, ref, band, pair in windows(external):
        c = x.shape[-1]
        needed = np.flatnonzero(~d.split.eq("train"))
        frozen = np.full_like(y, np.nan)
        with torch.inference_mode():
            for ids in np.array_split(needed, max(1, int(np.ceil(len(needed) / 128)))):
                batch = torch.tensor(x[ids].reshape(len(ids), -1), dtype=fm.dtype, device="cuda")
                frozen[ids] = (
                    fm(past_values=list(batch.unbind()), forecast_context_len=64 if c == 6 else 32)
                    .mean_predictions[:, :c]
                    .float()
                    .cpu()
                    .numpy()
                )
        for train, val, test in partitions(d):
            assert set(d.person[train]).isdisjoint(d.person[val]) and set(
                d.person[test]
            ).isdisjoint(d.person[~test])
            ids = np.flatnonzero(train)
            v = np.flatnonzero(val)
            t = np.flatnonzero(test)
            # Identical seven observation contexts. State evolution is per observation.
            level = x[:, 0].copy()
            trend = level.copy()
            slope = np.zeros_like(level)
            p = vv = w = 1.0
            cov = 0.0
            for obs in x[:, 1:].transpose(1, 0, 2):
                p += 0.03
                gain = p / (1 + p)
                level += gain * (obs - level)
                p = gain
                a = vv + 2 * cov + w + 0.001 / 3
                b = cov + w + 0.0005
                err = obs - trend - slope
                trend += slope + a / (1 + a) * err
                slope += b / (1 + a) * err
                vv, cov, w = a / (1 + a), b / (1 + a), w + 0.001 - b * b / (1 + a)
            preds = dict(
                last=x[:, -1],
                median=np.median(x, axis=1),
                kalman=level,
                trend=trend + slope,
                TimesFM=frozen,
            )
            mean = x[ids].mean()
            std = max(1e-5, x[ids].std())
            X = torch.tensor((x - mean) / std, device="cuda")
            Y = torch.tensor((y - mean) / std, device="cuda")
            for name in ["TCN", "StateTransformer"]:
                torch.manual_seed(21)
                net = (
                    StateTransformer(c)
                    if name == "StateTransformer"
                    else nn.Sequential(
                        nn.Conv1d(c, 16, 2),
                        nn.ReLU(),
                        nn.Conv1d(16, 16, 2, dilation=2),
                        nn.ReLU(),
                        nn.Flatten(),
                        nn.Linear(64, c),
                    )
                ).cuda()
                inputs = X if name == "StateTransformer" else X.transpose(1, 2)
                opt = torch.optim.AdamW(net.parameters(), lr=0.002)
                best = np.inf
                for epoch in range(4):
                    net.train()
                    for batch in torch.tensor(ids, device="cuda")[
                        torch.randperm(len(ids), device="cuda")
                    ].split(512):
                        opt.zero_grad()
                        loss = (net(inputs[batch]) - Y[batch]).abs().mean()
                        loss.backward()
                        opt.step()
                    net.eval()
                    with torch.no_grad():
                        vp = (
                            torch.cat(
                                [net(inputs[k]) for k in np.array_split(v, 1 + len(v) // 512)]
                            )
                            .cpu()
                            .numpy()
                            * std
                            + mean
                        )
                        score = (
                            pd.Series(abs(vp - y[v]).mean(1))
                            .groupby(d.person.iloc[v].to_numpy())
                            .mean()
                            .mean()
                        )
                        if score < best:
                            best = score
                            preds[name] = np.full_like(y, np.nan)
                            preds[name][v] = vp
                            preds[name][t] = (
                                torch.cat(
                                    [net(inputs[k]) for k in np.array_split(t, 1 + len(t) // 512)]
                                )
                                .cpu()
                                .numpy()
                                * std
                                + mean
                            )
            for name, pred in preds.items():
                assert np.isfinite(pred[np.r_[v, t]]).all()
                radius = np.quantile(abs(pred[v] - y[v]), 0.9, axis=0)
                for stage, k in [("validation", v), ("test", t)]:
                    err = pred[k] - y[k]
                    delta = y[k] - x[k, -1]
                    changed = delta != 0
                    side = lambda z: np.where(
                        z > ref[k] + band[k], 1, np.where(z < ref[k] - band[k], -1, 0)
                    )
                    event = (side(y[k]) == pair[k]) & (pair[k] != 0)
                    alert = (side(pred[k]) == pair[k]) & (pair[k] != 0)
                    person = d.person.iloc[k].to_numpy()

                    def macro(z):
                        return pd.Series(z.mean(1)).groupby(person).mean().mean()

                    metrics.append(
                        dict(
                            signal=signal,
                            model=name,
                            stage=stage,
                            fold=d.split.iloc[t[0]],
                            n=len(k),
                            people=len(set(person)),
                            MAE=macro(abs(err)),
                            RMSE=np.sqrt((err**2).mean()),
                            coverage=macro(abs(err) <= radius),
                            width=2 * radius.mean(),
                            direction=(np.sign(pred[k] - x[k, -1]) == np.sign(delta))[
                                changed
                            ].mean(),
                            tp=(event & alert).sum(),
                            fp=(~event & alert).sum(),
                            fn=(event & ~alert).sum(),
                        )
                    )
        pd.DataFrame(metrics).to_csv(
            OUT / ("external_steps.csv" if external else "matched_all_folds.csv"), index=False
        )
        print(signal, len(d), flush=True)
    return pd.DataFrame(metrics)


def summarize(folds):
    """Combine patient averages across disjoint test folds and pool window counts."""
    from forecast_benchmark import ROOT

    records = []
    for (stage, signal, model), g in folds.groupby(["stage", "signal", "model"]):
        row = dict(stage=stage, signal=signal, model=model)
        for key in ["MAE", "coverage"]:
            row[key] = np.average(g[key], weights=g.people)
        row["RMSE"] = np.sqrt(np.average(g.RMSE**2, weights=g.n))
        for key in ["width", "direction"]:
            row[key] = np.average(g[key], weights=g.n)
        tp, fp, fn = g[["tp", "fp", "fn"]].sum()
        row["precision"] = tp / max(1, tp + fp)
        row["recall"] = tp / max(1, tp + fn)
        row["F1"] = 2 * tp / max(1, 2 * tp + fp + fn)
        records.append(row)
    m = pd.DataFrame(records)
    m.to_csv(OUT / "matched_all_metrics.csv", index=False)
    val = m[m.stage == "validation"]
    test = m[m.stage == "test"]
    lines = [
        "# Matched model comparison",
        "",
        "Primary selection criterion: lowest validation participant-average MAE for forecasting. For monitoring, compare validation persistence F1 (equal weight on precision and recall). Confirmatory evaluation requires new participants since these held-out cohorts informed earlier project decisions.",
        "",
    ]
    for metric, fn in [("MAE", "idxmin"), ("F1", "idxmax")]:
        win = val.loc[
            getattr(val.groupby("signal")[metric], fn)(), ["signal", "model", metric]
        ].merge(
            test[["signal", "model", metric]],
            on=["signal", "model"],
            suffixes=("_validation", "_test"),
        )
        lines += [
            "## Validation choices by " + metric,
            "",
            "~~~",
            win.round(3).to_string(index=False),
            "~~~",
            "",
        ]
    lines += [
        "## Protocol",
        "",
        "All seven candidates use seven past observations, with six hourly values per observation for glucose. TimesFM 2.5 is frozen. The custom hybrid learns a stable diagonal state-space recurrence and feeds its past states and observations into a two-head Transformer encoder. Its residual head predicts the next observation or six-hour profile. TCN and hybrid are fitted only on training participants; epoch selection uses validation participant MAE. Predictions use measurement order; actual gaps affect eligibility but are absent from model inputs. In particular SpO2 is a session-index forecast. Compare elapsed-time monitoring separately.",
        "",
        "TOLIFE uses rotating patient folds. Interval radii use validation residuals per output channel at the 90th percentile; evaluate coverage on test. Direction compares predicted and actual movement from the last observation on changed targets. The persistence proxy is a third observation beyond the same side of a frozen personal band after two successive departures. It counts overlapping windows, not clinical events. A latest-reading forecast mechanically achieves full recall for this proxy.",
        "",
        "## Held-out results",
        "",
        "~~~",
        test.drop(columns="stage").round(3).to_string(index=False),
        "~~~",
    ]
    (ROOT / "docs/matched_model_results.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    return test
