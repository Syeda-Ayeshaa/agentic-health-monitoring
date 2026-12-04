"""Rank-eight adaptation of the existing TimesFM point forecast head."""

import numpy as np
import pandas as pd
import torch
from torch import nn
from forecast_benchmark import OUT, partitions
from matched_models import windows, summarize


class Adapter(nn.Module):
    def __init__(self, base):
        super().__init__()
        self.base = base
        self.down = nn.Linear(base.in_features, 8, bias=False, device=base.weight.device)
        self.up = nn.Linear(8, base.out_features, bias=False, device=base.weight.device)
        nn.init.zeros_(self.up.weight)

    def forward(self, x):
        return self.base(x) + self.up(self.down(x.float())).to(x.dtype)


def experiment(model, external=False):
    root = OUT / "adapters"
    root.mkdir(exist_ok=True)
    rows = []
    model.requires_grad_(False).eval()
    head = model.output_projection_point
    base = head.output_layer
    try:
        for name, d, x, y, ref, band, pair in windows(external):
            channels = y.shape[1]

            def predict(ix):
                b = torch.tensor(x[ix].reshape(len(ix), -1), device="cuda", dtype=model.dtype)
                return (
                    model(
                        past_values=list(b.unbind()),
                        forecast_context_len=64 if channels == 6 else 32,
                    )
                    .mean_predictions[:, :channels]
                    .float()
                )

            for train, val, test in partitions(d):
                ids = np.flatnonzero(train)
                v = np.flatnonzero(val)
                t = np.flatnonzero(test)
                assert set(d.person[train]).isdisjoint(d.person[~train])
                assert set(d.person[val]).isdisjoint(d.person[test])
                fold = d.split.iloc[t[0]]
                path = root / f"{name}_{fold}.pt"
                torch.manual_seed(40)
                rng = np.random.default_rng(40)
                a = Adapter(base)
                head.output_layer = a
                if external:
                    a.load_state_dict(torch.load(path, weights_only=True), strict=False)
                else:
                    optimizer = torch.optim.AdamW(
                        [*a.down.parameters(), *a.up.parameters()], lr=0.001
                    )
                    scale = max(y[ids].std(), 1e-5)
                    # Fixed budget, one pass or 8192 distinct training windows, whichever is smaller.
                    sample = rng.permutation(ids)[:8192]
                    for batch in np.array_split(sample, max(1, int(np.ceil(len(sample) / 64)))):
                        optimizer.zero_grad()
                        loss = (
                            predict(batch) - torch.tensor(y[batch], device="cuda")
                        ).abs().mean() / scale
                        loss.backward()
                        torch.nn.utils.clip_grad_norm_(
                            [*a.down.parameters(), *a.up.parameters()], 1.0, error_if_nonfinite=True
                        )
                        optimizer.step()
                    assert a.up.weight.abs().sum() > 0
                    torch.save(
                        {
                            k: p.cpu()
                            for k, p in a.state_dict().items()
                            if not k.startswith("base.")
                        },
                        path,
                    )
                with torch.no_grad():
                    radius = None
                    for stage, ix in [("validation", v), ("test", t)]:
                        p = (
                            torch.cat([predict(k) for k in np.array_split(ix, 1 + len(ix) // 128)])
                            .cpu()
                            .numpy()
                        )
                        err = p - y[ix]
                        assert np.isfinite(err).all()
                        if radius is None:
                            radius = np.quantile(abs(err), 0.9, axis=0)
                        side = lambda z: np.where(
                            z > ref[ix] + band[ix], 1, np.where(z < ref[ix] - band[ix], -1, 0)
                        )
                        event = (pair[ix] != 0) & (side(y[ix]) == pair[ix])
                        alarm = (pair[ix] != 0) & (side(p) == pair[ix])
                        macro = lambda z: (
                            pd.Series(z.mean(1)).groupby(d.person.iloc[ix].to_numpy()).mean().mean()
                        )
                        delta = y[ix] - x[ix, -1]
                        changed = delta != 0
                        rows.append(
                            dict(
                                signal=name,
                                stage=stage,
                                model="TimesFM_LoRA",
                                fold=fold,
                                n=len(ix),
                                people=d.person.iloc[ix].nunique(),
                                MAE=macro(abs(err)),
                                coverage=macro(abs(err) <= radius),
                                RMSE=np.sqrt((err**2).mean()),
                                width=2 * radius.mean(),
                                direction=(np.sign(p - x[ix, -1]) == np.sign(delta))[
                                    changed
                                ].mean(),
                                tp=(event & alarm).sum(),
                                fp=(~event & alarm).sum(),
                                fn=(event & ~alarm).sum(),
                            )
                        )
                head.output_layer = base
            pd.DataFrame(rows).to_csv(
                OUT / ("tuned_external.csv" if external else "tuned_folds.csv"), index=False
            )
            print(name, flush=True)
    finally:
        head.output_layer = base
    return pd.DataFrame(rows)


def report():
    from forecast_benchmark import ROOT
    from pathlib import Path

    old = pd.read_csv(OUT / "matched_all_metrics.csv")
    tuned = pd.read_csv(OUT / "tuned_folds.csv")
    frozen = pd.read_csv(OUT / "matched_all_folds.csv").query("model=='TimesFM'")
    keys = ["signal", "stage", "fold"]
    pd.testing.assert_frame_equal(
        frozen.set_index(keys)[["n", "people"]].sort_index(),
        tuned.set_index(keys)[["n", "people"]].sort_index(),
    )
    rows = []
    for (signal, stage), g in tuned.groupby(["signal", "stage"]):
        tp, fp, fn = g[["tp", "fp", "fn"]].sum()
        rows.append(
            dict(
                signal=signal,
                stage=stage,
                model="TimesFM_LoRA",
                MAE=np.average(g.MAE, weights=g.people),
                coverage=np.average(g.coverage, weights=g.people),
                RMSE=np.sqrt(np.average(g.RMSE**2, weights=g.n)),
                F1=2 * tp / max(1, 2 * tp + fp + fn),
            )
        )
    all_scores = pd.concat([old, pd.DataFrame(rows)], ignore_index=True)
    all_scores.to_csv(OUT / "final_model_comparison.csv", index=False)
    val = all_scores.query("stage=='validation'")
    test = all_scores.query("stage=='test'")
    table = test[test.model.isin(["TimesFM", "TimesFM_LoRA"])].pivot(
        index="signal", columns="model", values=["MAE", "F1"]
    )
    lines = [
        "# Final research model selection",
        "",
        "Rank-eight LoRA adapted the point projection in TimesFM 2.5 separately for each task and TOLIFE fold. The backbone was frozen. Each fit used one random pass over up to 8,192 training windows (seed 40), batches up to 64, AdamW 0.001 and absolute error. This is a bounded head-tuning experiment. Forecast ranking uses validation participant-average MAE. Monitoring ranking uses validation persistence F1 on overlapping measurement-defined windows. Previous experiments already inspected these internal holdouts.",
        "",
        "## Frozen and adapted TimesFM on held-out participants",
        "",
        "~~~",
        table.round(3).to_string(),
        "~~~",
    ]
    for key, op in [("MAE", "idxmin"), ("F1", "idxmax")]:
        choice = val.loc[getattr(val.groupby("signal")[key], op)(), ["signal", "model", key]].merge(
            test[["signal", "model", key]],
            on=["signal", "model"],
            suffixes=("_validation", "_test"),
        )
        lines.extend(
            [
                "",
                "## Validation selection by " + key,
                "",
                "~~~",
                choice.round(3).to_string(index=False),
                "~~~",
            ]
        )
    ext = pd.concat(
        [pd.read_csv(OUT / "external_steps.csv"), pd.read_csv(OUT / "tuned_external.csv")]
    ).query("stage=='test'")[["model", "people", "n", "MAE", "coverage"]]
    lines += [
        "",
        "## External rehabilitation steps",
        "",
        "~~~",
        ext.round(3).to_string(index=False),
        "~~~",
        "",
        "Adapters and full comparison CSV live under data/forecast_benchmark. For TOLIFE the five adapters are research fold fits. The SpO2 target is session-indexed. Forecast selection is distinct from tracking a personal baseline, and persistence is not a clinical endpoint.",
    ]
    (ROOT / "docs/final_model_selection.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    print("\n".join(lines))
