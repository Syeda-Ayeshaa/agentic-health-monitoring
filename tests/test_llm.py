import asyncio
from unittest.mock import patch

import httpx
import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI

from app.clients.container import Clients
from app.clients.llm import create_llm
from app.core.errors import AppError
from app.services.agents.factory import create_project_agent
from app.settings import Settings


def test_gemini_client_initializes_offline_with_selected_model():
    settings = Settings(_env_file=None, gemini_api_key="test-gemini-key")
    with patch("httpx.Client.request", side_effect=AssertionError("Unexpected network")):
        model = create_llm(settings)
    assert isinstance(model, ChatGoogleGenerativeAI)
    assert model.model == "gemini-3.5-flash-lite"
    assert model.temperature is None
    assert model.top_p is None
    assert model.max_output_tokens == 4096


@pytest.mark.asyncio
async def test_langchain_agent_executes_tools_using_shared_gemini_model():
    model = create_llm(Settings(_env_file=None, gemini_api_key="test-gemini-key"))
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
        with patch.object(ChatGoogleGenerativeAI, "_agenerate", generate):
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
