import asyncio
from unittest.mock import patch

import httpx
import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from langchain_nvidia_ai_endpoints import ChatNVIDIA

from app.clients.container import Clients
from app.clients.llm import create_llm
from app.core.errors import AppError
from app.services.agents.factory import create_project_agent
from app.settings import Settings


def test_nvidia_client_initializes_offline_and_preserves_request_options():
    settings = Settings(_env_file=None, openai_api_key="nvapi-test-only")
    # Guard transport creation too: model discovery must not require network access.
    with patch("requests.Session.request", side_effect=AssertionError("Unexpected network")):
        model = create_llm(settings)
    assert isinstance(model, ChatNVIDIA)
    payload = model._get_payload(
        [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Describe the shapes."},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,fixture"}},
                ],
            }
        ],
        stop=None,
    )
    assert payload["model"] == "mistralai/mistral-large-4-1t-a52b"
    assert payload["temperature"] == 0.5
    assert payload["top_p"] == 1
    assert payload["max_tokens"] == 4096
    assert payload["reasoning_effort"] == "high"
    assert payload["frequency_penalty"] == payload["presence_penalty"] == 0
    assert payload["messages"][0]["content"][1]["type"] == "image_url"
    assert "nvapi-test-only" not in str(payload)


@pytest.mark.asyncio
async def test_langchain_agent_executes_tools_using_shared_nvidia_model():
    model = create_llm(Settings(_env_file=None, openai_api_key="nvapi-test-only"))
    called = []

    @tool
    def probe() -> str:
        """Return a harmless marker."""
        called.append(True)
        return "probe-ok"

    responses = [
        AIMessage(content="", tool_calls=[{"name": "probe", "args": {}, "id": "probe-1"}]),
        AIMessage(content="probe-ok"),
    ]

    async def generate(self, messages, **kwargs):
        assert self is model
        return ChatResult(generations=[ChatGeneration(message=responses.pop(0))])

    async with httpx.AsyncClient() as http:
        agent = create_project_agent(Clients(http=http, llm=model), tools=[probe])
        with patch.object(ChatNVIDIA, "_agenerate", generate):
            result = await asyncio.wait_for(
                agent.ainvoke({"messages": [{"role": "user", "content": "Run probe."}]}), timeout=10
            )
    assert called == [True]
    assert result["messages"][-1].content == "probe-ok"
    assert any(message.type == "tool" for message in result["messages"])


@pytest.mark.asyncio
async def test_agent_requires_configured_model():
    async with httpx.AsyncClient() as http:
        with pytest.raises(AppError) as exc:
            create_project_agent(Clients(http=http))
    assert exc.value.status_code == 503
    assert exc.value.code == "CONFIGURATION_ERROR"
