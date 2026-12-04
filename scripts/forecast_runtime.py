"""Model-only runtime for the independent inference worker."""

import hashlib
import json
import logging
import os
import sys
from pathlib import Path

from models.forecast.exported_forecast import Forecast

if extra_path := os.environ.get("FORECAST_MODEL_EXTRA_PATH"):
    sys.path.insert(0, str(Path(extra_path).resolve()))

BUNDLE = Path(__file__).resolve().parents[1] / "models/forecast"
TIMESFM_REVISION = "5a9806b9b291fad9233b5249d88263f1846304d3"


class Runtime:
    def __init__(self, device):
        self.device = device
        self.bundle = Path(os.environ.get("FORECAST_MODEL_BUNDLE", BUNDLE)).resolve()
        self.models = {}
        self.manifest = json.loads((self.bundle / "manifest.json").read_text())
        self.versions = {}

    def predict(self, signal, history):
        outputs = {}
        for role in ("forecast", "persistence"):
            task = f"{signal}/{role}"
            try:
                outputs[role] = self._predict_role(task, history)
            except Exception:
                logging.warning("Forecast model role unavailable")
                outputs[role] = {
                    "status": "unavailable",
                    "reason": "artifact_or_inference_failed",
                    "model": self.manifest.get(task, {}).get("model"),
                }
        return outputs

    def _predict_role(self, task, history):
        spec = self.manifest[task]
        model = spec["model"]
        key = "TimesFM" if model == "TimesFM" else task
        if key not in self.models:
            if model == "TimesFM":
                from huggingface_hub import snapshot_download

                path = self.bundle / spec["file"]
                if not all(
                    (path / name).is_file() for name in ("config.json", "model.safetensors")
                ):
                    try:
                        snapshot_download(
                            "google/timesfm-2.5-200m-transformers",
                            revision=TIMESFM_REVISION,
                            local_dir=path,
                            allow_patterns=["config.json", "model.safetensors"],
                        )
                    except Exception:
                        logging.warning("TimesFM provisioning failed")
                        return {
                            "status": "unavailable",
                            "model": model,
                            "reason": "checkpoint_download_failed",
                        }
            self.models[key] = Forecast(self.bundle, task, device=self.device)
            artifact = self.bundle / spec.get("file", str(BUNDLE / "exported_forecast.py"))
            self.versions[key] = (
                TIMESFM_REVISION
                if model == "TimesFM"
                else hashlib.sha256(artifact.read_bytes()).hexdigest()
            )
        values = self.models[key].predict([history])[0].tolist()
        if not all(float("-inf") < value < float("inf") for value in values):
            raise ValueError("Non-finite forecast")
        return {
            "status": "ready",
            "model": model,
            "version": self.versions[key],
            "values": values,
        }


if __name__ == "__main__":
    runtime = Runtime(sys.argv[1])
    for line in sys.stdin:
        try:
            signal, history = json.loads(line)
            print(json.dumps({"result": runtime.predict(signal, history)}), flush=True)
        except Exception:
            logging.warning("Model runtime failed")
            print(json.dumps({"error": "model_runtime_failed"}), flush=True)
