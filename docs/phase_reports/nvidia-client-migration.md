# NVIDIA client migration verification

> Historical verification evidence for the dated scope below. Current status, remaining work,
> and phase numbering are maintained only in [the project tracker](../tracker.md).

Date: 2026-11-28 (Asia/Calcutta). Scope: explicitly authorized provider/client migration, not completion of a business-development phase.

## Changes

- Replaced ChatOpenAI with shared LangChain `ChatNVIDIA` in `app/clients/llm.py` and the lifespan client container.
- NVIDIA endpoint: `https://integrate.api.nvidia.com/v1`; model: `mistralai/mistral-large-4-1t-a52b`.
- Kept the user's existing `OPENAI_API_KEY` setting as the NVIDIA credential. No secret value was printed or copied into tracked files. Updated only the model selection in local `.env`; the key was preserved.
- Defaults: temperature 0.5, top-p 1, maximum completion tokens 4096, frequency/presence penalties 0, reasoning effort high, request timeout 90 seconds. Constructor model kwargs carry the extra options into direct calls and agent calls.
- Registered the published hosted endpoint/capabilities through the integration's public registration API because version 1.5.0's bundled model catalog lacks this model. This prevents constructor-time network discovery.
- Added `create_project_agent` using LangChain `create_agent` with the shared model, supplied tools/prompts, and optional LangGraph checkpointer. No clinical role/workflow implementation was added.
- Installed `langchain-nvidia-ai-endpoints==1.5.0`; removed unused `langchain-openai` and `openai` packages; updated dependency declarations/version snapshot.
- Added an explicit `python -m scripts.check_llm` developer check. It makes synthetic hosted requests only when run, and prints no reasoning or provider error body. API startup makes no model request.

References: [NVIDIA model](https://build.nvidia.com/mistralai/mistral-large-4-1t-a52b), [ChatNVIDIA integration](https://docs.langchain.com/oss/python/integrations/chat/nvidia_ai_endpoints), [model registration reference](https://reference.langchain.com/python/langchain-nvidia-ai-endpoints/_statics/register_model).

## Automated and environment verification

Run from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
# 8 passed in 15.44s (final run after obsolete-package removal)

.\.venv\Scripts\python.exe -m ruff check .
# All checks passed!

.\.venv\Scripts\python.exe -m pip check
# No broken requirements found.
```

Coverage: existing health/docs/readiness/metrics/error-contract regression checks; configured NVIDIA startup; offline model initialization with network guarded; default generation payload and image-message preservation; a LangChain graph executing a tool and returning its response through the same model instance; missing model configuration returns a 503 application error.

The first migration test run failed because the integration tried `/v1/models` discovery for the unknown-to-package ID. Local endpoint registration fixed this; the guarded offline-construction test and final regression suite pass. This failure is recorded rather than omitted from the migration history.

## Live provider and agent verification

```powershell
.\.venv\Scripts\python.exe -m scripts.check_llm
```

Initial sandbox attempt failed with `ClientConnectorError`. After approved network escalation, the same script returned exit code 0:

```json
{"stage": "model_request", "status": "passed", "model": "mistralai/mistral-large-4-1t-a52b"}
{"stage": "langchain_tool_agent", "status": "passed", "tool_calls": 1, "elapsed_seconds": 6.61}
```

The direct request required the synthetic `NVIDIA_CONNECTION_OK` marker. The agent invoked the harmless local `connection_probe` function exactly once, received `NVIDIA_TOOL_OK`, and included that marker in its final response. This verifies actual hosted completion plus the tool-call/result loop, not merely successful client construction. Database flags are disabled only in the script's in-memory settings copy so it checks the LLM independently.

No application server was started. Existing HTTP routes are covered by TestClient regression tests, not a new live application-server acceptance run. No image/prescription, structured-output extraction, patient data, clinical action, database workflow, persistent checkpoint, or quantitative forecasting model was tested. The image-message fixture checks payload preservation only. All business-development phases remain NOT_STARTED.

Status: **VERIFIED for the scoped NVIDIA text connection and LangChain tool-agent integration.**
