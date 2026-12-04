"""Load exported research forecasts. Input order is oldest to newest."""
import json
from pathlib import Path

import numpy as np
import torch


class Forecast:
    def __init__(self, directory, task, device="cpu"):
        root = Path(directory)
        self.spec = json.loads((root / "manifest.json").read_text())[task]
        self.device = device
        kind = self.spec["model"]
        if kind in {"TCN", "StateTransformer"}:
            self.net = torch.jit.load(str(root / self.spec["file"]), map_location=device).eval()
        elif kind == "TimesFM":
            from transformers import TimesFm2_5ModelForPrediction
            dtype = torch.float16 if str(device).startswith("cuda") else torch.float32
            self.net = TimesFm2_5ModelForPrediction.from_pretrained(
                str(root / self.spec["file"]), local_files_only=True, dtype=dtype
            ).to(device).eval()
        elif kind not in {"last", "kalman"}:
            raise ValueError(f"Unknown model {kind}")

    @torch.inference_mode()
    def predict(self, history):
        """Batch of seven observations per person, with one or six channels."""
        x = np.asarray(history, dtype=np.float32)
        if x.ndim != 3 or list(x.shape[1:]) != self.spec["shape"] or not np.isfinite(x).all() or not len(x):
            raise ValueError(f"Expected finite, nonempty [batch, {self.spec['shape']}] input")
        kind = self.spec["model"]
        if kind == "last":
            return x[:, -1].copy()
        if kind == "kalman":
            level = x[:, 0].copy()
            variance = 1.0
            for observation in x[:, 1:].transpose(1, 0, 2):
                prior = variance + 0.03
                variance = prior / (1 + prior)
                level += variance * (observation - level)
            return level
        outputs = []
        for batch in torch.as_tensor(x).split(128):
            batch = batch.to(self.device)
            if kind == "TimesFM":
                out = self.net(past_values=list(batch.flatten(1).to(self.net.dtype).unbind()),
                               forecast_context_len=32).mean_predictions[:, :1]
            else:
                out = self.net(batch)
            outputs.append(out.float().cpu().numpy())
        return np.concatenate(outputs)


def persistence(forecast, center, band, prior_pair):
    """Frozen personal reference and preceding same-side pair, per matched_models.windows."""
    side = np.where(forecast > center + band, 1, np.where(forecast < center - band, -1, 0))
    return (side == prior_pair) & (prior_pair != 0)


def heart_rate_levels(values, elapsed_days):
    """Personal Kalman display level after each observed heart-rate summary."""
    values = np.asarray(values, dtype=float)
    gaps = np.asarray(elapsed_days, dtype=float)
    if (values.ndim != 1 or not len(values) or gaps.shape != values.shape
            or not np.isfinite(values).all() or not np.isfinite(gaps).all()
            or (gaps < 0).any() or gaps[0] != 1):
        raise ValueError("Pass one person's ordered readings and gaps in days, starting with 1.")
    level, variance = values[0], 1.0
    levels = np.empty_like(values)
    for i, (reading, gap) in enumerate(zip(values, gaps)):
        prior = variance + 0.03 * gap
        variance = prior / (1 + prior)
        level += variance * (reading - level)
        levels[i] = level
    return levels
