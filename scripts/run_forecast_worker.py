"""Independent forecast worker. Run with the model runtime from models/forecast."""

import argparse
import asyncio
import json
import subprocess

from app.clients.postgres import create_postgres_engine, create_session_factory
from app.core.asyncio_compat import configure_asyncio_policy
from app.core.logging import configure_logging
from app.services.forecast import process_one
from app.settings import get_settings


class ModelProcess:
    """Keep models loaded in a separate Python environment when needed."""

    def __init__(self, python, device):
        self.command = [python, "-m", "scripts.forecast_runtime", device]
        self.process = None

    def predict(self, signal, history):
        if self.process is None or self.process.poll() is not None:
            self.process = subprocess.Popen(
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                encoding="utf-8",
            )
        self.process.stdin.write(json.dumps([signal, history]) + "\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("Model process exited")
        payload = json.loads(line)
        if "error" in payload:
            raise RuntimeError(payload["error"])
        return payload["result"]

    def close(self):
        if self.process is not None:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--device", default="cpu")
    parser.add_argument(
        "--model-python", help="Python executable for the persistent model subprocess"
    )
    args = parser.parse_args()
    settings = get_settings()
    configure_logging(settings.log_level)
    if not settings.postgres_enabled:
        raise SystemExit("Enable POSTGRES_ENABLED")
    if args.model_python:
        runtime = ModelProcess(args.model_python, args.device)
    else:
        from scripts.forecast_runtime import Runtime

        runtime = Runtime(args.device)
    engine = create_postgres_engine(settings)
    sessions = create_session_factory(engine)
    try:
        while True:
            if not await process_one(sessions, runtime):
                if args.once:
                    return
                await asyncio.sleep(1)
    finally:
        if args.model_python:
            runtime.close()
        await engine.dispose()


if __name__ == "__main__":
    configure_asyncio_policy()
    asyncio.run(main())
