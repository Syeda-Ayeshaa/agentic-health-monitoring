"""Local socket acceptance against the rerunnable fictional playground seed."""

import os
import subprocess
import sys
import time

import httpx


def main():
    env = {**os.environ, "DISABLE_SQLALCHEMY_CEXT": "1", "HF_HUB_OFFLINE": "1"}
    for restart in range(2):
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8765",
                "--loop",
                "app.core.asyncio_compat:create_selector_event_loop",
            ],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            with httpx.Client(base_url="http://127.0.0.1:8765", timeout=60) as client:
                for attempt in range(100):
                    if server.poll() is not None:
                        raise RuntimeError("Acceptance API stopped during startup")
                    try:
                        ready = client.get("/api/v1/health/ready")
                        if ready.status_code == 200:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(0.2)
                else:
                    raise RuntimeError("Readiness timeout")
                result = client.post(
                    "/api/v1/clinician/search",
                    json={
                        "query": "phase8-playground-1",
                        "observation_filter": {
                            "observation_type": "glucose",
                            "unit": "mg/dL",
                            "minimum": 130,
                            "maximum": 155,
                        },
                        "occurred_from": "2026-12-01T00:00:00Z",
                        "as_of": "2026-12-02T00:00:00Z",
                    },
                )
                assert result.status_code == 200, result.text
                candidates = result.json()["candidates"]
                assert len(candidates) == 1, result.text
                episode = candidates[0]["episode_id"]
                prefix = f"/api/v1/episodes/{episode}"
                pack = client.get(prefix + "/evidence-pack")
                brief = client.get(prefix + "/pre-visit-brief")
                answer = client.post(prefix + "/questions", json={"question": "glucose"})
                assert pack.status_code == brief.status_code == answer.status_code == 200
                assert len(pack.json()["sources"]) == 6
                assert answer.json()["citations"]
                print(
                    {
                        "api_start": restart + 1,
                        "search_matches": len(candidates),
                        "sources": len(pack.json()["sources"]),
                        "cited_answer": True,
                    },
                    flush=True,
                )
        finally:
            server.terminate()
            server.wait(timeout=15)


if __name__ == "__main__":
    main()
