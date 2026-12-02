"""Run synthetic Gemini text and LangChain tool-agent connection checks.

Usage: python -m scripts.check_llm
"""

import asyncio
import json
from time import perf_counter

from langchain_core.tools import tool

from app.clients.container import managed_clients
from app.services.agents.factory import create_project_agent
from app.settings import get_settings


@tool
def connection_probe() -> str:
    """Return a harmless marker without external side effects."""
    return "GEMINI_TOOL_OK"


async def check_connection() -> bool:
    settings = get_settings()
    if not settings.gemini_api_key.get_secret_value():
        print("GEMINI_API_KEY is empty; configure it in .env.")
        return False
    settings = settings.model_copy(
        update={"postgres_enabled": False, "neo4j_enabled": False, "redis_enabled": False}
    )
    started = perf_counter()
    stage = "initialization"
    try:
        async with asyncio.timeout(settings.llm_timeout_seconds * 3):
            async with managed_clients(settings) as clients:
                stage = "model_request"
                response = await clients.llm.ainvoke(
                    "Reply with exactly GEMINI_CONNECTION_OK. "
                    "This is a synthetic connectivity test."
                )
                if "GEMINI_CONNECTION_OK" not in str(response.content):
                    print(json.dumps({"stage": stage, "status": "unexpected_response"}))
                    return False
                print(json.dumps({"stage": stage, "status": "passed", "model": settings.llm_model}))
                stage = "langchain_tool_agent"
                agent = create_project_agent(
                    clients,
                    tools=[connection_probe],
                    system_prompt=(
                        "Call connection_probe exactly once, then return its result. "
                        "Do not answer without calling the tool."
                    ),
                )
                result = await agent.ainvoke(
                    {"messages": [{"role": "user", "content": "Run the connection probe."}]},
                    config={"recursion_limit": 6},
                )
                messages = result["messages"]
                tool_results = [message for message in messages if message.type == "tool"]
                if len(tool_results) != 1 or tool_results[0].content != "GEMINI_TOOL_OK":
                    print(json.dumps({"stage": stage, "status": "tool_not_executed_once"}))
                    return False
                if "GEMINI_TOOL_OK" not in str(messages[-1].content):
                    print(json.dumps({"stage": stage, "status": "unexpected_final_response"}))
                    return False
                print(
                    json.dumps(
                        {
                            "stage": stage,
                            "status": "passed",
                            "tool_calls": 1,
                            "elapsed_seconds": round(perf_counter() - started, 2),
                        }
                    )
                )
        return True
    except Exception as exc:
        print(
            json.dumps({"stage": stage, "status": "failed", "exception_type": type(exc).__name__})
        )
        return False


if __name__ == "__main__":
    raise SystemExit(0 if asyncio.run(check_connection()) else 1)
